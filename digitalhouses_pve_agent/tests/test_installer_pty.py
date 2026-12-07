"""Exercise the real controlling terminal, independently from secret stdin."""
import errno
import os
from pathlib import Path
import pty
import select
import subprocess
import sys
import termios
import time

import pytest

from app.config import load_config

ROOT = Path(__file__).resolve().parents[1]
CHILD = (
    "import os, sys, fcntl, termios; "
    "if_tty = os.isatty(1); "
    "fcntl.ioctl(1, termios.TIOCSCTTY, 0) if if_tty else None; "
    "from pathlib import Path; from app.install_config import prepare; "
    "prepare(Path(sys.argv[1]), sys.argv[2:], non_interactive=False, "
    "confirm_mqtt=os.environ.get('DH_INSTALL_FINAL_CONFIRM') != '1', "
    "edit_mqtt=os.environ.get('DH_TEST_EDIT_MQTT') == '1')"
)
PROMPTS = [
    (b"MQTT host: ", b"broker\n"),
    (b"MQTT port [1883]: ", b"\n"),
    (b"MQTT username [optional]: ", b"test-user\n"),
    (b"MQTT password [optional]: ", b"test-hidden-password\n"),
    (b"Confirm MQTT settings (password hidden)? [y/N]: ", b"y\n"),
]


def run_pty(path, prompts, *, pairs=(), stdin=b"", final_confirm=False, edit=False, locale=None):
    # A controlling PTY is necessary; piping to stdin or mocking open misses
    # the original UnsupportedOperation. Keep stdin separate from /dev/tty.
    master, slave = pty.openpty()
    try:
        child = subprocess.Popen(
            [sys.executable, "-c", CHILD, str(path), *pairs],
            cwd=ROOT, stdin=subprocess.PIPE, stdout=slave, stderr=slave,
            start_new_session=True,
            env={**os.environ, "PYTHONUTF8": "1", "DH_INSTALL_FINAL_CONFIRM": str(int(final_confirm)),
                 "DH_TEST_EDIT_MQTT": str(int(edit)), **({"LC_ALL": locale} if locale else {})},
        )
    finally:
        os.close(slave)
    child.stdin.write(stdin)
    child.stdin.close()
    transcript = bytearray()
    deadline = time.monotonic() + 10

    def receive():
        remaining = deadline - time.monotonic()
        if remaining <= 0 or not select.select([master], [], [], remaining)[0]:
            pytest.fail("PTY interaction timed out")
        try:
            chunk = os.read(master, 4096)
        except OSError as exc:
            if exc.errno == errno.EIO:
                return False
            raise
        transcript.extend(chunk)
        return bool(chunk)

    try:
        offset = 0
        for prompt, answer in prompts:
            while (index := transcript.find(prompt, offset)) < 0:
                if not receive():
                    pytest.fail(f"Terminal closed before prompt {prompt!r}: {bytes(transcript)!r}")
            offset = index + len(prompt)
            os.write(master, answer)
        while receive():
            pass
        code = child.wait(timeout=5)
        assert termios.tcgetattr(master)[3] & termios.ECHO, "terminal echo must be restored"
        return code, bytes(transcript)
    finally:
        os.close(master)
        if child.poll() is None:
            child.kill()
            child.wait(timeout=5)



def test_fresh_install_real_pty_hidden_password(tmp_path):
    path = tmp_path / "config"
    path.write_text("[mqtt]\nhost=\n")
    code, transcript = run_pty(path, PROMPTS)
    assert code == 0, transcript
    assert b"test-hidden-password" not in transcript
    mqtt = load_config(path).mqtt
    assert (mqtt.host, mqtt.port, mqtt.username, mqtt.password) == (
        "broker", 1883, "test-user", "test-hidden-password"
    )


def test_cancel_leaves_configuration_unchanged(tmp_path):
    path = tmp_path / "config"
    original = "[mqtt]\nhost=\n"
    path.write_text(original)
    code, transcript = run_pty(path, PROMPTS[:-1] + [(PROMPTS[-1][0], b"n\n")])
    assert code != 0
    assert b"MQTT configuration was not confirmed" in transcript
    assert b"test-hidden-password" not in transcript
    assert path.read_text() == original


def test_protected_stdin_not_consumed_by_terminal_questions(tmp_path):
    path = tmp_path / "config"
    path.write_text("[mqtt]\nhost=\n")
    code, transcript = run_pty(
        path, PROMPTS[:3] + PROMPTS[-1:],
        pairs=("mqtt_password=-",), stdin=b"test-stdin-secret\n",
    )
    assert code == 0, transcript
    assert b"test-stdin-secret" not in transcript
    assert load_config(path).mqtt.password == "test-stdin-secret"


def test_missing_terminal_fails_without_modifying_configuration(tmp_path):
    path = tmp_path / "config"
    original = "[mqtt]\nhost=\n"
    path.write_text(original)
    result = subprocess.run(
        [sys.executable, "-c", CHILD, str(path)], cwd=ROOT, input="",
        capture_output=True, text=True, start_new_session=True, timeout=10,
    )
    assert result.returncode != 0
    assert "controlling terminal" in result.stderr
    assert path.read_text() == original


def test_installer_stages_mqtt_without_redundant_confirmation(tmp_path):
    path = tmp_path / "config"
    path.write_text("[mqtt]\nhost=\n")
    code, transcript = run_pty(path, PROMPTS[:-1], final_confirm=True)
    assert code == 0, transcript
    assert b"Confirm MQTT settings" not in transcript
    assert b"test-hidden-password" not in transcript
    assert load_config(path).mqtt.password == "test-hidden-password"


def test_every_mqtt_field_retries_independently(tmp_path):
    path = tmp_path / "config"
    path.write_text("[mqtt]\nhost=\n")
    host, port, user, password, confirm = (p[0] for p in PROMPTS)
    prompts = [
        (host, b"\xff\n"), (host, b"\n"), (host, b"http://broker:1883\n"),
        (host, b"999.169.1.33\n"), (host, b"192.169.1.33\n"),
        (port, b"abc\n"), (port, b"65536\n"), (port, b"1884\n"),
        (user, b"bad\tuser\n"), (user, "оператор\n".encode()),
        (password, b"bad-secret\tbad\n"), (password, b"bad-utf8-secret\xff\n"), (password, "секрет\n".encode()),
        (confirm, b"maybe\n"), (confirm, b"y\n"),
    ]
    code, transcript = run_pty(path, prompts, locale="C")
    assert code == 0, transcript
    assert b"bad-secret" not in transcript and b"bad-utf8-secret" not in transcript and "секрет".encode() not in transcript
    assert b"Enter valid UTF-8" in transcript and b"Port must be" in transcript
    mqtt = load_config(path).mqtt
    assert (mqtt.host, mqtt.port, mqtt.username, mqtt.password) == ("192.169.1.33", 1884, "оператор", "секрет")


def test_edit_existing_staged_mqtt_preserves_other_sections(tmp_path):
    path = tmp_path / "config"
    path.write_text("[general]\nnode_name=keep-this\n[mqtt]\nhost=old-broker\npassword=old-password\n")
    code, transcript = run_pty(path, PROMPTS[:-1], final_confirm=True, edit=True)
    assert code == 0, transcript
    assert b"old-password" not in transcript and b"test-hidden-password" not in transcript
    config = load_config(path)
    assert config.general.node_name == "keep-this"
    assert config.mqtt.host == "broker" and config.mqtt.password == "test-hidden-password"


@pytest.mark.parametrize("field", range(len(PROMPTS)))
@pytest.mark.parametrize("reply", [b"\x04", b"partial-input\x04"])
def test_eof_at_any_mqtt_field_cancels_and_restores_echo(tmp_path, field, reply):
    path = tmp_path / "config"
    original = "[mqtt]\nhost=\n"
    path.write_text(original)
    code, transcript = run_pty(path, PROMPTS[:field] + [(PROMPTS[field][0], reply)])
    assert code != 0
    assert b"terminal input ended" in transcript
    assert path.read_text() == original
    assert b"test-hidden-password" not in transcript
    if field == 3:
        assert b"partial-input" not in transcript

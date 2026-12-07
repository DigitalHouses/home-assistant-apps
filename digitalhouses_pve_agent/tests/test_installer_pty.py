"""Exercise the real controlling terminal, independently from secret stdin."""
import errno
import os
from pathlib import Path
import pty
import select
import subprocess
import sys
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
    "confirm_mqtt=os.environ.get('DH_INSTALL_FINAL_CONFIRM') != '1')"
)
PROMPTS = [
    (b"MQTT host: ", b"broker\n"),
    (b"MQTT port [1883]: ", b"\n"),
    (b"MQTT username [optional]: ", b"test-user\n"),
    (b"MQTT password [optional]: ", b"test-hidden-password\n"),
    (b"Confirm MQTT settings (password hidden)? [y/N]: ", b"y\n"),
]


def run_pty(path, prompts, *, pairs=(), stdin=b"", final_confirm=False):
    # A controlling PTY is necessary; piping to stdin or mocking open misses
    # the original UnsupportedOperation. Keep stdin separate from /dev/tty.
    master, slave = pty.openpty()
    try:
        child = subprocess.Popen(
            [sys.executable, "-c", CHILD, str(path), *pairs],
            cwd=ROOT, stdin=subprocess.PIPE, stdout=slave, stderr=slave,
            start_new_session=True,
            env={**os.environ, "DH_INSTALL_FINAL_CONFIRM": str(int(final_confirm))},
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
        return child.wait(timeout=5), bytes(transcript)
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

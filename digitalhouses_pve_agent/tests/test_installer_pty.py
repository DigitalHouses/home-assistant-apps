"""Exercise the real controlling terminal, independently from secret stdin."""
import errno
import os
from pathlib import Path
import pty
import select
import signal
import subprocess
import sys
import time

import pytest

from app.config import load_config

ROOT = Path(__file__).resolve().parents[1]
CHILD = (
    "import sys; from pathlib import Path; from app.install_config import prepare; "
    "prepare(Path(sys.argv[1]), sys.argv[2:], non_interactive=False)"
)
PROMPTS = [
    (b"MQTT host: ", b"broker\n"),
    (b"MQTT port [1883]: ", b"\n"),
    (b"MQTT username [optional]: ", b"test-user\n"),
    (b"MQTT password [optional]: ", b"test-hidden-password\n"),
    (b"Confirm MQTT settings (password hidden)? [y/N]: ", b"y\n"),
]


def run_pty(path, prompts, *, pairs=(), stdin=b""):
    # A controlling PTY is necessary; piping to stdin or mocking open misses
    # the original UnsupportedOperation. Keep stdin separate from /dev/tty.
    read_fd, write_fd = os.pipe()
    os.write(write_fd, stdin)
    os.close(write_fd)
    pid, master = pty.fork()
    if pid == 0:
        try:
            os.dup2(read_fd, 0)
            os.close(read_fd)
            os.chdir(ROOT)
            os.execv(sys.executable, [sys.executable, "-c", CHILD, str(path), *pairs])
        finally:
            os._exit(127)
    os.close(read_fd)
    transcript = bytearray()
    deadline = time.monotonic() + 10
    reaped = False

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
        _, status = os.waitpid(pid, 0)
        reaped = True
        return os.waitstatus_to_exitcode(status), bytes(transcript)
    finally:
        os.close(master)
        if not reaped:
            try:
                os.kill(pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            os.waitpid(pid, 0)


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

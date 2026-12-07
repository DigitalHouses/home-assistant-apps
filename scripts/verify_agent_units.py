"""Verify agent units against a disposable installation root using systemd."""
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

from validators.common import parse_application_metadata


def verify(product: Path) -> None:
    product = product.resolve()
    repository = Path(__file__).resolve().parents[1]
    if (product.parent != repository
            or not re.fullmatch(r"digitalhouses_[a-z0-9_]+_agent", product.name)
            or parse_application_metadata(product / "digitalhouses.app")["type"] != "linux_agent"):
        raise ValueError("Expected a local registered Linux Agent directory")
    units = sorted((product / "systemd").glob("*.service"))
    if not units:
        raise ValueError("No service units")
    units += sorted((product / "systemd").glob("*.path"))
    with tempfile.TemporaryDirectory(prefix="dh-agent-unit-verify-") as tmp:
        root = Path(tmp)
        host_units = root / "usr/lib/systemd/system"
        shutil.copytree("/usr/lib/systemd/system", host_units, symlinks=True)
        binaries = root / "usr/bin"
        binaries.mkdir(parents=True, exist_ok=True)
        for name in ("python3", "kill"):
            shutil.copy2(Path("/usr/bin", name).resolve(strict=True), binaries / name)
        (root / "bin").symlink_to("usr/bin")
        (root / "etc").mkdir()
        python = root / "opt/digitalhouses" / product.name / ".venv/bin/python"
        python.parent.mkdir(parents=True)
        python.symlink_to("/usr/bin/python3")
        libexec = root / "usr/local/libexec"
        libexec.mkdir(parents=True)
        for runner in (product / "bin").glob("*-runner"):
            if runner.is_file():
                shutil.copy2(runner, libexec / runner.name)
        for unit in units:
            destination = host_units / unit.name
            # Never follow a staged host-unit symlink when copying candidate units.
            destination.unlink(missing_ok=True)
            shutil.copy2(unit, destination)
        subprocess.run(["systemd-analyze", "--root=" + str(root),
                        "--generators=no", "--man=no", "verify",
                        *(str(host_units / unit.name) for unit in units)], check=True)


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("usage: verify_agent_units.py PRODUCT_DIRECTORY")
    verify(Path(sys.argv[1]))

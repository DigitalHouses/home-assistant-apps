#!/usr/bin/env python3
"""Shadow DEV checks of a committed tree; not an authorization to bypass CI."""
from __future__ import annotations

import argparse
import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time

from ci_scope import ALL_JOBS, PRODUCT_JOBS, changed_paths, select_jobs, version_only_paths

ROOT = Path(__file__).resolve().parents[1]
PYTHON = sys.executable
REPO_CHECKS = {"repository-contract", "release-readiness"}
PRODUCT_DIRS = {job: directory for directory, job in PRODUCT_JOBS.items()
                if directory != "digitalhouses_aqara_switch_app"}


class Blocked(RuntimeError):
    pass


def git(root, *args):
    return subprocess.check_output(["git", "-C", str(root), *args], text=True).strip()


def require_command(name):
    path = shutil.which(name)
    if not path:
        raise Blocked(f"Missing DEV tool: {name}")
    return path


def require_modules(*names):
    missing = [name for name in names if importlib.util.find_spec(name) is None]
    if missing:
        raise Blocked("Missing DEV Python modules: " + ", ".join(missing))


def run(root, env, *args):
    print("+", *args, flush=True)
    subprocess.run(args, cwd=root, env=env, check=True)


def clean(root):
    if git(root, "status", "--porcelain", "--untracked-files=all"):
        raise Blocked("Working tree is not clean; commit the change first")


def verify_revision(root, head, tree):
    clean(root)
    if git(root, "rev-parse", "HEAD") != head or git(root, "rev-parse", "HEAD^{tree}") != tree:
        raise Blocked("Tested revision changed")


def isolated_environment(scratch):
    # Do not inherit production database, MQTT, HA, or telemetry credentials.
    home = scratch / "home"
    home.mkdir()
    return {
        "PATH": os.environ.get("PATH", os.defpath),
        "HOME": str(home),
        "LANG": "C.UTF-8",
        "TZ": "UTC",
        "PYTHONNOUSERSITE": "1",
        "PYTHONDONTWRITEBYTECODE": "1",
        "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_TERMINAL_PROMPT": "0",
    }


def repository_checks(root, env, jobs):
    require_modules("yaml")
    # Shared/unknown changes keep the full shared suite and audit. Product-local
    # changes execute only selected product contracts, not unrelated fixtures.
    if jobs == ALL_JOBS:
        require_modules("paho", "websocket", "jinja2")
        run(root, env, PYTHON, "-m", "unittest", "discover", "-s", "scripts/tests", "-v")
        run(root, env, PYTHON, "scripts/validate_repository.py")
        return
    products = sorted(PRODUCT_DIRS[job] for job in jobs if job != "stats-server")
    scope = [item for product in products for item in ("--product", product)]
    run(root, env, PYTHON, "scripts/validate_repository.py", *(scope or ["--registry-only"]))


def verify_systemd(root, env, product, scratch):
    # Recreate the CI installation paths inside a read-only mount namespace;
    # never install a service or alter /opt or /usr/local on DEV.
    bwrap = require_command("bwrap")
    verify = require_command("systemd-analyze")
    paths = scratch / product
    opt = paths / "opt"
    libexec = paths / "libexec"
    python_path = opt / "digitalhouses" / product / ".venv/bin/python"
    python_path.parent.mkdir(parents=True)
    python_path.symlink_to(sys._base_executable)
    libexec.mkdir()
    for runner in (root / product / "bin").glob("*-update-runner"):
        shutil.copy2(runner, libexec / runner.name)
    units = sorted((root / product / "systemd").glob("*.service"))
    if product == "digitalhouses_plex_agent":
        units += sorted((root / product / "systemd").glob("*.path"))
    if not units:
        raise Blocked(f"No systemd units for {product}")
    run(root, env, bwrap, "--unshare-all", "--die-with-parent",
        "--ro-bind", "/", "/", "--dev", "/dev", "--proc", "/proc",
        "--ro-bind", str(opt), "/opt",
        "--ro-bind", str(libexec), "/usr/local/libexec",
        "--ro-bind", str(root), "/mnt", "--tmpfs", "/tmp", "--tmpfs", "/run",
        "--setenv", "HOME", "/tmp", "--chdir", "/", "--", verify, "verify",
        *(str(Path("/mnt") / unit.relative_to(root)) for unit in units))


def stats_checks(root, env, scratch):
    # API tests DELETE records. Always initialize a new private cluster;
    # never accept an external or inherited DATABASE_URL.
    require_modules("pytest", "fastapi", "sqlalchemy", "psycopg",
                    "pydantic_settings", "alembic", "paho", "httpx")
    require_command("node")
    pg = Path("/usr/lib/postgresql/17/bin")
    if not all((pg / name).is_file() for name in ("postgres", "initdb", "pg_ctl", "createdb")):
        raise Blocked("Missing local PostgreSQL 17 test binaries")
    if os.geteuid() == 0:
        raise Blocked("PostgreSQL tests must run as an unprivileged DEV user")
    area = scratch / "stats"
    area.mkdir(mode=0o700)
    data, sock = area / "db", area / "socket"
    sock.mkdir(mode=0o700)
    run(root, env, str(pg / "initdb"), "-D", str(data), "-A", "trust",
        "--no-locale", "--encoding=UTF8", "-U", "dh_test")
    try:
        run(root, env, str(pg / "pg_ctl"), "-D", str(data), "-l", str(area / "postgres.log"),
            "-o", f"-h '' -k {sock} -p 5432", "-w", "start")
        run(root, env, str(pg / "createdb"), "-h", str(sock), "-p", "5432",
            "-U", "dh_test", "digitalhouses_stats")
        stats = root / "digitalhouses-stats"
        stats_env = dict(env, DATABASE_URL=(
            f"postgresql+psycopg://dh_test@/digitalhouses_stats?host={sock}&port=5432"),
            JOURNAL_PATH=str(area / "journal.sqlite3"), PYTHONPATH=str(stats))
        run(stats, stats_env, PYTHON, "-m", "compileall", "-q",
            "digitalhouses_stats", "tests", "migrations")
        run(stats, stats_env, PYTHON, "-m", "alembic", "upgrade", "head")
        run(stats, stats_env, PYTHON, "-m", "pytest", "tests", "-q")
    finally:
        # pg_ctl status is read-only and checks only this newly created cluster.
        if subprocess.run([str(pg / "pg_ctl"), "-D", str(data), "status"],
                          env=env, capture_output=True).returncode == 0:
            run(root, env, str(pg / "pg_ctl"), "-D", str(data), "-m", "fast", "-w", "stop")


def product_checks(root, env, job, scratch):
    if job in {"notify-app", "system-globals-app"}:
        args = []
        if job == "system-globals-app":
            require_command("skopeo")
            import hashlib
            manifest = subprocess.check_output(
                ["skopeo", "inspect", "--raw", "docker://ghcr.io/home-assistant/base:latest"],
                cwd=root, env=env)
            args.append("sha256:" + hashlib.sha256(manifest).hexdigest())
        run(root, env, "bash", str(root / PRODUCT_DIRS[job] / "tests" / "gate.sh"), *args)
        return
    if job == "stats-server":
        stats_checks(root, env, scratch)
        return
    product = PRODUCT_DIRS[job]
    app = root / product
    agent = job.endswith("-agent")
    source = app / ("app" if agent else "rootfs/app")
    tests = app / "tests"
    product_env = dict(env, PYTHONPATH=str(app if agent else source))
    require_command("bash")
    if job in {"aqara-switch-app", "network-app", "presence-app",
               "zigbee-monitor-app", "sync-app", "system-globals-app", "pve-agent"}:
        require_modules("yaml")
    if job in {"presence-app", "zigbee-monitor-app", "sync-app", "system-globals-app"} or agent:
        require_modules("paho")
    if job in {"presence-app", "zigbee-monitor-app", "pve-agent"}:
        require_modules("jinja2")
    if job in {"plex-agent", "pve-agent"}:
        require_modules("pytest")
    if job == "plex-agent":
        require_modules("psutil")
    if job == "network-app":
        require_command("go")
        require_command("node")
    if job == "system-globals-app":
        product_env["DH_TEST_MOSQUITTO"] = require_command("mosquitto")
    run(root, product_env, PYTHON, "-m", "compileall", "-q", str(source), str(tests))
    if job in {"pve-agent", "plex-agent"}:
        run(root, product_env, PYTHON, "-m", "pytest", str(tests), "-q")
    else:
        run(root, product_env, PYTHON, "-m", "unittest", "discover", "-s", str(tests), "-v")
    if job == "network-app":
        run(app, product_env, "go", "test", "./...")
        ui_tests = sorted(tests.glob("ui_*.test.cjs"))
        if not ui_tests:
            raise Blocked("Network UI tests missing")
        run(root, product_env, "node", "--test", *(str(p) for p in ui_tests))
    if job == "sync-app":
        run(root, product_env, PYTHON, "-c",
            'from sync_engine import RESOURCES, _source, _validate_source; '
            '[(r.target, _validate_source(r, _source(r))) for r in RESOURCES]')
    launchers = [app / ("install.sh" if agent else "rootfs/run.sh")]
    if job == "recorder-app":
        launchers.append(app / "scripts/create_storage_ssh_user.sh")
    if job == "pve-agent":
        launchers += [app / p for p in ("uninstall.sh", "hardware/beelink/install.sh",
                                        "hardware/beelink/uninstall.sh")]
    for launcher in launchers:
        run(root, product_env, "bash", "-n", str(launcher))
    if job == "plex-agent":
        run(root, product_env, PYTHON, "-m", "py_compile",
            str(app / "bin/digitalhouses-plex-agent-update-runner"))
    if agent:
        verify_systemd(root, product_env, product, scratch)


def evaluate(root, env, base, head, tree, jobs, scratch):
    checks = {}
    for name in ["repository-contract", "release-readiness", *sorted(jobs)]:
        started = time.monotonic()
        try:
            verify_revision(root, head, tree)
            if name == "repository-contract":
                repository_checks(root, env, jobs)
            elif name == "release-readiness":
                run(root, env, PYTHON, "scripts/release_candidates.py",
                    "--base", base, "--head", head, "--validate")
            else:
                product_checks(root, env, name, scratch)
            verify_revision(root, head, tree)
            result = {"status": "PASS"}
        except Blocked as exc:
            result = {"status": "BLOCKED", "reason": str(exc)}
        except (OSError, subprocess.CalledProcessError) as exc:
            result = {"status": "FAIL", "reason": str(exc)}
        result["seconds"] = round(time.monotonic() - started, 3)
        checks[name] = result
        print(f"{name}: {result['status']}", flush=True)
    return checks


def aggregate(required, checks):
    if set(required) != set(checks):
        return "BLOCKED"
    statuses = {check.get("status") for check in checks.values()}
    if "FAIL" in statuses:
        return "FAIL"
    return "PASS" if statuses == {"PASS"} else "BLOCKED"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", help="Explicit historical/shadow base; never authorizes integration")
    parser.add_argument("--report", type=Path, required=True, help="New JSON report outside the checkout")
    args = parser.parse_args()
    report_path = args.report.resolve()
    if report_path.is_relative_to(ROOT):
        parser.error("report must be outside the repository")
    # Refuse to overwrite a previous report, including one recording PASS.
    if report_path.exists():
        parser.error("report already exists")
    report = {"schema": 1, "mode": "shadow", "authorization": False, "status": "BLOCKED"}
    with report_path.open("x", encoding="utf-8") as output:
        try:
            if sys.version_info < (3, 13):
                raise Blocked("Python 3.13+ required")
            os.chdir(ROOT)
            clean(ROOT)
            origin = git(ROOT, "remote", "get-url", "origin")
            if origin not in {"https://github.com/DigitalHouses/home-assistant-apps.git",
                              "https://github.com/DigitalHouses/home-assistant-apps",
                              "git@github.com:DigitalHouses/home-assistant-apps.git",
                              "ssh://git@github.com/DigitalHouses/home-assistant-apps.git"}:
                raise Blocked("Unexpected repository origin")
            head = git(ROOT, "rev-parse", "HEAD")
            tree = git(ROOT, "rev-parse", "HEAD^{tree}")
            if args.base:
                base = git(ROOT, "rev-parse", "--verify", "--end-of-options", args.base + "^{commit}")
            else:
                subprocess.run(["git", "-C", str(ROOT), "fetch", "origin", "main", "--tags"], check=True)
                base = git(ROOT, "rev-parse", "origin/main")
            report.update(base=base, head=head, tree=tree,
                          repository="DigitalHouses/home-assistant-apps")
            # Do not accept a stale or divergent base; there is no skip switch.
            paths = changed_paths(base, head)
            jobs = select_jobs(paths, version_only_paths(base, head, paths))
            report["required"] = sorted(REPO_CHECKS | jobs)
            with tempfile.TemporaryDirectory(prefix="dh-dev-check-") as tmp:
                scratch = Path(tmp)
                checkout = scratch / "source"
                subprocess.run(["git", "-C", str(ROOT), "worktree", "add", "--detach",
                                str(checkout), head], check=True)
                try:
                    checks = evaluate(checkout, isolated_environment(scratch), base, head, tree, jobs, scratch)
                    report["checks"] = checks
                    verify_revision(checkout, head, tree)
                    verify_revision(ROOT, head, tree)
                    if not args.base:
                        subprocess.run(["git", "-C", str(ROOT), "fetch", "origin", "main"], check=True)
                        if git(ROOT, "rev-parse", "origin/main") != base:
                            raise Blocked("main advanced; rebase/reconcile and retest")
                    report["status"] = aggregate(report["required"], checks)
                finally:
                    subprocess.run(["git", "-C", str(ROOT), "worktree", "remove", "--force",
                                    str(checkout)], check=True)
        except (Blocked, OSError, subprocess.CalledProcessError) as exc:
            report["status"] = "BLOCKED"
            report["reason"] = str(exc)
        finally:
            json.dump(report, output, indent=2, sort_keys=True)
            output.write("\n")
    print(f"DEV SHADOW {report['status']}: {report_path}", flush=True)
    return 0 if report["status"] == "PASS" else 1


if __name__ == "__main__":
    sys.exit(main())

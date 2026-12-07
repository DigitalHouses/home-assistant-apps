#!/usr/bin/env python3
"""Shadow DEV checks of a committed tree; not an authorization to bypass CI."""
from __future__ import annotations

import argparse
import importlib.util
import json
import os
import re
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


def run(root, env, *args, require_product_pass=False):
    print("+", *args, flush=True)
    if not require_product_pass:
        subprocess.run(args, cwd=root, env=env, check=True)
        return
    # All existing native gates emit this marker only after mandatory checks.
    # Stream their actual output, and require both evidence and exit success.
    markers = 0
    with subprocess.Popen(args, cwd=root, env=env, stdout=subprocess.PIPE,
                          stderr=subprocess.STDOUT, text=True, errors="replace") as process:
        for line in process.stdout:
            print(line, end="", flush=True)
            markers += line.rstrip("\r\n") == "DH_PRODUCT_GATE_PASS"
        status = process.wait()
    if status:
        raise subprocess.CalledProcessError(status, args)
    if markers != 1:
        raise Blocked("Native product gate did not emit exactly one PASS marker")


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
        # Only pip's native downloaded artifact cache, never a venv or
        # inherited pip configuration. The test runtime still gets a fresh HOME.
        "PIP_CACHE_DIR": str(Path.home() / ".cache" / "pip"),
        "LANG": "C.UTF-8",
        "TZ": "UTC",
        "PYTHONNOUSERSITE": "1",
        "PYTHONDONTWRITEBYTECODE": "1",
        "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_TERMINAL_PROMPT": "0",
    }


def prepare_journal_source(root, destination):
    """Fetch the locked trusted library before entering the credential-free gate."""
    repository = "https://github.com/DigitalHouses/dh-app-libraries"
    lock_path = root / "digitalhouses_system_globals_app/dh-lib-journal.lock.json"
    try:
        lock = json.loads(lock_path.read_text(encoding="utf-8"))
        version, tag, commit = lock["version"], lock["tag"], lock["commit"]
        if (lock["repository"] != repository
                or not isinstance(version, str)
                or not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", version)
                or tag != "dh-lib-journal-v" + version
                or not isinstance(commit, str)
                or not re.fullmatch(r"[0-9a-f]{40}", commit)):
            raise ValueError("Invalid canonical Journal lock")
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise Blocked("Invalid or missing canonical Journal lock") from exc
    # Only trusted Git preparation uses the operator's Git auth. Never
    # pass it to tests or checkout filters. Require the exact tag ref,
    # not a same-named branch; reject URL rewrites before network access.
    remote = repository + ".git"
    ref = "refs/tags/" + tag
    auth_env = dict(os.environ, GIT_TERMINAL_PROMPT="0")
    checkout_env = {
        "PATH": auth_env.get("PATH", os.defpath),
        "HOME": str(destination.parent),
        "LANG": "C.UTF-8", "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_CONFIG_GLOBAL": "/dev/null", "GIT_TERMINAL_PROMPT": "0",
    }
    try:
        subprocess.run(["git", "init", "-q", "--template=", str(destination)],
                       cwd=destination.parent, env=checkout_env, check=True, timeout=30)
        command = ["git", "-C", str(destination), "-c", "core.hooksPath=/dev/null",
                   "-c", "http.followRedirects=false",
                   "-c", f"http.{remote}.followRedirects=false"]
        effective = subprocess.check_output(
            command + ["ls-remote", "--get-url", remote],
            env=auth_env, text=True, timeout=30).strip()
        if effective != remote:
            raise Blocked("Journal remote URL rewrite is not authorized")
        redirects = subprocess.check_output(
            command + ["config", "--type=bool", "--get-urlmatch", "http.followRedirects", remote],
            env=auth_env, text=True, timeout=30).strip()
        if redirects != "false":
            raise Blocked("Journal remote redirects are not authorized")
        subprocess.run(command + ["fetch", "--depth=1", "--no-tags", remote, ref + ":" + ref],
                       env=auth_env, check=True, timeout=120)
        actual = subprocess.check_output(
            command + ["rev-parse", "--verify", ref + "^{commit}"],
            env=checkout_env, text=True, timeout=30).strip()
        if actual != commit:
            raise Blocked("Journal source commit differs from lock")
        subprocess.run(command + ["checkout", "--detach", actual],
                       env=checkout_env, check=True, timeout=30)
        if subprocess.check_output(command + ["rev-parse", "HEAD"], env=checkout_env,
                                   text=True, timeout=30).strip() != commit:
            raise Blocked("Journal checkout commit differs from lock")
    except (OSError, subprocess.CalledProcessError, subprocess.TimeoutExpired) as exc:
        raise Blocked("Cannot prepare pinned Journal source using authorized Git") from exc
    print(f"JOURNAL_SOURCE_COMMIT={actual}", flush=True)


def repository_checks(root, env, jobs):
    require_modules("yaml")
    # Shared/unknown changes keep the full shared suite and audit. Product-local
    # changes execute only selected product contracts, not unrelated fixtures.
    if jobs == ALL_JOBS:
        require_modules("paho", "websocket", "jinja2")
        with tempfile.TemporaryDirectory(prefix="dh-journal-source-") as tmp:
            source = Path(tmp) / "library"
            prepare_journal_source(root, source)
            run(root, dict(env, DH_LIB_JOURNAL_SOURCE=str(source)), PYTHON,
                "-m", "unittest", "discover", "-s", "scripts/tests", "-v")
        run(root, env, PYTHON, "scripts/validate_repository.py")
        return
    products = sorted(PRODUCT_DIRS[job] for job in jobs if job != "stats-server")
    scope = [item for product in products for item in ("--product", product)]
    run(root, env, PYTHON, "scripts/validate_repository.py", *(scope or ["--registry-only"]))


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
    if job in {"notify-app", "system-globals-app", "aqara-switch-app", "zigbee-monitor-app",
               "pbs-agent", "pve-agent", "speedtest-app", "network-app", "presence-app",
               "sync-app", "backblaze-app", "internet-app", "recorder-app", "plex-agent"}:
        args = []
        if job == "system-globals-app":
            require_command("skopeo")
            import hashlib
            manifest = subprocess.check_output(
                ["skopeo", "inspect", "--raw", "docker://ghcr.io/home-assistant/base:latest"],
                cwd=root, env=env)
            args.append("sha256:" + hashlib.sha256(manifest).hexdigest())
        run(root, env, "bash", str(root / PRODUCT_DIRS[job] / "tests" / "gate.sh"), *args,
            require_product_pass=True)
        return
    if job == "stats-server":
        stats_checks(root, env, scratch)
        return
    raise Blocked(f"Unknown product job: {job}")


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

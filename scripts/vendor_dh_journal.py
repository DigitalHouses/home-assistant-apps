"""Materialize/check a deterministic journal snapshot inside each build context."""
import argparse
import hashlib
import json
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
GLOBALS_PACKAGE = ROOT / "digitalhouses_system_globals_app/rootfs/app/dh_lib_journal"
GLOBALS_LOCK = ROOT / "digitalhouses_system_globals_app/dh-lib-journal.lock.json"
SYNC_PACKAGE = ROOT / "digitalhouses_sync_app/rootfs/app/dh_lib_journal"
SYNC_LOCK = ROOT / "digitalhouses_sync_app/dh-lib-journal.lock.json"
STATS_WEB = ROOT / "digitalhouses-stats/dashboard"
STATS_PACKAGE = ROOT / "digitalhouses-stats/digitalhouses_stats/dh_lib_journal"
STATS_LOCK = ROOT / "digitalhouses-stats/dh-lib-journal.lock.json"
WEB_FILES = {"index.html": "log.html", "dh-lib-journal.css": "journal.css", "dh-lib-journal.js": "journal.js",
             "dh-lib-journal-toast.js": "toast.js", "dh-lib-journal-toast.css": "toast.css"}

def files(path):
    return {p.relative_to(path): p.read_bytes() for p in path.rglob("*")
            if p.is_file() and "__pycache__" not in p.parts and p.suffix != ".pyc"}

def stats_web_content(source, content):
    """Stats-only presentation adapter; the pinned Journal package is untouched."""
    if source == "index.html":
        marker = b'<script src="./dh-lib-journal.js"></script>'
        assert content.count(marker) == 1, "Journal HTML adapter needs review"
        content = content.replace(b'./dh-lib-journal.css', b'./journal.css?v=2.1.0')
        content = content.replace(b"</head>", b'<link rel="stylesheet" href="./assets/journal-flags.css?v=1"></head>')
        content = content.replace(marker, b'<script src="./assets/journal-flags.js?v=1"></script><script src="./journal.js?v=2.1.0-stats-flags"></script>')
    elif source == "dh-lib-journal.js":
        marker = b'm.textContent=(row.icon||"")+" "+row.message;'
        assert content.count(marker) == 1, "Journal row adapter needs review"
        content = content.replace(marker, marker + b' const rawMessage=m.textContent; renderStatsCountryFlag(m,row);')
        content = content.replace(b't.textContent+" "+m.textContent', b't.textContent+" "+rawMessage')
    return content


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--stats-source", type=Path, help="Local checkout of the pinned external library release")
    parser.add_argument("--sync-source", type=Path, help="Local checkout of the pinned external Sync library release")
    parser.add_argument("--globals-source", type=Path, help="Local checkout of pinned DH Lib Journal release")
    args = parser.parse_args()
    for package, lock_path, source_checkout, source_path in ((STATS_PACKAGE, STATS_LOCK, args.stats_source, "dh_lib_journal/dh_lib_journal"),
                                                (SYNC_PACKAGE, SYNC_LOCK, args.sync_source, "dh_lib_journal/dh_lib_journal"),
                                                (GLOBALS_PACKAGE, GLOBALS_LOCK, args.globals_source, "dh_lib_journal/dh_lib_journal")):
        lock = json.loads(lock_path.read_text())
        if source_checkout:
            checkout = source_checkout.resolve()
            commit = subprocess.check_output(["git", "-C", str(checkout), "rev-parse", "HEAD"], text=True).strip()
            if commit != lock["commit"]:
                raise SystemExit(f"Journal source commit differs from lock: {lock_path}")
            external = files(checkout / source_path)
            if {str(p): hashlib.sha256(data).hexdigest() for p, data in external.items()} != lock["files"]:
                raise SystemExit(f"Journal source differs from lock: {lock_path}")
            if not args.check:
                for path in set(files(package)) - set(external):
                    (package / path).unlink()
                for path, content in external.items():
                    dest = package / path
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    dest.write_bytes(content)
        if package in (GLOBALS_PACKAGE, SYNC_PACKAGE) and (package.parent / "dh_journal").exists():
            raise SystemExit(f"Legacy journal package must be removed: {package.parent}")
        actual = files(package)
        if {str(p): hashlib.sha256(data).hexdigest() for p, data in actual.items()} != lock["files"]:
            raise SystemExit(f"Journal snapshot differs from pinned release: {lock_path}")
    for source, dest in WEB_FILES.items():
        content = stats_web_content(source, (STATS_PACKAGE / "web" / source).read_bytes())
        target = STATS_WEB / dest
        if args.check:
            if not target.is_file() or target.read_bytes() != content:
                raise SystemExit(f"DH Journal web asset differs: {target.relative_to(ROOT)}")
        else:
            target.write_bytes(content)
    print("DH Journal snapshots verified" if args.check else "DH Journal snapshots updated")

if __name__ == "__main__":
    main()

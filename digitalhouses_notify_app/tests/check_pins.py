"""Validate the tracked vendoring inventory and byte hashes."""
from hashlib import sha256
import json
from pathlib import Path

product = Path(__file__).resolve().parents[1]
bundle = product / "rootfs" / "app"
libraries = {path.name for path in bundle.glob("dh_lib_*") if path.is_dir()}
for lock in sorted(product.glob("dh-lib-*.lock.json")):
    pin = json.loads(lock.read_text())
    library = lock.name.removesuffix(".lock.json").replace("-", "_")
    libraries.remove(library)
    source = bundle / library
    actual = {
        path.relative_to(source).as_posix(): sha256(path.read_bytes()).hexdigest()
        for path in source.rglob("*") if path.is_file() and "__pycache__" not in path.parts
    }
    if actual != pin["files"]:
        raise SystemExit(f"Vendored bytes differ from {lock.name}")
    print(f"{pin['tag']} {pin['commit']}: local hashes match")
if libraries:
    raise SystemExit(f"Vendored libraries without a lock: {sorted(libraries)}")

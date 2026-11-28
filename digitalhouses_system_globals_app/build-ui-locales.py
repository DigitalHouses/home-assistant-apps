"""Compile product domain JSON catalogs into the local Ingress asset."""
import argparse
import json
from pathlib import Path

root = Path(__file__).resolve().parent
catalogs = {path.stem: json.loads(path.read_text(encoding="utf-8"))
            for path in sorted((root / "ui-locales").glob("*.json"))}
assert "en" in catalogs and all(isinstance(v, str) for v in catalogs["en"].values())
for catalog in catalogs.values():
    assert all(isinstance(v, str) for v in catalog.values())
asset = '"use strict";\nglobalThis.DHGlobalsCatalogs=' + json.dumps(
    catalogs, ensure_ascii=False, separators=(",", ":"), sort_keys=True) + ";\n"
target = root / "rootfs/app/globals-locales.js"
parser = argparse.ArgumentParser()
parser.add_argument("--check", action="store_true")
if parser.parse_args().check:
    assert target.read_text(encoding="utf-8") == asset, "Stale UI locale bundle"
else:
    target.write_text(asset, encoding="utf-8")

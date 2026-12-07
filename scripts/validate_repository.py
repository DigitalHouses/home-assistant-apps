#!/usr/bin/env python3
"""Repository-level validation for DigitalHouses products."""

from __future__ import annotations

import argparse
import importlib
import json
import re
from pathlib import Path

from validators.common import (
    ValidationError,
    discover_applications,
    parse_application_metadata,
    require_files,
    validate_common,
)
from validators.types.haos_app import validate_haos_addon
from validators.types.linux_agent import validate_linux_agent

ROOT = Path(__file__).resolve().parents[1]

TYPE_VALIDATORS = {
    "haos_addon": validate_haos_addon,
    "linux_agent": validate_linux_agent,
}

PRODUCT_TYPE_TO_APPLICATION_TYPE = {
    "app": "haos_addon",
    "agent": "linux_agent",
}

PRODUCT_VALIDATORS = {
    "digitalhouses_actions_app": None,
    "digitalhouses_backblaze_app": 'validators.products.backblaze_app:validate_backblaze',
    "digitalhouses_internet_app": 'validators.products.internet_app:validate_internet',
    "digitalhouses_network_app": 'validators.products.network_app:validate_network',
    "digitalhouses_notify_app": None,
    "digitalhouses_presence_app": 'validators.products.presence_app:validate_presence',
    "digitalhouses_plex_agent": 'validators.products.plex_agent:validate_plex_agent',
    "digitalhouses_pbs_agent": None,
    "digitalhouses_pve_agent": 'validators.products.pve_agent:validate_digitalhouses_pve_agent',
    "digitalhouses_recorder_app": 'validators.products.recorder_app:validate_db_monitoring',
    "digitalhouses_speedtest_app": None,
    "digitalhouses_sync_app": 'validators.products.sync_app:validate_sync_app',
    "digitalhouses_system_globals_app": None,
    "digitalhouses_zigbee_monitor_app": None,
}

_PRODUCT_ID_RE = re.compile(
    r"^digitalhouses_(?P<function>[a-z0-9]+(?:_[a-z0-9]+)*)_(?P<type>app|agent)$"
)


def validate_product_registry_naming(registry: dict) -> None:
    products = registry.get("products")
    if not isinstance(products, list):
        raise ValidationError("product registry must contain a products list")

    all_ids = {
        entry.get("id")
        for entry in products
        if isinstance(entry, dict) and isinstance(entry.get("id"), str)
    }
    seen_ids: set[str] = set()
    seen_directories: set[str] = set()

    for entry in products:
        if not isinstance(entry, dict):
            raise ValidationError("product registry entries must be mappings")

        identifier = entry.get("id")
        if not isinstance(identifier, str):
            raise ValidationError("product registry entry has no string id")
        if identifier in seen_ids:
            raise ValidationError(f"duplicate product registry id: {identifier}")
        seen_ids.add(identifier)

        match = _PRODUCT_ID_RE.fullmatch(identifier)
        if match is None:
            raise ValidationError(
                f"invalid canonical product id: {identifier}; expected "
                "digitalhouses_<function>_<app|agent>"
            )

        expected_type = match.group("type")
        product_type = entry.get("type")
        if product_type != expected_type:
            raise ValidationError(
                f"{identifier}: registry type must be {expected_type}, "
                f"got {product_type!r}"
            )

        expected_prefix = f"dh_{match.group('function')}_{expected_type}"
        entity_prefix = entry.get("entity_prefix")
        if entity_prefix != expected_prefix:
            raise ValidationError(
                f"{identifier}: entity_prefix must be {expected_prefix}, "
                f"got {entity_prefix!r}"
            )

        lifecycle = entry.get("lifecycle", "active")
        if lifecycle not in {"active", "deprecated"}:
            raise ValidationError(
                f"{identifier}: lifecycle must be 'active' or 'deprecated'"
            )

        superseded_by = entry.get("superseded_by")
        if lifecycle == "deprecated":
            if (
                not isinstance(superseded_by, str)
                or superseded_by == identifier
                or superseded_by not in all_ids
            ):
                raise ValidationError(
                    f"{identifier}: deprecated product must declare a valid "
                    "different superseded_by product id"
                )
        elif superseded_by is not None:
            raise ValidationError(
                f"{identifier}: active product must not declare superseded_by"
            )

        display_name = entry.get("display_name")
        expected_display_suffix = "App" if product_type == "app" else "Agent"
        if (
            not isinstance(display_name, str)
            or not display_name.endswith(f" {expected_display_suffix}")
        ):
            raise ValidationError(
                f"{identifier}: display_name must end with {expected_display_suffix!r}"
            )

        release = entry.get("release")
        if release is not None:
            if not isinstance(release, dict):
                raise ValidationError(f"{identifier}: release must be a mapping or null")
            expected_title = f"DigitalHouses {display_name}"
            if release.get("title") != expected_title:
                raise ValidationError(
                    f"{identifier}: release title must be {expected_title!r}"
                )

        repository_directory = entry.get("repository_directory")
        if repository_directory is not None:
            if repository_directory != identifier:
                raise ValidationError(
                    f"{identifier}: repository_directory must equal canonical id"
                )
            if repository_directory in seen_directories:
                raise ValidationError(
                    f"duplicate repository_directory: {repository_directory}"
                )
            seen_directories.add(repository_directory)
        elif release is not None:
            raise ValidationError(
                f"{identifier}: release-managed product must have repository_directory"
            )

        if product_type == "app":
            haos_slug = entry.get("haos_slug")
            if not isinstance(haos_slug, str) or not haos_slug:
                raise ValidationError(
                    f"{identifier}: Home Assistant App must declare haos_slug"
                )

            migration = entry.get("slug_migration")
            if lifecycle == "deprecated":
                if migration is not None:
                    raise ValidationError(
                        f"{identifier}: deprecated App must not carry pending slug migration"
                    )
            elif haos_slug == identifier:
                if migration is not None:
                    raise ValidationError(
                        f"{identifier}: canonical haos_slug must not carry pending migration"
                    )
            else:
                if migration != {
                    "status": "pending_controlled_reinstall",
                    "target": identifier,
                }:
                    raise ValidationError(
                        f"{identifier}: legacy haos_slug requires explicit "
                        "pending_controlled_reinstall migration to canonical id"
                    )
        elif "haos_slug" in entry or "slug_migration" in entry:
            raise ValidationError(
                f"{identifier}: Linux Agent must not declare Home Assistant App slug metadata"
            )


def validate_repository(
    root: Path = ROOT, products: set[str] | None = None
) -> list[dict[str, str]]:
    """Global registry structure; technical checks only for selected products.

    None is the explicit full-repository audit (also the legacy default).
    An empty set requests registry-only validation.
    """
    # Validate executable inputs and distributed metadata, not developer docs
    # or disabled CI workflow definitions.
    require_files(
        root,
        [
            root / "repository.yaml",
            root / "LICENSE",
            root / "scripts/release_contract.py",
            root / "scripts/release_candidates.py",
            root / "digitalhouses-stats/digitalhouses_stats/product_registry.json",
        ],
    )

    registry_path = (
        root / "digitalhouses-stats/digitalhouses_stats/product_registry.json"
    )
    registry = json.loads(registry_path.read_text(encoding="utf-8"))
    validate_product_registry_naming(registry)

    registered_entries = [
        entry
        for entry in registry["products"]
        if entry.get("repository_directory") is not None
    ]
    registered_directories = {
        entry["repository_directory"] for entry in registered_entries
    }

    marker_directories = {app.name for app in discover_applications(root)}
    unregistered = sorted(marker_directories - registered_directories)
    if unregistered:
        raise ValidationError(
            "applications missing from product registry: "
            + ", ".join(unregistered)
        )

    missing = sorted(registered_directories - marker_directories)
    if missing:
        raise ValidationError(
            "registered products missing implementation directory: "
            + ", ".join(missing)
        )

    if products is not None:
        unknown = products - {entry["id"] for entry in registered_entries}
        if unknown:
            raise ValidationError("Unknown or external product: " + ", ".join(sorted(unknown)))

    results: list[dict[str, str]] = []
    for entry in registered_entries:
        identifier = entry["id"]
        if products is not None and identifier not in products:
            continue
        app = root / entry["repository_directory"]

        metadata = parse_application_metadata(app / "digitalhouses.app")
        expected_application_type = PRODUCT_TYPE_TO_APPLICATION_TYPE[entry["type"]]
        if metadata["type"] != expected_application_type:
            raise ValidationError(
                f"{identifier}: digitalhouses.app type must be "
                f"{expected_application_type}, got {metadata['type']!r}"
            )

        validate_common(root, app, metadata)
        context = TYPE_VALIDATORS[metadata["type"]](root, app)

        if entry["type"] == "app":
            config = context["config"]
            if ("telemetry_enabled" in (config.get("schema") or {})
                    and entry.get("telemetry_allowed") is not True):
                raise ValidationError(
                    f"{identifier}: declared telemetry consent requires registry admission"
                )
            expected_slug = entry["haos_slug"]
            if config.get("slug") != expected_slug:
                raise ValidationError(
                    f"{identifier}: config slug must equal registry haos_slug "
                    f"{expected_slug!r}, got {config.get('slug')!r}"
                )
            if expected_slug == identifier and config.get("slug") != identifier:
                raise ValidationError(
                    f"{identifier}: completed App slug migration regressed"
                )

            expected_name = f"DigitalHouses {entry['display_name']}"
            if config.get("name") != expected_name:
                raise ValidationError(
                    f"{identifier}: config name must be {expected_name!r}, "
                    f"got {config.get('name')!r}"
                )

            lifecycle = entry.get("lifecycle", "active")
            if lifecycle == "deprecated" and config.get("stage") != "deprecated":
                raise ValidationError(
                    f"{identifier}: deprecated App must use config stage 'deprecated'"
                )
            if lifecycle == "active" and config.get("stage") == "deprecated":
                raise ValidationError(
                    f"{identifier}: active App must not use config stage 'deprecated'"
                )

        if identifier not in PRODUCT_VALIDATORS:
            raise ValidationError(
                f"{identifier}: registered implementation has no product validator"
            )
        product_validator = PRODUCT_VALIDATORS[identifier]
        if product_validator is None:
            # Explicitly migrated products execute their contracts in their
            # native gate. Missing gate inputs must fail before release.
            required = [app / "tests/gate.sh", app / "tests/test_package_contract.py"]
            if entry["type"] == "app" and entry.get("lifecycle") != "deprecated":
                required.append(app / "tests/release-smoke.Dockerfile")
            require_files(root, required)
        else:
            module, function = product_validator.split(":", 1)
            getattr(importlib.import_module(module), function)(root, app, context)

        results.append(
            {
                "name": identifier,
                "type": metadata["type"],
                "version": str(context["version"]),
            }
        )
    return results


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    scope = parser.add_mutually_exclusive_group()
    scope.add_argument("--product", action="append", metavar="ID",
                       help="Validate this registered local product; repeat as needed")
    scope.add_argument("--registry-only", action="store_true",
                       help="Validate global registry structure only")
    args = parser.parse_args()
    products = set() if args.registry_only else set(args.product) if args.product else None
    try:
        results = validate_repository(products=products)
    except ValidationError as exc:
        raise SystemExit(f"VALIDATION FAILED: {exc}") from exc

    print("Repository validation passed" if products is None else
          "Selected validation passed: " + (", ".join(sorted(products)) or "registry only"))
    for result in results:
        print(
            f"{result['name']}: "
            f"type={result['type']} version={result['version']}"
        )


if __name__ == "__main__":
    main()

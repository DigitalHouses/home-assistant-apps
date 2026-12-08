import sys
import json
from unittest.mock import patch
import shutil
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))

from validators.common import ValidationError, parse_application_metadata
from validators.types.haos_app import validate_haos_addon
from validators.types.linux_agent import validate_linux_agent
from validate_repository import validate_product_registry_naming, validate_repository


class DocumentationIndependenceTests(unittest.TestCase):
    def test_full_repository_validation_without_developer_or_readme_docs(self):
        # Copy tracked source inputs into an isolated fixture. Keep HA DOCS,
        # release notes, dependency pins and shipped operational files.
        def ignore(directory, names):
            excluded = {".git", "__pycache__", "README.md", "AGENTS.md"}
            if Path(directory) == ROOT:
                excluded.update({"docs", ".github"})
            if Path(directory).parent == ROOT:
                excluded.add("images")
            if Path(directory).name == "digitalhouses_sync_app":
                excluded.add("docs")
            return excluded.intersection(names)

        with tempfile.TemporaryDirectory() as temp:
            fixture = Path(temp) / "repo"
            shutil.copytree(ROOT, fixture, ignore=ignore)
            self.assertGreater(len(validate_repository(fixture)), 0)
            config = fixture / "digitalhouses_notify_app/config.yaml"
            config.rename(config.with_suffix(".missing"))
            with self.assertRaisesRegex(ValidationError, "Missing required files:.*config.yaml"):
                validate_repository(fixture)


class ProductScopeTests(unittest.TestCase):
    def test_retired_examples_directory_is_rejected_for_selected_product(self):
        with tempfile.TemporaryDirectory() as temp:
            fixture = Path(temp) / "repo"
            shutil.copytree(ROOT, fixture, ignore=shutil.ignore_patterns(".git", "__pycache__"))
            legacy = fixture / "digitalhouses_pve_agent/examples"
            legacy.mkdir()
            (legacy / "old.yaml").write_text("obsolete: true\n")
            self.assertEqual(len(validate_repository(fixture, {"digitalhouses_notify_app"})), 1)
            with self.assertRaisesRegex(ValidationError, "retired examples directory"):
                validate_repository(fixture, {"digitalhouses_pve_agent"})

    def test_selected_product_ignores_unrelated_product_contract_failure(self):
        with tempfile.TemporaryDirectory() as temp:
            fixture = Path(temp) / "repo"
            shutil.copytree(ROOT, fixture, ignore=shutil.ignore_patterns(".git", "__pycache__"))
            config = fixture / "digitalhouses_actions_app/config.yaml"
            # Missing mandatory metadata is invalid regardless of catalog stage
            # or future migration of this other product's individual validator.
            config.unlink()
            result = validate_repository(fixture, {"digitalhouses_notify_app"})
            self.assertEqual([entry["name"] for entry in result], ["digitalhouses_notify_app"])
            with self.assertRaisesRegex(ValidationError, "Missing required files:.*config.yaml"):
                validate_repository(fixture, {"digitalhouses_actions_app"})
            # Required migrated gate inputs cannot silently disappear.
            contract = fixture / "digitalhouses_notify_app/tests/test_package_contract.py"
            source = contract.read_bytes()
            contract.unlink()
            with self.assertRaisesRegex(ValidationError, "Missing required files:.*test_package_contract.py"):
                validate_repository(fixture, {"digitalhouses_notify_app"})
            contract.write_bytes(source)
            # Selected product packaging must still fail closed.
            config = fixture / "digitalhouses_notify_app/config.yaml"
            config.unlink()
            with self.assertRaisesRegex(ValidationError, "Missing required files:.*config.yaml"):
                validate_repository(fixture, {"digitalhouses_notify_app"})

    def test_telemetry_registry_admission_is_selected_and_fail_closed(self):
        with tempfile.TemporaryDirectory() as temp:
            fixture = Path(temp) / "repo"
            shutil.copytree(ROOT, fixture, ignore=shutil.ignore_patterns(".git", "__pycache__"))
            registry = fixture / "product_registry.json"
            payload = json.loads(registry.read_text())
            entry = next(e for e in payload["products"] if e["id"] == "digitalhouses_network_app")
            entry["telemetry_allowed"] = False
            registry.write_text(json.dumps(payload))
            self.assertEqual(len(validate_repository(fixture, {"digitalhouses_notify_app"})), 1)
            with self.assertRaisesRegex(ValidationError, "declared telemetry consent requires registry admission"):
                validate_repository(fixture, {"digitalhouses_network_app"})

    def test_unknown_product_fails_closed(self):
        with self.assertRaisesRegex(ValidationError, "Unknown or external product"):
            validate_repository(ROOT, {"typo"})

    def test_pve_native_gate_is_required_without_product_validator(self):
        with tempfile.TemporaryDirectory() as temp:
            fixture = Path(temp) / "repo"
            shutil.copytree(ROOT, fixture, ignore=shutil.ignore_patterns(".git", "__pycache__"))
            product = fixture / "digitalhouses_pve_agent"
            self.assertEqual(len(validate_repository(fixture, {product.name})), 1)
            for relative in ("tests/gate.sh", "tests/test_package_contract.py"):
                path = product / relative
                source = path.read_bytes()
                path.unlink()
                with self.assertRaisesRegex(ValidationError, "Missing required files:.*" + path.name):
                    validate_repository(fixture, {product.name})
                path.write_text(" \n")
                with self.assertRaisesRegex(ValidationError, "Empty required gate inputs:.*" + path.name):
                    validate_repository(fixture, {product.name})
                path.write_bytes(source)

    def test_canonical_registry_preserves_required_telemetry_identities(self):
        entries = json.loads((ROOT / "product_registry.json").read_text())["products"]
        by_id = {entry["id"]: entry for entry in entries}
        self.assertEqual(len(entries), len(by_id))
        for identifier in ("digitalhouses_notify_app", "digitalhouses_plex_agent",
                           "digitalhouses_actions_app", "digitalhouses_aqara_switch_app"):
            self.assertIs(by_id[identifier]["telemetry_allowed"], True)
        self.assertEqual(by_id["digitalhouses_aqara_switch_app"]["superseded_by"],
                         "digitalhouses_actions_app")
        self.assertEqual(by_id["digitalhouses_plex_agent"]["type"], "agent")
        self.assertEqual(by_id["digitalhouses_plex_agent"]["repository_directory"],
                         "digitalhouses_plex_agent")
        self.assertEqual(by_id["digitalhouses_plex_agent"]["release"]["version_source"],
                         "version_file")
        self.assertNotIn("unknown_product", by_id)
        self.assertNotIn("digitalhouses_stats", by_id)

    def test_registry_only_still_rejects_duplicate_product(self):
        with tempfile.TemporaryDirectory() as temp:
            fixture = Path(temp) / "repo"
            shutil.copytree(ROOT, fixture, ignore=shutil.ignore_patterns(".git", "__pycache__"))
            self.assertEqual(validate_repository(fixture, set()), [])
            registry = fixture / "product_registry.json"
            payload = json.loads(registry.read_text())
            payload["products"].append(payload["products"][0])
            registry.write_text(json.dumps(payload))
            with self.assertRaisesRegex(ValidationError, "duplicate product registry id"):
                validate_repository(fixture, set())


class MetadataTests(unittest.TestCase):
    def test_flat_metadata_parses_type(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "digitalhouses.app"
            path.write_text(
                "# DigitalHouses metadata\n\n type = linux_agent \n",
                encoding="utf-8",
            )
            self.assertEqual(
                parse_application_metadata(path),
                {"type": "linux_agent"},
            )

    def test_duplicate_metadata_key_is_rejected(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "digitalhouses.app"
            path.write_text(
                "type = haos_addon\ntype = linux_agent\n",
                encoding="utf-8",
            )
            with self.assertRaisesRegex(ValidationError, "duplicate key"):
                parse_application_metadata(path)

    def test_unknown_application_type_is_rejected(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "digitalhouses.app"
            path.write_text("type = mystery\n", encoding="utf-8")
            with self.assertRaisesRegex(
                ValidationError,
                "unsupported application type",
            ):
                parse_application_metadata(path)


class ProductNamingTests(unittest.TestCase):
    def _registry(self, **overrides):
        product = {
            "id": "digitalhouses_internet_app",
            "type": "app",
            "entity_prefix": "dh_internet_app",
            "display_name": "Internet App",
            "repository_directory": "digitalhouses_internet_app",
            "haos_slug": "digitalhouses_internet_app",
        }
        product.update(overrides)
        return {"products": [product]}

    def test_canonical_product_naming_is_accepted(self):
        validate_product_registry_naming(self._registry())

    def test_noncanonical_product_id_is_rejected(self):
        with self.assertRaisesRegex(
            ValidationError,
            "invalid canonical product id",
        ):
            validate_product_registry_naming(
                self._registry(id="dh_internet_app")
            )

    def test_product_type_must_match_identifier_suffix(self):
        with self.assertRaisesRegex(
            ValidationError,
            "registry type must be app",
        ):
            validate_product_registry_naming(
                self._registry(type="agent")
            )

    def test_entity_prefix_is_deterministic(self):
        with self.assertRaisesRegex(
            ValidationError,
            "entity_prefix must be dh_internet_app",
        ):
            validate_product_registry_naming(
                self._registry(entity_prefix="dh_app_internet")
            )


    def test_repository_directory_must_equal_canonical_id(self):
        with self.assertRaisesRegex(
            ValidationError,
            "repository_directory must equal canonical id",
        ):
            validate_product_registry_naming(
                self._registry(repository_directory="dh_internet_app")
            )

    def test_legacy_app_slug_requires_controlled_migration_marker(self):
        with self.assertRaisesRegex(
            ValidationError,
            "legacy haos_slug requires explicit",
        ):
            validate_product_registry_naming(
                self._registry(haos_slug="digitalhouses_internet")
            )

    def test_legacy_app_slug_with_controlled_migration_marker_is_accepted(self):
        validate_product_registry_naming(
            self._registry(
                haos_slug="digitalhouses_internet",
                slug_migration={
                    "status": "pending_controlled_reinstall",
                    "target": "digitalhouses_internet_app",
                },
            )
        )

    def test_external_legacy_app_slug_still_requires_migration_marker(self):
        with self.assertRaisesRegex(
            ValidationError,
            "legacy haos_slug requires explicit",
        ):
            validate_product_registry_naming(
                self._registry(
                    repository_directory=None,
                    haos_slug="dh_climate_app",
                )
            )

    def test_external_legacy_app_slug_with_migration_marker_is_accepted(self):
        validate_product_registry_naming(
            self._registry(
                id="digitalhouses_climate_app",
                entity_prefix="dh_climate_app",
                display_name="Climate App",
                repository_directory=None,
                haos_slug="dh_climate_app",
                slug_migration={
                    "status": "pending_controlled_reinstall",
                    "target": "digitalhouses_climate_app",
                },
            )
        )

class TypeContractTests(unittest.TestCase):
    def _write(self, path: Path, text: str = "") -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")

    def test_minimal_haos_addon_contract(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            app = root / "digitalhouses_example"
            self._write(
                app / "config.yaml",
                "version: 1.2.3\nslug: digitalhouses_example\narch:\n  - amd64\n",
            )
            self._write(
                app / "Dockerfile",
                'ARG BUILD_VERSION="1.2.3"\nARG BUILD_ARCH\n',
            )
            self._write(app / "DOCS.md", "# Docs\n")
            self._write(app / "CHANGELOG.md", "## 1.2.3\n")
            self._write(app / "rootfs/run.sh", "#!/usr/bin/env bash\n")
            self._write(app / "rootfs/app/app.py", "pass\n")
            self._write(app / "translations/en.yaml", "configuration: {}\n")
            self._write(app / "translations/ru.yaml", "configuration: {}\n")
            (app / "images").mkdir(parents=True)

            context = validate_haos_addon(root, app)
            self.assertEqual(context["version"], "1.2.3")

    def test_haos_version_drift_is_rejected(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            app = root / "digitalhouses_example"
            self._write(
                app / "config.yaml",
                "version: 1.2.3\nslug: digitalhouses_example\narch:\n  - amd64\n",
            )
            self._write(
                app / "Dockerfile",
                'ARG BUILD_VERSION="1.2.2"\nARG BUILD_ARCH\n',
            )
            self._write(app / "DOCS.md", "# Docs\n")
            self._write(app / "CHANGELOG.md", "## 1.2.3\n")
            self._write(app / "rootfs/run.sh", "#!/usr/bin/env bash\n")
            self._write(app / "rootfs/app/app.py", "pass\n")
            self._write(app / "translations/en.yaml", "configuration: {}\n")
            self._write(app / "translations/ru.yaml", "configuration: {}\n")
            (app / "images").mkdir(parents=True)

            with self.assertRaisesRegex(
                ValidationError,
                "does not match config version",
            ):
                validate_haos_addon(root, app)

    def test_minimal_linux_agent_contract(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            app = root / "digitalhouses_example"
            self._write(app / "VERSION", "0.1.0\n")
            self._write(app / "CHANGELOG.md", "## 0.1.0\n")
            self._write(app / "install.sh", "#!/usr/bin/env bash\n")
            self._write(app / "app/app.py", "pass\n")
            self._write(
                app / "systemd/digitalhouses_example.service",
                "[Service]\nExecStart=/bin/true\n",
            )

            context = validate_linux_agent(root, app)
            self.assertEqual(context["version"], "0.1.0")

    def test_linux_agent_requires_systemd_service(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            app = root / "digitalhouses_example"
            self._write(app / "VERSION", "0.1.0\n")
            self._write(app / "CHANGELOG.md", "## 0.1.0\n")
            self._write(app / "install.sh", "#!/usr/bin/env bash\n")
            self._write(app / "app/app.py", "pass\n")
            (app / "systemd").mkdir(parents=True)

            with self.assertRaisesRegex(ValidationError, r"\.service"):
                validate_linux_agent(root, app)


if __name__ == "__main__":
    unittest.main()

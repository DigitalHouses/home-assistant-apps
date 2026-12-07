import unittest
from pathlib import Path


APP_ROOT = Path(__file__).resolve().parents[1]
INSTALLER = APP_ROOT / "install.sh"
VERSION = APP_ROOT / "VERSION"


class ReleaseDeploymentContractTests(unittest.TestCase):
    def test_installer_has_no_main_default_for_production_source(self):
        installer = INSTALLER.read_text(encoding="utf-8")
        self.assertNotIn(
            'SOURCE_REF="${DIGITALHOUSES_SOURCE_REF:-main}"',
            installer,
        )
        self.assertIn(
            'SOURCE_REF="${DIGITALHOUSES_SOURCE_REF:-}"',
            installer,
        )

    def test_installer_requires_canonical_plex_release_tag_by_default(self):
        installer = INSTALLER.read_text(encoding="utf-8")
        self.assertIn('PRODUCT_ID="digitalhouses_plex_agent"', installer)
        self.assertIn('RELEASE_IDENTIFIER="${PRODUCT_ID}"', installer)
        self.assertIn(
            'ALLOW_NON_RELEASE_REF="${DIGITALHOUSES_ALLOW_NON_RELEASE_REF:-0}"',
            installer,
        )
        self.assertIn('EXPECTED_VERSION="${BASH_REMATCH[1]}"', installer)
        self.assertIn(
            'if [[ "${ALLOW_NON_RELEASE_REF}" != "1" ]]; then',
            installer,
        )

    def test_installer_uses_canonical_runtime_identity(self):
        installer = INSTALLER.read_text(encoding="utf-8")
        for expected in (
            'APP_NAME="${PRODUCT_ID}"',
            'SOURCE_PRODUCT_DIR="${PRODUCT_ID}"',
            'SERVICE_NAME="${APP_NAME}.service"',
            'GPU_SERVICE_NAME="${APP_NAME}_gpu_helper.service"',
            'APP_DIR="/opt/digitalhouses/${APP_NAME}"',
            'CONFIG_DIR="/etc/${APP_NAME}"',
            'STATE_DIR="/var/lib/${APP_NAME}"',
        ):
            self.assertIn(expected, installer)

    def test_installer_contains_controlled_legacy_runtime_migration(self):
        installer = INSTALLER.read_text(encoding="utf-8")
        for expected in (
            'LEGACY_APP_NAME="digitalhouses_plex_monitoring"',
            'MIGRATION_MARKER="${STATE_DIR}/.runtime_migrated_from_${LEGACY_APP_NAME}"',
            'BACKUP_DIR="/var/backups/${APP_NAME}"',
            'cp -a "${LEGACY_CONFIG_FILE}" "${CONFIG_FILE}"',
            'cp -a "${LEGACY_STATE_DIR}/." "${STATE_DIR}/"',
            'systemctl disable --now "${LEGACY_SERVICE_NAME}"',
            'restore_legacy_runtime()',
        ):
            self.assertIn(expected, installer)

    def test_installer_completes_canonical_mqtt_identity_migration(self):
        installer = INSTALLER.read_text(encoding="utf-8")
        self.assertIn(
            'CANONICAL_TOPIC_PREFIX="DigitalHouses/Global/digitalhouses_plex_agent"',
            installer,
        )
        self.assertIn(
            'LEGACY_TOPIC_PREFIX="DigitalHouses/Global/plex_monitoring"',
            installer,
        )
        self.assertIn("--migration-mqtt-cleanup", installer)
        self.assertIn(".ha_mqtt_identity_migrated_v1", installer)

    def test_installer_preserves_source_identity_and_configuration(self):
        installer = INSTALLER.read_text(encoding="utf-8")
        for expected in (
            'TELEMETRY_STATE_DIR="/var/lib/digitalhouses/${APP_NAME}"',
            'HA_MQTT_MIGRATION_MARKER="${STATE_DIR}/.ha_mqtt_identity_migrated_v1"',
            'if [[ ! -f "${CONFIG_FILE}" ]]; then',
            'SOURCE_SHA="$(git -C "${tmp_dir}/repo" rev-parse HEAD)"',
            """SOURCE_VERSION="$(tr -d '[:space:]' <"${SOURCE_APP}/VERSION")" """.strip(),
            'if [[ -n "${EXPECTED_VERSION}" && "${SOURCE_VERSION}" != "${EXPECTED_VERSION}" ]]; then',
            '} >"${APP_DIR}/BUILD_INFO"',
        ):
            self.assertIn(expected, installer)

    def test_bootstrap_selects_latest_stable_release(self):
        bootstrap = (APP_ROOT / "install-latest.sh").read_text(encoding="utf-8")
        self.assertIn("digitalhouses_plex_agent-v", bootstrap)
        self.assertIn(
            'DIGITALHOUSES_SOURCE_REF="${RELEASE_TAG}" bash "${installer}"',
            bootstrap,
        )


if __name__ == "__main__":
    unittest.main()

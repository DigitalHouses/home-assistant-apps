from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from validators.common import fail, load_yaml, require_files, validate_telemetry_library_pin


def validate_internet(root: Path, app: Path, context: dict[str, Any]) -> None:
    config = context["config"]
    options = config.get("options")
    schema = config.get("schema")
    if not isinstance(options, dict) or not isinstance(schema, dict):
        fail(f"{app.name}: options and schema must be mappings")

    if "router_ip" not in options:
        fail(f"{app.name}: router_ip must be an App option")
    try:
        shutdown_timeout = int(config.get("timeout") or 0)
    except (TypeError, ValueError):
        shutdown_timeout = 0
    if shutdown_timeout < 35:
        fail(
            f"{app.name}: timeout must allow guarded switch power restore "
            "(minimum 35 seconds)"
        )
    if "speedtest" not in options:
        fail(f"{app.name}: speedtest must be an App option")
    speedtest_options = options.get("speedtest")
    speedtest_schema = schema.get("speedtest")
    if not isinstance(speedtest_options, dict) or not isinstance(speedtest_schema, dict):
        fail(f"{app.name}: speedtest options and schema must be mappings")
    if speedtest_options.get("server_ids") != []:
        fail(f"{app.name}: server_ids must default to an empty list")
    # [int] loses multiple=true in the Home Assistant UI; a validated string
    # list renders as a multi-value field, and the App converts IDs to int.
    if speedtest_schema.get("server_ids") != ["match(^[1-9][0-9]*$)"]:
        fail(f"{app.name}: server_ids must support positive numeric multi-value UI")
    if "traffic" not in options:
        fail(f"{app.name}: traffic must be an App option")
    if options.get("telemetry_enabled") is not False:
        fail(f"{app.name}: telemetry_enabled must exist and default to false")
    if schema.get("telemetry_enabled") != "bool":
        fail(f"{app.name}: telemetry_enabled schema must be bool")
    for locale in ("en", "ru"):
        translation = load_yaml(app / "translations" / f"{locale}.yaml", root)
        consent = (translation.get("configuration") or {}).get("telemetry_enabled") or {}
        description = consent.get("description", "")
        if not all(marker in description for marker in (
            "Policy 3", "Machine ID", "PRODUCT_TELEMETRY_POLICY.md"
        )):
            fail(f"{app.name}: {locale} consent description must match the policy")
        if consent.get("name") != "Statistics collection consent":
            fail(f"{app.name}: {locale} consent option must have the standard label")

    if config.get("slug") != "digitalhouses_internet_app":
        fail(
            f"{app.name}: config slug must remain canonical "
            "'digitalhouses_internet_app'"
        )

    if config.get("stage") != "stable":
        fail(f"{app.name}: released Internet App stage must remain stable")
    if config.get("hassio_role") != "default":
        fail(
            f"{app.name}: release checks must not broaden Supervisor privileges"
        )

    expected_image = "ghcr.io/digitalhouses/digitalhouses_internet_app"
    if config.get("image") != expected_image:
        fail(
            f"{app.name}: production image must remain canonical "
            f"{expected_image!r}"
        )

    if "DH_SLUG_MIGRATION_MODE" in (config.get("environment") or {}):
        fail(f"{app.name}: completed slug migration mode must be removed")

    mappings = config.get("map") or []
    if any(
        isinstance(item, dict) and item.get("type") == "share"
        for item in mappings
    ):
        fail(
            f"{app.name}: temporary migration share mapping must be removed"
        )

    migration_path = app / "rootfs" / "app" / "slug_migration.py"
    if migration_path.exists():
        fail(f"{app.name}: completed slug migration runtime must be removed")

    traffic = options.get("traffic")
    if not isinstance(traffic, dict):
        fail(f"{app.name}: traffic options must be a mapping")
    expected_traffic_keys = {
        "traffic_download_total",
        "traffic_upload_total",
        "router_wan_status",
        "router_download_rate",
        "router_upload_rate",
    }
    if set(traffic) != expected_traffic_keys:
        fail(
            f"{app.name}: traffic binding contract must contain exactly "
            f"{sorted(expected_traffic_keys)!r}"
        )

    recovery = options.get("recovery")
    if not isinstance(recovery, dict):
        fail(f"{app.name}: recovery options must be a mapping")
    if recovery.get("mode") != "smart":
        fail(f"{app.name}: default recovery mode must be smart")

    for name in ("ont", "router"):
        target = recovery.get(name)
        if not isinstance(target, dict):
            fail(f"{app.name}: recovery.{name} must be a mapping")
        if target.get("action") not in {"button", "switch"}:
            fail(
                f"{app.name}: recovery.{name}.action must be button or switch"
            )

    discovery_path = app / "rootfs" / "app" / "discovery.py"
    discovery = discovery_path.read_text(encoding="utf-8")
    required = (
        'DEVICE_ID = "dh_internet_app"',
        'ENTITY_PREFIX = "dh_internet_app"',
        'MQTT_BASE_TOPIC = "DigitalHouses/Global/dh_internet_app"',
        '"name": "Version"',
        '"name": "Started at"',
        '"default_entity_id": "binary_sensor.internet_status"',
        '"unique_id": f"{ENTITY_PREFIX}_legacy_internet_status"',
        'EVENT_SCHEMA_VERSION = 2',
    )
    for value in required:
        if value not in discovery:
            fail(f"{app.name}: discovery contract is missing {value!r}")

    run_source = (app / "rootfs" / "run.sh").read_text(encoding="utf-8")
    app_source = (app / "rootfs" / "app" / "app.py").read_text(
        encoding="utf-8"
    )
    connectivity_source = (
        app / "rootfs" / "app" / "connectivity.py"
    ).read_text(encoding="utf-8")
    state_source = (app / "rootfs" / "app" / "state.py").read_text(
        encoding="utf-8"
    )
    contracts_path = app / "rootfs" / "app" / "contracts.py"
    contracts_test_path = app / "tests" / "test_contracts.py"
    control_path = app / "rootfs" / "app" / "control.py"
    control_test_path = app / "tests" / "test_control.py"
    require_files(
        root,
        [contracts_path, contracts_test_path, control_path, control_test_path],
    )
    contracts_source = contracts_path.read_text(encoding="utf-8")
    control_source = control_path.read_text(encoding="utf-8")

    consent_guard = app_source.find("if not self.config.telemetry_enabled:")
    if consent_guard < 0 or any(
        consent_guard > app_source.find(marker) or app_source.find(marker) < 0
        for marker in (
            "self.started_at =",
            "OutageTracker.load(",
            "self.telemetry = TelemetryClient(",
            "self.mqtt = create_mqtt_client(",
        )
    ):
        fail(f"{app.name}: consent must be checked before runtime initialization")
    if "Statistics collection consent not granted. Stopping application." not in app_source:
        fail(f"{app.name}: missing standard consent refusal log")

    for forbidden in (
        '${APP_VERSION:-unknown}',
        'os.getenv("APP_VERSION",',
    ):
        if forbidden in run_source or forbidden in app_source:
            fail(
                f"{app.name}: release version must not use silent fallback "
                f"{forbidden!r}"
            )

    for required_marker in (
        ': "${APP_VERSION:?APP_VERSION is required}"',
        'APP_VERSION = os.environ.get("APP_VERSION")',
        '"connectivity_observed": self.connectivity_observed',
        "except ConnectivityProbeError as exc:",
        "validate_machine_event(payload)",
        "Contract data error:",
    ):
        if required_marker not in run_source and required_marker not in app_source:
            fail(
                f"{app.name}: runtime contract hardening is missing "
                f"{required_marker!r}"
            )

    if "class ConnectivityProbeError" not in connectivity_source:
        fail(
            f"{app.name}: probe execution failures must remain distinct "
            "from observed connectivity-down results"
        )
    for required_marker in (
        "class ContractDataError",
        "def load_json_object(",
    ):
        if required_marker not in state_source:
            fail(
                f"{app.name}: persisted-state contract is missing "
                f"{required_marker!r}"
            )
    for required_marker in (
        "EVENT_SCHEMA_VERSION = 2",
        "def validate_machine_event(",
        "_EVENT_FIELDS",
    ):
        if required_marker not in contracts_source:
            fail(
                f"{app.name}: machine-event contract is missing "
                f"{required_marker!r}"
            )
    if "value_json.connectivity_observed" not in discovery:
        fail(
            f"{app.name}: connectivity entities must stay unavailable "
            "until a real probe observation exists"
        )

    for required_marker in (
        '"default_entity_id": f"button.{ENTITY_PREFIX}_refresh"',
        '"payload_press": "REFRESH_UI"',
        '"default_entity_id": f"button.{ENTITY_PREFIX}_check_updates"',
        '"payload_press": "CHECK_UPDATES"',
        '"default_entity_id": f"sensor.{ENTITY_PREFIX}_card"',
        '"default_entity_id": f"sensor.{ENTITY_PREFIX}_latest_version"',
        '"default_entity_id": f"binary_sensor.{ENTITY_PREFIX}_update_available"',
    ):
        if required_marker not in discovery:
            fail(
                f"{app.name}: compact control discovery is missing "
                f"{required_marker!r}"
            )
    for required_marker in (
        'STABLE_TAG = re.compile(',
        'digitalhouses_internet_app-v',
        'CHECK_INTERVAL_SECONDS = 24 * 3600',
        'class ReleaseChecker:',
        'class AppCard:',
    ):
        if required_marker not in control_source:
            fail(
                f"{app.name}: compact control runtime is missing "
                f"{required_marker!r}"
            )

    recovery_source = (app / "rootfs" / "app" / "recovery.py").read_text(
        encoding="utf-8"
    )
    if '"script"' in recovery_source or "'script'" in recovery_source:
        fail(f"{app.name}: script recovery action is forbidden")

    runtime = app / "rootfs" / "app"
    telemetry_path = runtime / "dh_lib_telemetry" / "__init__.py"
    sync_path = runtime / "dh_lib_sync" / "__init__.py"
    adapter_path = runtime / "telemetry.py"
    require_files(root, [telemetry_path, sync_path, adapter_path, app / "LIBRARIES.md"])
    telemetry_source = telemetry_path.read_text(encoding="utf-8")
    validate_telemetry_library_pin(app, telemetry_source)
    for value in (
        'SCHEMA_VERSION = 2',
        'TELEMETRY_POLICY_VERSION = 3',
        'STATE_FILE = Path("/data/telemetry.json")',
        'BASE_URL = "https://telemetry.digitalhouses.vip"',
        '"generated_id": generated_id',
        '"file_id": file_id',
        '"/v2/heartbeat"',
    ):
        if value not in telemetry_source:
            fail(f"{app.name}: telemetry contract is missing {value!r}")
    adapter = adapter_path.read_text(encoding="utf-8")
    if 'from dh_lib_telemetry import TelemetryClient' not in adapter or 'PRODUCT = "digitalhouses_internet_app"' not in adapter:
        fail(f"{app.name}: missing shared telemetry adapter")
    if 'from dh_lib_sync import publish_sync' not in app_source:
        fail(f"{app.name}: missing shared Sync publication")
    if '"DELETE_TELEMETRY"' in app_source or '"DELETE_TELEMETRY"' in discovery:
        fail(f"{app.name}: legacy deletion command is forbidden in Policy 3")

    validate_presentation_examples(root, app, discovery)
    validate_config_translations(root, app, schema)


def validate_config_translations(
    root: Path,
    app: Path,
    schema: dict[str, Any],
) -> None:
    paths = [
        app / "translations" / "en.yaml",
        app / "translations" / "ru.yaml",
    ]
    require_files(root, paths)

    def validate_level(
        schema_level: dict[str, Any],
        translations_level: dict[str, Any],
        *,
        locale: str,
        prefix: str = "",
    ) -> None:
        for key, value in schema_level.items():
            option_path = f"{prefix}.{key}" if prefix else key
            entry = translations_level.get(key)
            if not isinstance(entry, dict):
                fail(
                    f"{app.name}: {locale} translation missing "
                    f"{option_path!r}"
                )
            if not str(entry.get("name") or "").strip():
                fail(
                    f"{app.name}: {locale} translation {option_path!r} "
                    "must have a name"
                )
            if not str(entry.get("description") or "").strip():
                fail(
                    f"{app.name}: {locale} translation {option_path!r} "
                    "must have a description"
                )
            if isinstance(value, dict):
                fields = entry.get("fields")
                if not isinstance(fields, dict):
                    fail(
                        f"{app.name}: {locale} translation {option_path!r} "
                        "must use nested fields"
                    )
                validate_level(
                    value,
                    fields,
                    locale=locale,
                    prefix=option_path,
                )

    for path in paths:
        payload = load_yaml(path, root)
        configuration = (
            payload.get("configuration")
            if isinstance(payload, dict)
            else None
        )
        if not isinstance(configuration, dict):
            fail(
                f"{app.name}: invalid configuration translations in "
                f"{path.name}"
            )
        validate_level(
            schema,
            configuration,
            locale=path.stem,
        )


def validate_presentation_examples(
    root: Path,
    app: Path,
    discovery: str,
) -> None:
    global_path = (
        app / "examples" / "packages" / "dh_internet_app_global_package.yaml"
    )
    notification_path = (
        app / "examples" / "packages" / "dh_internet_app_notification_local_package.yaml"
    )
    notification_ru_path = (
        app
        / "examples"
        / "packages"
        / "locales"
        / "ru"
        / "dh_internet_app_notification_local_package.yaml"
    )
    dashboard_path = (
        app / "examples" / "lovelace" / "dh_internet_app_dashboard.yaml"
    )
    control_card_path = (
        app / "examples" / "lovelace" / "internet_app_card_ru.yaml"
    )
    require_files(
        root,
        [
            global_path,
            notification_path,
            notification_ru_path,
            dashboard_path,
            control_card_path,
        ],
    )

    global_package = load_yaml(global_path, root)
    notification = load_yaml(notification_path, root)
    notification_ru = load_yaml(notification_ru_path, root)
    dashboard = load_yaml(dashboard_path, root)

    if (
        not isinstance(global_package, dict)
        or "dh_internet_app_global_package" not in global_package
    ):
        fail(f"{app.name}: invalid global presentation package")
    if (
        not isinstance(notification, dict)
        or "dh_internet_app_notification_local_package" not in notification
    ):
        fail(f"{app.name}: invalid notification package")
    if (
        not isinstance(notification_ru, dict)
        or "dh_internet_app_notification_local_package" not in notification_ru
    ):
        fail(f"{app.name}: invalid Russian notification package")
    if not isinstance(dashboard, dict) or dashboard.get("path") != "internet":
        fail(f"{app.name}: invalid reference dashboard")

    global_text = global_path.read_text(encoding="utf-8")
    notification_text = notification_path.read_text(encoding="utf-8")
    notification_ru_text = notification_ru_path.read_text(encoding="utf-8")
    dashboard_text = dashboard_path.read_text(encoding="utf-8")
    control_card_text = control_card_path.read_text(encoding="utf-8")

    for required_marker in (
        "sensor.dh_internet_app_card",
        "sensor.dh_internet_app_version",
        "sensor.dh_internet_app_latest_version",
        "binary_sensor.dh_internet_app_update_available",
        "binary_sensor.dh_internet_app_internet",
        "button.dh_internet_app_refresh",
        "button.dh_internet_app_check_updates",
        "update.digitalhouses_internet_app_update",
        "perform_action: update.install",
        "backup: true",
        "perform_action: hassio.app_restart",
        "app: 8133339d_digitalhouses_internet_app",
        "Обновить",
        "Версия",
    ):
        if required_marker not in control_card_text:
            fail(
                f"{app.name}: compact control card is missing "
                f"{required_marker!r}"
            )
    if "perform_action: homeassistant.update_entity" in control_card_text:
        fail(
            f"{app.name}: Version chip must use the App-owned release check"
        )
    if "app: digitalhouses_internet_app" in control_card_text:
        fail(
            f"{app.name}: restart must use the Supervisor installation slug, "
            "not the unprefixed config slug"
        )

    if "automation:" in global_text:
        fail(f"{app.name}: global package must remain Recorder-only")
    for text in (notification_text, notification_ru_text):
        for required_marker in (
            "event.dh_internet_app_event",
            "- id: dh_internet_app_notifications",
            "trigger: event.received",
            "condition: trigger",
            "trigger.to_state.attributes",
        ):
            if required_marker not in text:
                fail(
                    f"{app.name}: notification package is missing "
                    f"{required_marker!r}"
                )
        for forbidden_marker in (
            "event: dh_internet_app_notification",
            "notification_schema_version",
            "kind: contract_error",
            "failure_class:",
            "machine_schema_version",
        ):
            if forbidden_marker in text:
                fail(
                    f"{app.name}: notification package must use direct delivery; "
                    f"found legacy marker {forbidden_marker!r}"
                )

    for locale, text in (
        ("English", notification_text),
        ("Russian", notification_ru_text),
    ):
        if "persistent_notification.create" not in text:
            fail(
                f"{app.name}: {locale} notification example must use "
                "the public direct delivery action"
            )
        if "script.write2log" in text:
            fail(
                f"{app.name}: {locale} public notification example must not "
                "depend on installation-local script.write2log"
            )
        if "speedtest_failed" in text:
            fail(f"{app.name}: {locale} must not notify technical Speedtest failures")

    if "dh_internet_app_" not in dashboard_text:
        fail(f"{app.name}: dashboard must use canonical entities")
    for required_marker in (
        "heading: Internet Status",
        "heading: Current Performance",
        "heading: Router",
        "heading: Quality",
        "heading: Monthly Statistics",
        "heading: Recent Speedtests",
        "heading: Recovery Control",
        "sensor.dh_internet_app_router_download_rate",
        "sensor.dh_internet_app_router_upload_rate",
        "sensor.dh_internet_app_traffic_download_month",
        "sensor.dh_internet_app_traffic_upload_month",
        "primary: DL This Month",
        "primary: UL This Month",
        "Unavailable",
        "sensor.dh_internet_app_card",
        "button.dh_internet_app_refresh",
        "button.dh_internet_app_check_updates",
        "app: 8133339d_digitalhouses_internet_app",
    ):
        if required_marker not in dashboard_text:
            fail(
                f"{app.name}: reference dashboard is missing "
                f"{required_marker!r}"
            )
    if "type: custom:auto-entities" in dashboard_text:
        fail(
            f"{app.name}: reference dashboard must use the maintained direct "
            "Router/traffic presentation"
        )

    discovered = {
        item.replace("{ENTITY_PREFIX}", "dh_internet_app")
        for item in re.findall(
            r'"default_entity_id":\s*f?"([^"]+)"',
            discovery,
        )
    }
    dashboard_entities = set(
        re.findall(
            r"\b(?:sensor|binary_sensor|button|number|event)\."
            r"dh_internet_app_[a-z0-9_]+",
            dashboard_text,
        )
    )
    missing = sorted(dashboard_entities - discovered)
    if missing:
        fail(
            f"{app.name}: dashboard references undiscovered entities: "
            + ", ".join(missing)
        )

from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4, UUID

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from digitalhouses_stats.main import app
from digitalhouses_stats.db import engine

PRODUCT = "digitalhouses_system_globals_app"
OLD_TOKEN = "ab" * 32
NEW_TOKEN = "cd" * 32


@pytest.fixture(autouse=True)
def clean():
    with engine.begin() as conn:
        conn.execute(text("DELETE FROM heartbeats"))
        conn.execute(text("DELETE FROM installations"))


def uuid8():
    raw = bytearray(uuid4().bytes)
    raw[6] = (raw[6] & 15) | 128
    return UUID(bytes=bytes(raw))


def v1(old, token=OLD_TOKEN, version="0.1.34", country="KZ"):
    return TestClient(app).post("/v1/heartbeat", json={
        "schema": 1, "telemetry_policy_version": 2, "product": PRODUCT,
        "version": version, "installation_id": str(old),
    }, headers={"Authorization": "Bearer " + token, "CF-IPCountry": country})


def v2(new, old=None, token=NEW_TOKEN, old_token=None, country="DE", **changes):
    payload = dict(schema=2, telemetry_policy_version=3, product=PRODUCT,
                   version="0.1.35", generated_id=str(new),
                   file_id=str(old) if old is not None else None)
    payload.update(changes)
    headers = {"Authorization": "Bearer " + token, "CF-IPCountry": country}
    if old_token is not None:
        headers["X-DH-File-Token"] = old_token
    return TestClient(app).post("/v2/heartbeat", json=payload, headers=headers)


def rows():
    with engine.begin() as conn:
        installs = conn.execute(text("SELECT installation_id, created_at, installation_token_hash FROM installations ORDER BY created_at")).all()
        beats = conn.execute(text("SELECT id, installation_id, received_at, version, country, telemetry_policy_version FROM heartbeats ORDER BY id")).all()
    return installs, beats


def test_move_history_repeat_reinstall_and_v1():
    old, new, unrelated = uuid4(), uuid8(), uuid4()
    assert v1(old).status_code == 204
    assert v1(old, version="0.1.33", country="FR").status_code == 204
    assert v1(unrelated).status_code == 204
    before, beats_before = rows()
    assert v2(new, old, old_token=OLD_TOKEN).status_code == 204
    after, beats = rows()
    assert len(after) == 2
    assert next(r for r in after if r[0] == new)[1] == next(r for r in before if r[0] == old)[1]
    assert [tuple(r) for r in beats[:3]] == [
        (r[0], new if r[1] == old else r[1], *r[2:]) for r in beats_before
    ]
    assert v2(new, old, old_token=OLD_TOKEN).status_code == 204
    assert v2(new, new).status_code == 204
    assert v2(new).status_code == 204
    assert v1(unrelated).status_code == 204
    assert len(rows()[0]) == 2
    assert len(rows()[1]) == 8


@pytest.mark.parametrize("bad_old_token", [None, "xx", "ef"*32, "a"*65])
def test_bad_old_token_preserves_source(bad_old_token):
    old, new = uuid4(), uuid8()
    assert v1(old).status_code == 204
    previous, beats = rows()
    assert v2(new, old, old_token=bad_old_token).status_code == 204
    after, new_beats = rows()
    assert len(after) == 2
    assert previous[0] in after
    assert beats[0] == new_beats[0]


def test_existing_target_and_merge():
    old, new = uuid4(), uuid8()
    assert v1(old).status_code == 204
    assert v2(new).status_code == 204
    before = rows()
    assert v2(new, old, token="ef"*32, old_token=OLD_TOKEN).status_code == 401
    assert rows() == before
    assert v2(new, old, old_token=OLD_TOKEN).status_code == 204
    after, beats = rows()
    assert len(after) == 1 and after[0][0] == new
    assert after[0][1] == min(r[1] for r in before[0])
    assert all(r[1] == new for r in beats)
    assert len(beats) == 3


def test_uuid8_source_and_missing_source():
    old, new, missing = uuid8(), uuid8(), uuid4()
    assert v2(old, missing, token=OLD_TOKEN, old_token=OLD_TOKEN).status_code == 204
    assert v2(new, old, old_token=OLD_TOKEN).status_code == 204
    assert len(rows()[0]) == 1


def test_concurrent_v2_requests():
    old, new = uuid4(), uuid8()
    assert v1(old).status_code == 204
    with ThreadPoolExecutor(max_workers=6) as executor:
        results = list(executor.map(lambda _: v2(new, old, old_token=OLD_TOKEN).status_code, range(8)))
    assert results == [204] * 8
    assert len(rows()[0]) == 1
    assert len(rows()[1]) == 9


def test_v2_validation():
    new = uuid8()
    for changes in [dict(schema=1), dict(telemetry_policy_version=2),
                    dict(generated_id=str(uuid4())), dict(file_id=str(UUID(int=0))),
                    dict(machine_id="not allowed")]:
        assert v2(new, **changes).status_code == 422
    assert v2(new, token="wrong").status_code == 401
    assert rows() == ([], [])


def test_migration_does_not_emit_registration_toast(tmp_path, monkeypatch):
    from digitalhouses_stats.main import settings
    monkeypatch.setattr(settings, "journal_path", str(tmp_path / "journal.sqlite3"))
    old, new = uuid4(), uuid8()
    with TestClient(app):
        assert v1(old).status_code == 204
        journal = app.state.journal
        assert v2(new, old, old_token=OLD_TOKEN, country="KZ").status_code == 204
        events = journal.snapshot()["rows"]
        assert [r["code"] for r in events].count("installation_new") == 1
        assert [r["code"] for r in events].count("version_upgraded") == 1
        serialized = str(events)
        assert OLD_TOKEN not in serialized and NEW_TOKEN not in serialized
        assert str(old) not in serialized
        upgrade = next(r for r in events if r["code"] == "version_upgraded")
        assert upgrade["params"]["installation_id"] == str(new)
        assert all(str(new) not in r.get("message", "") for r in events)
        assert all("installation_id" not in r["params"] for r in events if r["code"] == "installation_new")


def test_failed_transaction_preserves_old_record(monkeypatch):
    from digitalhouses_stats import main
    old, new = uuid4(), uuid8()
    assert v1(old).status_code == 204
    before = rows()
    def fail(*args, **kwargs):
        raise RuntimeError("simulated failure before commit")
    monkeypatch.setattr(main, "_record_heartbeat", fail)
    with pytest.raises(RuntimeError, match="simulated failure"):
        v2(new, old, old_token=OLD_TOKEN)
    assert rows() == before


def test_product_scope():
    old, new = uuid4(), uuid8()
    assert v1(old).status_code == 204
    assert v2(new, old, old_token=OLD_TOKEN, product="digitalhouses_internet_app").status_code == 204
    assert {r[0] for r in rows()[0]} == {old, new}


def test_public_body_limit_and_no_delete():
    client = TestClient(app)
    assert client.post("/v2/heartbeat", content=b"x"*2049,
                       headers={"Content-Type": "application/json"}).status_code == 413
    assert client.delete("/v2/installation").status_code == 404


def test_v2_exclusions_filter_every_statistics_endpoint():
    from digitalhouses_stats.dashboard_api import app as dashboard_app
    from sqlalchemy.exc import IntegrityError

    old, own, client, legacy, future = uuid4(), uuid8(), uuid8(), uuid4(), uuid8()
    dashboard = TestClient(dashboard_app)

    def stat(path, include):
        response = dashboard.get("/v1/stats/" + path, params={"include_excluded": include})
        assert response.status_code == 200, response.text
        return response.json()

    with engine.begin() as conn:
        conn.execute(text('DELETE FROM "exclude"'))
    try:
        with pytest.raises(IntegrityError):
            with engine.begin() as conn:
                conn.execute(text('INSERT INTO "exclude" (installation_id) VALUES (:id)'), {"id": old})
        with engine.begin() as conn:
            for identifier in (own, future):
                conn.execute(text('INSERT INTO "exclude" (installation_id, comment) VALUES (:id, :comment)'),
                             {"id": identifier, "comment": "Test exclusion"})
        # A future exclusion must not remove an old v1 registration prematurely.
        assert v1(old, country="KZ").status_code == 204
        assert stat("summary", False)["observed_installations"] == 1
        with engine.begin() as conn:
            conn.execute(text("UPDATE installations SET created_at = CURRENT_DATE - interval '12 hours' WHERE installation_id = :id"), {"id": old})
            conn.execute(text("UPDATE heartbeats SET received_at = CURRENT_DATE - interval '12 hours' WHERE installation_id = :id"), {"id": old})
        assert v2(own, old, old_token=OLD_TOKEN, country="KZ").status_code == 204
        assert v2(client, country="DE", product="digitalhouses_internet_app").status_code == 204
        assert v1(legacy, country="FR").status_code == 204
        all_rows = rows()
        assert len(all_rows[0]) == 3 and len(all_rows[1]) == 4

        for include, expected, beats, expected_countries in [
            (True, 3, 4, {"KZ", "DE", "FR"}),
            (False, 2, 2, {"DE", "FR"}),
        ]:
            summary = stat("summary", include)
            assert summary["observed_installations"] == expected
            assert summary["protocol_v1"] == 1
            assert summary["protocol_v2"] == expected - 1
            for field in ("active_24h", "active_7d", "active_30d"):
                assert summary[field] == expected
            assert summary["heartbeats"] == beats
            assert sum(r["observed_installations"] for r in stat("products", include)) == expected
            assert sum(r["observed_installations"] for r in stat("versions", include)) == expected
            countries = stat("countries", include)
            assert {r["country"] for r in countries} == expected_countries
            assert sum(r["observed_installations"] for r in countries) == expected
            assert sum(r["heartbeats"] for r in stat("history?days=7", include)) == beats
            hist = stat("installation-history?days=7", include)
            assert hist[-1]["total_installations"] == expected
            assert hist[-1]["active_installations"] == expected
            assert hist[-2]["total_installations"] == int(include)
        # Explicit scope partitions the same retained statistics across all endpoints.
        def scoped(path, scope):
            response = dashboard.get("/v1/stats/" + path, params={"scope": scope})
            assert response.status_code == 200, response.text
            return response.json()
        for endpoint in ("summary", "products", "versions", "countries", "history?days=7", "installation-history?days=7"):
            assert scoped(endpoint, "all") == stat(endpoint, True)
            assert scoped(endpoint, "client") == stat(endpoint, False)
        mine = scoped("summary", "my")
        assert mine["observed_installations"] == 1
        assert mine["protocol_v1"] == 0
        assert mine["protocol_v2"] == 1
        assert mine["heartbeats"] == 2
        assert mine["active_7d"] == 1
        assert sum(r["observed_installations"] for r in scoped("products", "my")) == 1
        assert sum(r["observed_installations"] for r in scoped("versions", "my")) == 1
        assert {r["country"] for r in scoped("countries", "my")} == {"KZ"}
        assert sum(r["heartbeats"] for r in scoped("history?days=7", "my")) == 2
        assert scoped("installation-history?days=7", "my")[-1]["total_installations"] == 1
        assert scoped("installation-history?days=7", "my")[-2]["total_installations"] == 1
        assert dashboard.get("/v1/stats/summary", params={"scope": "unknown"}).status_code == 422
        assert dashboard.get("/v1/stats/summary").json() == stat("summary", True)
        assert rows() == all_rows  # Reporting never modifies raw telemetry.
        with engine.begin() as conn:
            conn.execute(text('DELETE FROM "exclude" WHERE installation_id = :id'), {"id": own})
        assert scoped("summary", "my")["observed_installations"] == 0
        assert scoped("summary", "my")["heartbeats"] == 0
        assert stat("summary", False)["observed_installations"] == 3
        assert stat("summary", False)["heartbeats"] == 4
        assert stat("installation-history?days=7", False)[-2]["total_installations"] == 1
    finally:
        with engine.begin() as conn:
            conn.execute(text('DELETE FROM "exclude"'))


def test_heartbeats_today_almaty_midnight_and_scope():
    from datetime import datetime, timedelta
    from zoneinfo import ZoneInfo
    from digitalhouses_stats.dashboard_api import app as dashboard_app

    own, external = uuid8(), uuid8()
    dashboard = TestClient(dashboard_app)
    def summary(include):
        response = dashboard.get("/v1/stats/summary", params={"include_excluded": include})
        assert response.status_code == 200
        return response.json()

    try:
        with engine.begin() as conn:
            conn.execute(text('INSERT INTO "exclude" (installation_id, comment) VALUES (:id, :comment)'),
                         {"id": own, "comment": "Own installation"})
        assert v2(own).status_code == 204
        assert v2(external).status_code == 204
        assert v2(external).status_code == 204
        assert v2(external).status_code == 204
        midnight = datetime.now(ZoneInfo("Asia/Almaty")).replace(hour=0, minute=0, second=0, microsecond=0)
        with engine.begin() as conn:
            ids = conn.execute(text("SELECT id FROM heartbeats WHERE installation_id = :id ORDER BY id"), {"id": external}).scalars().all()
            conn.execute(text("UPDATE heartbeats SET received_at = :ts WHERE id = :id"),
                         {"id": ids[0], "ts": midnight - timedelta(microseconds=1)})
            conn.execute(text("UPDATE heartbeats SET received_at = :ts WHERE id = :id"),
                         {"id": ids[1], "ts": midnight})
            conn.execute(text("UPDATE heartbeats SET received_at = :ts WHERE id = :id"),
                         {"id": ids[2], "ts": midnight})
            conn.execute(text("UPDATE heartbeats SET received_at = :ts WHERE installation_id = :id"),
                         {"id": own, "ts": midnight})
        assert summary(True)["heartbeats"] == 4
        assert summary(True)["heartbeats_today"] == 3
        assert summary(False)["heartbeats"] == 3
        assert summary(False)["heartbeats_today"] == 2
        assert dashboard.get("/v1/stats/summary", params={"scope": "my"}).json()["heartbeats_today"] == 1
        # Simulate a day with no reports yet: total survives, today's count is zero.
        with engine.begin() as conn:
            conn.execute(text("UPDATE heartbeats SET received_at = :ts"),
                         {"ts": midnight - timedelta(microseconds=1)})
        assert summary(True)["heartbeats_today"] == 0
        assert summary(False)["heartbeats_today"] == 0
        assert summary(True)["heartbeats"] == 4
    finally:
        with engine.begin() as conn:
            conn.execute(text('DELETE FROM "exclude" WHERE installation_id = :id'), {"id": own})

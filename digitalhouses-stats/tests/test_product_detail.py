from datetime import datetime, timedelta, timezone
from uuid import UUID, uuid4

from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.orm import Session

from digitalhouses_stats.dashboard_api import app
from digitalhouses_stats.db import engine
from digitalhouses_stats.product_detail import product_detail

PRODUCT = "digitalhouses_internet_app"
OTHER = "digitalhouses_network_app"


def test_product_detail_scope_and_registration_history(monkeypatch):
    now = datetime(2026, 12, 2, 12, tzinfo=timezone.utc)
    a, b, c, other = [uuid4() for _ in range(4)]
    own = UUID("00000000-0000-8000-8000-000000000432")
    catalog = ({PRODUCT: {"version": "0.1.29", "published_at": (now-timedelta(days=3)).isoformat()}},
               {"status": "fresh", "checked_at": now.isoformat()})
    identities = [a, b, c, own, other]
    try:
        with engine.begin() as conn:
            for identity, product, age in [(a, PRODUCT, 35), (b, PRODUCT, 5), (c, PRODUCT, 2),
                                           (own, PRODUCT, 1), (other, OTHER, 1)]:
                conn.execute(text("INSERT INTO installations(product,installation_id,installation_token_hash,created_at) VALUES (:p,:i,:h,:t)"),
                             {"p": product, "i": identity, "h": "a"*64, "t": now-timedelta(days=age)})
            conn.execute(text('INSERT INTO "exclude"(installation_id,comment) VALUES (:i,:c)'),
                         {"i": own, "c": "detail test"})
            for identity, product, days, country, version in [
                (a, PRODUCT, 35, "DE", "0.1.26"), (a, PRODUCT, 1, "KZ", "0.1.29"),
                (b, PRODUCT, 5, "KZ", "0.1.28"), (b, PRODUCT, 4, "KZ", "0.1.28"),
                (c, PRODUCT, 2, "NL", "0.1.29"), (own, PRODUCT, 1, "US", "0.1.29"),
                (other, OTHER, 1, "FR", "0.1.29"),
            ]:
                conn.execute(text("INSERT INTO heartbeats(product,installation_id,version,country,telemetry_policy_version,received_at) VALUES (:p,:i,:v,:c,3,:t)"),
                             {"p":product,"i":identity,"v":version,"c":country,"t":now-timedelta(days=days)})
        with Session(engine) as db:
            result = product_detail(db, product=PRODUCT, scope="client", catalog=catalog, now=now)
            ours = product_detail(db, product=PRODUCT, scope="my", catalog=catalog, now=now)
            all_data = product_detail(db, product=PRODUCT, scope="all", catalog=catalog, now=now)
            empty = product_detail(db, product=OTHER, scope="my", catalog=catalog, now=now)
        assert (result["observed_installations"], result["new_7d"], result["country_count"],
                result["current"], result["active_7d"]) == (3, 2, 2, 2, 3)
        assert [g["country"] for g in result["countries"]] == ["KZ", "NL"]
        assert [(r["version"], r["observed_installations"], r["status"])
                for r in result["countries"][0]["versions"]] == [
                    ("0.1.29", 1, "current"), ("0.1.28", 1, "outdated")]
        assert len(result["history"]) == 30
        assert result["history"][0]["total_installations"] == 1
        assert result["history"][-1]["total_installations"] == 3
        assert sum(r["new_installations"] for r in result["history"]) == 2
        assert len(result["recent"]) == 3
        assert result["recent"][-1] == {"registered_at":(now-timedelta(days=35)).isoformat(),
                                         "country":"DE","version":"0.1.26"}
        assert ours["observed_installations"] == 1 and ours["countries"][0]["country"] == "US"
        assert all_data["observed_installations"] == 4
        assert empty["countries"] == [] and empty["recent"] == [] and empty["observed_installations"] == 0
        assert all(r["total_installations"] == 0 for r in empty["history"])
        monkeypatch.setattr("digitalhouses_stats.product_detail.get_releases", lambda: catalog)
        client = TestClient(app)
        response = client.get("/v1/stats/product-detail", params={"product":PRODUCT,"scope":"my"})
        assert response.status_code == 200
        assert "installation_id" not in response.text and str(own) not in response.text
        assert client.get("/v1/stats/product-detail?product=invalid").status_code == 400
        assert client.get("/v1/stats/product-detail").status_code == 422
        assert client.get("/v1/stats/product-detail?product="+PRODUCT+"&scope=bad").status_code == 422
    finally:
        with engine.begin() as conn:
            for identity in identities:
                conn.execute(text("DELETE FROM heartbeats WHERE installation_id=:i"), {"i":identity})
                conn.execute(text("DELETE FROM installations WHERE installation_id=:i"), {"i":identity})
            conn.execute(text('DELETE FROM "exclude" WHERE installation_id=:i'), {"i":own})

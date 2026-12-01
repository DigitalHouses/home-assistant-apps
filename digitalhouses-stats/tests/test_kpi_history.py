from datetime import datetime, timedelta, timezone
from uuid import UUID, uuid4

from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.orm import Session

from digitalhouses_stats.dashboard_api import app
from digitalhouses_stats.db import engine
from digitalhouses_stats.kpi_history import METRICS, kpi_history
from digitalhouses_stats.product_detail import product_detail
from digitalhouses_stats.stats import countries, products, summary

P = "digitalhouses_internet_app"


def test_kpi_history_real_rolling_windows_and_scope(monkeypatch):
    # Isolated IDs; no changes to unrelated telemetry. Use current time so
    # the existing snapshot APIs can be compared with the same fixture.
    now = datetime.now(timezone.utc)
    a,b,c = [uuid4() for _ in range(3)]
    own = UUID("00000000-0000-8000-8000-000000000567")
    ids = [a,b,c,own]
    catalog = ({P:{"version":"0.1.29","published_at":(now-timedelta(days=2)).isoformat()}},
               {"status":"fresh","checked_at":now.isoformat()})
    # Reset the CI database like existing stats tests, not the running service.
    with engine.begin() as conn:
        conn.execute(text("DELETE FROM heartbeats"))
        conn.execute(text("DELETE FROM installations"))
        for identity, age in [(a,40),(b,6),(c,.5),(own,.25)]:
            conn.execute(text("INSERT INTO installations(product,installation_id,installation_token_hash,created_at) VALUES (:p,:i,:h,:t)"),
                         {"p":P,"i":identity,"h":"a"*64,"t":now-timedelta(days=age)})
        conn.execute(text('INSERT INTO "exclude"(installation_id,comment) VALUES (:i,:c)'),{"i":own,"c":"kpi history test"})
        for identity,age,version,country,policy in [
            (a,40,"0.1.26","DE",1),(a,3,"0.1.28","DE",1),(a,.1,"0.1.29","KZ",3),
            (b,6,"0.1.28","KZ",1),(b,5,"0.1.28","KZ",1),
            (c,.5,"0.1.29","NL",3),(own,.25,"0.1.29","US",3)]:
            conn.execute(text("INSERT INTO heartbeats(product,installation_id,version,country,telemetry_policy_version,received_at) VALUES (:p,:i,:v,:c,:policy,:t)"),
                         {"p":P,"i":identity,"v":version,"c":country,"policy":policy,"t":now-timedelta(days=age)})
    try:
        with Session(engine) as db:
            def hist(metric,scope="client",product=P,days=7):
                return kpi_history(db,metric=metric,scope=scope,product=product,days=days,now=now,catalog=catalog)
            values={"total":3,"reported_total":3,"products":1,"reporting_products":1,"countries":2,
                    "new_24h":1,"new_7d":2,"new_30d":2,
                    "active_24h":2,"active_7d":3,"active_30d":3,
                    "updates_24h":1,"updates_7d":2,"updates_30d":2,
                    "current":2,"outdated":1,"current_share":66.7,"latest_active_share":66.7,
                    "protocol":66.7,"heartbeats":6,"last_heartbeat":8640}
            for metric, expected in values.items():
                data=hist(metric)
                assert data["value"]==expected,(metric,data)
                assert len(data["points"])==7 and data["points"][-1]["at"]==now.isoformat()
            assert set(values)|{"heartbeats_today"}==METRICS
            assert len(hist("heartbeats_today")["points"])==7
            assert hist("new_24h")["points"][-2]["value"]==0
            assert hist("new_7d")["points"][0]["value"]==1
            assert hist("total")["points"][0]["value"]==2
            assert hist("new_24h","my")["value"]==1
            assert hist("new_24h","all")["value"]==2
            recent=hist("new_24h")["recent"]
            assert len(recent)==1 and recent[0]["country"]=="NL" and recent[0]["version"]=="0.1.29"
            assert hist("new_30d",product="digitalhouses_network_app")["value"]==0
            totals=summary(db,scope="client")
            p=next(row for row in products(db,scope="client") if row["product"]==P)
            detail=product_detail(db,product=P,scope="client",now=now,catalog=catalog)
            geography=countries(db,product=P,scope="client")
            for k in ("new_24h","new_7d","new_30d","active_24h","active_7d","active_30d"):
                assert totals[k]==p[k]==detail[k]==hist(k)["value"]
                assert sum(row[k] for row in geography)==p[k]
                assert all(sum(child[k] for child in row["products"])==row[k] for row in geography)
        monkeypatch.setattr("digitalhouses_stats.kpi_history.get_releases",lambda:catalog)
        client=TestClient(app)
        r=client.get("/v1/stats/kpi-history",params={"metric":"new_24h","scope":"my","product":P,"days":14})
        assert r.status_code==200,r.text
        assert r.json()["value"]==1 and len(r.json()["points"])==14
        assert "installation_id" not in r.text and str(own) not in r.text
        assert client.get("/v1/stats/kpi-history?metric=invalid").status_code==400
        assert client.get("/v1/stats/kpi-history?metric=total&product=invalid").status_code==400
        assert client.get("/v1/stats/kpi-history?metric=total&days=8").status_code==400
        assert client.get("/v1/stats/kpi-history?metric=total&scope=invalid").status_code==422
    finally:
        with engine.begin() as conn:
            for identity in ids:
                conn.execute(text("DELETE FROM heartbeats WHERE installation_id=:i"),{"i":identity})
                conn.execute(text("DELETE FROM installations WHERE installation_id=:i"),{"i":identity})
            conn.execute(text('DELETE FROM "exclude" WHERE installation_id=:i'),{"i":own})

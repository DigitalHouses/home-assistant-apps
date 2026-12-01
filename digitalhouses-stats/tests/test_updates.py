from datetime import datetime, timedelta, timezone
import uuid

from sqlalchemy import text
from sqlalchemy.orm import Session

from digitalhouses_stats.db import engine
from digitalhouses_stats.updates import semver, updates, release_detail
from digitalhouses_stats.release_catalog import parse_release
from digitalhouses_stats.dashboard_api import app
from fastapi.testclient import TestClient

PRODUCT="digitalhouses_internet_app"


def test_semver_and_release_metadata():
    assert semver("0.1.107") > semver("0.1.96")
    assert semver("1.0.0") > semver("1.0.0-rc.2") > semver("1.0.0-rc.1")
    assert semver("1.0.0+build.2") == semver("1.0.0+build.1")
    base={"tag_name":PRODUCT+"-v0.2.0","published_at":"2026-11-01T00:00:00Z"}
    assert parse_release(base)[0]==PRODUCT
    assert parse_release({**base,"draft":True}) is None
    assert parse_release({**base,"prerelease":True}) is None
    assert parse_release({**base,"tag_name":"unknown-v1.0.0"}) is None
    assert parse_release({**base,"published_at":"bad"}) is None



def test_catalog_returns_cached_snapshot_without_waiting(monkeypatch):
    import io
    import json
    import threading
    from digitalhouses_stats import release_catalog as catalog

    entered, release, done = threading.Event(), threading.Event(), threading.Event()
    old = {PRODUCT: {"version":"0.1.0","published_at":"2026-11-01T00:00:00+00:00"}}
    for name,value in {"_releases":old, "_checked_at":"2026-11-01T00:00:00+00:00",
                       "_next":0.0, "_status":"fresh", "_refreshing":False}.items():
        monkeypatch.setattr(catalog,name,value)
    calls=[]
    def fetch(req, timeout):
        calls.append(req.full_url)
        entered.set()
        assert release.wait(5)
        return io.BytesIO(json.dumps([{"tag_name":PRODUCT+"-v0.2.0",
                                      "published_at":"2026-11-02T00:00:00Z"}]).encode())
    monkeypatch.setattr(catalog,"urlopen",fetch)
    original=catalog._refresh
    def wrapped(*args):
        try:
            original(*args)
        finally:
            done.set()
    monkeypatch.setattr(catalog,"_refresh",wrapped)
    try:
        rows,meta=catalog.get_releases()
        assert entered.wait(2)
        assert rows==old and meta["status"]=="refreshing"
        for _ in range(4):
            rows,meta=catalog.get_releases()
            assert rows==old and meta["status"]=="refreshing"
        assert len(calls)==1
    finally:
        release.set()
        assert done.wait(5)
    rows,meta=catalog.get_releases()
    assert rows[PRODUCT]["version"]=="0.2.0"
    assert meta["status"]=="fresh"
    assert len(calls)==1


def test_catalog_network_failure_retains_snapshot(monkeypatch):
    from digitalhouses_stats import release_catalog as catalog
    old={PRODUCT: {"version":"0.1.0","published_at":"2026-11-01T00:00:00+00:00"}}
    for name,value in {"_releases":old, "_checked_at":"2026-11-01T00:00:00+00:00",
                       "_next":0.0, "_status":"fresh", "_refreshing":True}.items():
        monkeypatch.setattr(catalog,name,value)
    def fail(*args,**kwargs):
        raise OSError("offline")
    monkeypatch.setattr(catalog,"urlopen",fail)
    catalog._refresh(old.copy(),catalog._checked_at)
    rows,meta=catalog.get_releases()
    assert rows==old and meta["status"]=="cached"
    assert not catalog._refreshing

def test_scoped_upgrades_fixed_cohort_and_baseline(monkeypatch):
    now=datetime(2026,11,30,12,tzinfo=timezone.utc)
    published=now-timedelta(days=3)
    own=uuid.UUID(bytes=uuid.uuid4().bytes[:6]+bytes([0x80,0])+uuid.uuid4().bytes[8:])
    a,b,new=uuid.uuid4(),uuid.uuid4(),uuid.uuid4()
    catalog=({PRODUCT:{"version":"0.2.0","published_at":published.isoformat()}},
             {"status":"fresh","checked_at":now.isoformat()})
    with engine.begin() as c:
        c.execute(text("DELETE FROM heartbeats"))
        c.execute(text("DELETE FROM installations"))
        for key,first in [(a,now-timedelta(days=5)),(b,now-timedelta(days=31)),(new,now-timedelta(days=1)),(own,now-timedelta(days=4))]:
            c.execute(text("INSERT INTO installations(product,installation_id,installation_token_hash,created_at) VALUES (:p,:i,:h,:t)"),{"p":PRODUCT,"i":key,"h":"a"*64,"t":first})
        c.execute(text('INSERT INTO "exclude"(installation_id,comment) VALUES (:i,:c)'),{"i":own,"c":"updates test"})
        for key,days,version,policy in [
            (a,5,"0.1.9",2),(a,4,"0.1.9",3),
            (a,2,"0.2.1",3),(a,1.5,"0.1.9",3),(a,1,"0.2.1",3),
            (a,.8,"0.2.1+build.2",3),
            (b,31,"0.1.9",2),(b,.25,"0.2.0",3),
            (new,1,"0.2.0",3),
            (own,4,"0.1.9",3),(own,.5,"0.1.9",3),
        ]:
            c.execute(text("INSERT INTO heartbeats(product,installation_id,version,country,telemetry_policy_version,received_at) VALUES (:p,:i,:v,'KZ',:policy,:t)"),
                      {"p":PRODUCT,"i":key,"v":version,"policy":policy,"t":now-timedelta(days=days)})
    try:
        with Session(engine) as db:
            all_data=updates(db,scope="all",catalog=catalog,now=now)
            client=updates(db,scope="client",catalog=catalog,now=now)
            ours=updates(db,scope="my",catalog=catalog,now=now)
            full_detail=release_detail(db,product=PRODUCT,scope="all",catalog=catalog,now=now)
            client_detail=release_detail(db,product=PRODUCT,scope="client",catalog=catalog,now=now)
            later_detail=release_detail(db,product=PRODUCT,scope="client",catalog=catalog,now=now+timedelta(days=10))
            own_detail=release_detail(db,product=PRODUCT,scope="my",catalog=catalog,now=now)
            no_release=release_detail(db,product=PRODUCT,scope="all",catalog=({},catalog[1]),now=now)
            no_cohort=release_detail(db,product="digitalhouses_pve_agent",scope="all",catalog=({"digitalhouses_pve_agent":catalog[0][PRODUCT]},catalog[1]),now=now)
        assert (full_detail["eligible"],full_detail["adopted"],full_detail["completed_at"])==(2,1,None)
        assert (client_detail["eligible"],client_detail["adopted"])==(1,1)
        assert client_detail["completed_at"]==(now-timedelta(days=2)).isoformat()
        assert client_detail["points"]==[{"at":client_detail["completed_at"],"updated":1}]
        assert client_detail["published_at"]==published.isoformat()
        assert later_detail["points"]==client_detail["points"]
        assert later_detail["completed_at"]==client_detail["completed_at"]
        assert later_detail["now"]==(now+timedelta(days=10)).isoformat()
        assert (own_detail["adopted"],own_detail["completed_at"],own_detail["points"])==(0,None,[])
        assert no_release["release"] is None and no_release["eligible"] is None
        assert no_cohort["eligible"]==0 and no_cohort["completed_at"] is None

        assert all_data["updates_30d"]==3
        assert all_data["updates_7d"]==3
        assert all_data["updates_24h"]==2
        assert sum(r["updates"] for r in all_data["history"])==3
        r=all_data["products"][0]
        assert (r["eligible"],r["adopted"],r["median_hours"])==(2,1,24.0)
        assert r["curve"][-1]=={"hours":72.0,"percent":50.0}
        assert (all_data["latest_active"],all_data["covered_active"])==(3,4)
        assert (client["products"][0]["eligible"],client["products"][0]["adopted"])==(1,1)
        assert (ours["products"][0]["eligible"],ours["products"][0]["adopted"])==(1,0)
        assert ours["updates_30d"]==0
        assert all(set(e)=={"name","country","from","to","received_at"} for e in all_data["recent"])
        assert all(e["from"]=="0.1.9" for e in all_data["recent"])
        # API contract, no live GitHub requests and no IDs in responses.
        monkeypatch.setattr("digitalhouses_stats.updates.get_releases",lambda:catalog)
        response=TestClient(app).get("/v1/stats/updates?scope=client")
        assert response.status_code==200
        assert "installation_id" not in response.text
        assert TestClient(app).get("/v1/stats/updates?scope=invalid").status_code==422
        detail=TestClient(app).get("/v1/stats/release-detail",params={"product":PRODUCT,"scope":"client"})
        assert detail.status_code==200 and "installation_id" not in detail.text
        assert detail.json()["completed_at"]==client_detail["completed_at"]
        assert TestClient(app).get("/v1/stats/release-detail?product=unknown").status_code==400
        assert TestClient(app).get("/v1/stats/release-detail").status_code==422

        monkeypatch.setattr("digitalhouses_stats.dashboard_api.get_releases",lambda:catalog)
        status_rows=TestClient(app).get("/v1/stats/version-status?scope=client").json()["rows"]
        assert {r["status"]:r["observed_installations"] for r in status_rows}=={"ahead":1,"current":2}
        own_rows=TestClient(app).get("/v1/stats/version-status?scope=my").json()["rows"]
        assert len(own_rows)==1 and own_rows[0]["status"]=="outdated"
        monkeypatch.setattr("digitalhouses_stats.dashboard_api.get_releases",lambda:({},catalog[1]))
        unknown=TestClient(app).get("/v1/stats/version-status?scope=my").json()["rows"]
        assert unknown[0]["status"]=="unknown" and unknown[0]["latest"] is None

    finally:
        with engine.begin() as c:
            c.execute(text('DELETE FROM "exclude" WHERE installation_id=:i'),{"i":own})
            c.execute(text("DELETE FROM heartbeats"))
            c.execute(text("DELETE FROM installations"))

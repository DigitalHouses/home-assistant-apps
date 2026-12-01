"""On-demand historical KPI samples. No telemetry IDs leave the local API."""
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from .products import product_name
from .release_catalog import get_releases
from .stats import _rows, _scoped_query
from .updates import semver, upgrade_events

WINDOWS = {"24h": 1, "7d": 7, "30d": 30}
METRICS = frozenset({
    "total", "reported_total", "products", "reporting_products", "countries",
    "current", "outdated", "current_share", "latest_active_share",
    "heartbeats", "heartbeats_today", "last_heartbeat", "protocol",
    *(prefix+"_"+suffix for prefix in ("new","active","updates") for suffix in WINDOWS),
})
VERSION_METRICS = {"current", "outdated", "current_share", "latest_active_share"}
REG_METRICS = {"total", "products", "new_24h", "new_7d", "new_30d"}


def kpi_history(db, *, metric, days=30, scope="all", product=None, now=None, catalog=None):
    now = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    window = WINDOWS.get(metric.rsplit("_", 1)[-1])
    params = {"scope":scope,"product":product,"now":now,"days":days,"window":window or 1}
    cutoffs = [now-timedelta(days=i) for i in range(days-1,-1,-1)]
    unit, note, recent = "count", "Samples spaced 24 hours apart, ending now; rolling windows.", []
    values = []
    if metric in REG_METRICS:
        expr = ("count(DISTINCT i.product)" if metric=="products" else
                "count(*) FILTER (WHERE i.created_at >= c.at - :window * interval '1 day')" if window else "count(*)")
        rows = _rows(db.execute(_scoped_query(f"""
            WITH cutoffs AS (
                SELECT CAST(:now AS timestamptz)-g.n*interval '1 day' AS at
                FROM generate_series(0,:days-1) g(n)
            )
            SELECT c.at, (SELECT {expr} FROM scoped_installations i
                WHERE i.created_at <= c.at AND (CAST(:product AS text) IS NULL OR i.product=:product)) AS value
            FROM cutoffs c ORDER BY c.at
        """), params))
        values = [int(r["value"]) for r in rows]
        if metric.startswith("new_"):
            rows = _rows(db.execute(_scoped_query("""
                SELECT i.product, i.created_at, h.country, h.version
                FROM scoped_installations i
                LEFT JOIN LATERAL (
                    SELECT country,version FROM heartbeats
                    WHERE product=i.product AND installation_id=i.installation_id
                    ORDER BY received_at,id LIMIT 1
                ) h ON true
                WHERE i.created_at >= CAST(:now AS timestamptz) - :window * interval '1 day' AND i.created_at<=:now
                  AND (CAST(:product AS text) IS NULL OR i.product=:product)
                ORDER BY i.created_at DESC,i.installation_id LIMIT 50
            """),params))
            recent = [{"at":r["created_at"].isoformat(),"product":product_name(r["product"]),
                       "country":r["country"],"version":r["version"]} for r in rows]
            note += " First registrations only; latest 50 in the current window."
        else:
            note += " Retained registrations only."
    elif metric.startswith("updates_"):
        events = upgrade_events(db,scope=scope,since=cutoffs[0]-timedelta(days=window),now=now)
        events = [r for r in events if product is None or r["product"]==product]
        values = [sum(at-timedelta(days=window)<=r["received_at"]<=at for r in events) for at in cutoffs]
        note += " Observed SemVer upgrades; first reports and downgrades excluded."
    elif metric in {"heartbeats","heartbeats_today","last_heartbeat"}:
        if metric=="heartbeats_today":
            # Full previous local days and today's partial count, matching the
            # dashboard's Almaty day boundary. Use existing summary authority.
            day_zone=ZoneInfo("Asia/Almaty")
            today=now.astimezone(day_zone).date()
            starts=[datetime.combine(today-timedelta(days=i),datetime.min.time(),day_zone).astimezone(timezone.utc)
                    for i in range(days-1,-1,-1)]
            cutoffs=[min(now,t+timedelta(days=1)) for t in starts]
            note="Accepted heartbeats per Almaty calendar day; today is partial."
            rows=_rows(db.execute(_scoped_query("""
                WITH local_days AS (
                    SELECT ((CAST(:now AS timestamptz) AT TIME ZONE 'Asia/Almaty')::date-g.n) AS day
                    FROM generate_series(0,:days-1) g(n)
                ), bounds AS (
                    SELECT day::timestamp AT TIME ZONE 'Asia/Almaty' AS start,
                           least(CAST(:now AS timestamptz),(day+1)::timestamp AT TIME ZONE 'Asia/Almaty') AS finish
                    FROM local_days
                )
                SELECT b.start,(SELECT count(*) FROM scoped_heartbeats
                    WHERE received_at>=b.start AND received_at<b.finish
                      AND (CAST(:product AS text) IS NULL OR product=:product)) AS value
                FROM bounds b ORDER BY b.start
            """),params))
            values=[int(r["value"]) for r in rows]
            cutoffs=starts
        else:
            expr="count(*)" if metric=="heartbeats" else "extract(epoch FROM (c.at-max(h.received_at)))"
            rows=_rows(db.execute(_scoped_query(f"""
                WITH cutoffs AS (
                    SELECT CAST(:now AS timestamptz)-g.n*interval '1 day' AS at
                    FROM generate_series(0,:days-1) g(n)
                )
                SELECT c.at,(SELECT {expr} FROM scoped_heartbeats h
                    WHERE h.received_at<=c.at AND (CAST(:product AS text) IS NULL OR h.product=:product)) AS value
                FROM cutoffs c ORDER BY c.at
            """),params))
            values=[None if r["value"] is None else int(r["value"]) for r in rows]
            if metric=="last_heartbeat":
                unit="seconds";note="Seconds since the last accepted heartbeat at each daily sample; not a continuous outage history."
    else:
        # One latest report per retained registration and cutoff. Indexed
        # lateral lookup avoids scanning every historical heartbeat per sample.
        rows=_rows(db.execute(_scoped_query("""
            WITH cutoffs AS (
                SELECT CAST(:now AS timestamptz)-g.n*interval '1 day' AS at
                FROM generate_series(0,:days-1) g(n)
            )
            SELECT c.at,i.product,h.version,h.country,h.telemetry_policy_version,h.received_at
            FROM cutoffs c JOIN scoped_installations i ON i.created_at<=c.at
            JOIN LATERAL (
                SELECT version,country,telemetry_policy_version,received_at FROM heartbeats
                WHERE product=i.product AND installation_id=i.installation_id AND received_at<=c.at
                ORDER BY received_at DESC,id DESC LIMIT 1
            ) h ON true
            WHERE CAST(:product AS text) IS NULL OR i.product=:product
            ORDER BY c.at
        """),params))
        by_at={}
        for r in rows:
            by_at.setdefault(r["at"],[]).append(r)
        targets={}
        if metric in VERSION_METRICS:
            releases,_ = catalog if catalog is not None else get_releases()
            targets={p:semver(r["version"]) for p,r in releases.items()}
            note="Historical reported versions compared with today's verified stable catalog (fixed reference, not the historical release catalog)."
        denominators={}
        if metric=="current_share" and product:
            denominators={r["at"]:int(r["value"]) for r in _rows(db.execute(_scoped_query("""
                WITH cutoffs AS (
                    SELECT CAST(:now AS timestamptz)-g.n*interval '1 day' AS at
                    FROM generate_series(0,:days-1) g(n)
                )
                SELECT c.at,(SELECT count(*) FROM scoped_installations WHERE product=:product AND created_at<=c.at) AS value
                FROM cutoffs c
            """),params))}
        for at in cutoffs:
            reports=by_at.get(at,[])
            if metric=="reported_total":value=len(reports)
            elif metric=="reporting_products":value=len({r["product"] for r in reports})
            elif metric=="countries":value=len({r["country"] for r in reports if r["country"] not in (None,"XX","ZZ")})
            elif metric.startswith("active_"):value=sum(r["received_at"]>=at-timedelta(days=window) for r in reports)
            elif metric=="protocol":
                unit="percent";value=round(100*sum(r["telemetry_policy_version"]==3 for r in reports)/len(reports),1) if reports else None
                note="Share using Telemetry Protocol v2 (policy 3); v1 is the remainder."
            elif metric in VERSION_METRICS:
                if metric=="latest_active_share":
                    reports=[r for r in reports if r["received_at"]>=at-timedelta(days=7) and r["product"] in targets]
                matching=[r for r in reports if r["product"] in targets and
                          (semver(r["version"]) >= targets[r["product"]] if metric=="latest_active_share" else
                           semver(r["version"]) < targets[r["product"]] if metric=="outdated" else
                           semver(r["version"]) == targets[r["product"]])]
                if metric.endswith("_share"):
                    unit="percent"
                    denominator=denominators.get(at,0) if metric=="current_share" and product else len(reports)
                    value=round(100*len(matching)/denominator,1) if denominator and (metric!="current_share" or product in targets) else None
                else:value=len(matching) if targets else None
            else:raise ValueError("unsupported metric")
            values.append(value)
    return {"metric":metric,"scope":scope,"product":product,"name":product_name(product) if product else None,
            "unit":unit,"note":note,"value":values[-1] if values else None,
            "points":[{"at":at.isoformat(),"value":value} for at,value in zip(cutoffs,values)],
            "recent":recent}

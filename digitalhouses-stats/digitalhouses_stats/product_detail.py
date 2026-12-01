"""Product-scoped geography and retained registration history."""
from collections import Counter
from datetime import datetime, timedelta, timezone

from .products import product_name
from .release_catalog import get_releases
from .stats import _rows, _scoped_query
from .updates import semver


def product_detail(db, *, product, scope="all", catalog=None, now=None):
    now = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    releases, metadata = catalog if catalog is not None else get_releases()
    latest = releases.get(product)
    target = semver(latest["version"]) if latest else None
    # Read each retained registration once, using the existing product/ID/time
    # index for its first and latest reports. No identities leave the API.
    rows = _rows(db.execute(_scoped_query("""
        SELECT i.created_at, f.country AS first_country, f.version AS first_version,
               l.country, l.version, l.received_at
        FROM scoped_installations i
        LEFT JOIN LATERAL (
            SELECT country, version FROM heartbeats
            WHERE product=i.product AND installation_id=i.installation_id
              AND received_at<=:now
            ORDER BY received_at, id LIMIT 1
        ) f ON true
        LEFT JOIN LATERAL (
            SELECT country, version, received_at FROM heartbeats
            WHERE product=i.product AND installation_id=i.installation_id
              AND received_at<=:now
            ORDER BY received_at DESC, id DESC LIMIT 1
        ) l ON true
        WHERE i.product=:product AND i.created_at<=:now
        ORDER BY i.created_at DESC, i.installation_id
    """), {"product":product, "scope":scope, "now":now}))
    countries, daily, recent = {}, Counter(), []
    counters = {"active_24h":0,"active_7d":0,"active_30d":0,"new_24h":0,"new_7d":0,"new_30d":0}
    current = 0
    for r in rows:
        country = r["country"] or "XX"
        if country in ("XX", "ZZ"):
            country = "XX"
        group = countries.setdefault(country, {"country":country, "observed_installations":0,
                                               **dict.fromkeys(counters,0), "versions":{}})
        version = r["version"]
        status = "unknown"
        if version and target is not None:
            observed = semver(version)
            status = "current" if observed == target else "outdated" if observed < target else "ahead"
        v = group["versions"].setdefault(version, {"version":version, "status":status,
                                                  "observed_installations":0,**dict.fromkeys(counters,0)})
        created = r["created_at"].astimezone(timezone.utc)
        for item in (group, v):
            item["observed_installations"] += 1
        for suffix, days in (("24h",1),("7d",7),("30d",30)):
            for key, timestamp in (("active_"+suffix,r["received_at"]),("new_"+suffix,created)):
                increment = int(timestamp is not None and timestamp >= now-timedelta(days=days))
                for item in (counters, group, v):
                    item[key] += increment
        current += status == "current"
        daily[created.date()] += 1
        if len(recent)<50:
            recent.append({"registered_at":created.isoformat(),
                           "country":r["first_country"] or "XX","version":r["first_version"]})
    groups = sorted(countries.values(), key=lambda g:(-g["observed_installations"],g["country"]))
    for g in groups:
        g["versions"] = sorted(g["versions"].values(),
                              key=lambda v:(v["version"] is not None,
                                            semver(v["version"]) if v["version"] else ()),
                              reverse=True)
    start = now.date()-timedelta(days=29)
    total = sum(count for day,count in daily.items() if day<start)
    history = []
    for offset in range(30):
        day = start+timedelta(days=offset)
        total += daily[day]
        history.append({"day":day.isoformat(),"total_installations":total,
                        "new_installations":daily[day]})
    return {"product":product,"name":product_name(product),"scope":scope,
            "observed_installations":len(rows),**counters,
            "country_count":sum(g["country"]!="XX" for g in groups),
            "current":current if target is not None else None,
            "latest":latest["version"] if latest else None,"catalog":metadata,
            "countries":groups,"history":history,"recent":recent}

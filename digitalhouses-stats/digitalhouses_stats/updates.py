"""Aggregate observed version upgrades without exposing installation identifiers."""
from __future__ import annotations

from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from statistics import median
from sqlalchemy.orm import Session

from .stats import _rows, _scoped_query
from .products import product_name
from .release_catalog import get_releases


def semver(value: str):
    # SemVer precedence: build metadata does not affect ordering.
    main, _, prerelease = value.split("+", 1)[0].partition("-")
    return (*map(int, main.split(".")), not prerelease, tuple(
        (0, int(x)) if x.isdigit() else (1, x) for x in prerelease.split(".")
    ) if prerelease else ())


def release_cohort(db: Session, *, scope: str, product: str, published: datetime, target, now: datetime):
    """Shared fixed cohort and first qualifying heartbeat, used by both views."""
    params = {"scope": scope, "product": product, "published": published, "now": now}
    # Cohort: previously active installations below the target at publication.
    candidates = _rows(db.execute(_scoped_query("""
        SELECT DISTINCT ON (installation_id) installation_id, version
        FROM scoped_heartbeats WHERE product=:product
          AND received_at >= :published - interval '7 days' AND received_at < :published
        ORDER BY installation_id, received_at DESC, id DESC
    """), params))
    eligible = {r["installation_id"] for r in candidates if semver(r["version"]) < target}
    first = {}
    if eligible:
        seen = _rows(db.execute(_scoped_query("""
            SELECT installation_id, version, min(received_at) AS first_seen
            FROM scoped_heartbeats WHERE product=:product
              AND received_at >= :published AND received_at <= :now
            GROUP BY installation_id, version
        """), params))
        for r in seen:
            key = r["installation_id"]
            if key in eligible and semver(r["version"]) >= target:
                first[key] = min(first.get(key,r["first_seen"]),r["first_seen"])
    return len(eligible), sorted(first.values())


def release_detail(db: Session, *, product: str, scope: str = "all", catalog=None, now=None):
    now = now or datetime.now(timezone.utc)
    releases, metadata = catalog if catalog is not None else get_releases()
    release = releases.get(product)
    result = {"product": product, "name": product_name(product), "scope": scope,
              "release": None, "published_at": None, "now": now.isoformat(),
              "eligible": None, "adopted": None, "completed_at": None,
              "points": [], "catalog": metadata}
    if not release:
        return result
    published = datetime.fromisoformat(release["published_at"].replace("Z", "+00:00"))
    if published > now:
        return result
    eligible, first = release_cohort(db, scope=scope, product=product,
                                     published=published, target=semver(release["version"]), now=now)
    result.update(release=release["version"], published_at=published.isoformat(),
                  eligible=eligible, adopted=len(first))
    if not eligible:
        return result
    # Aggregate simultaneous observations; never expose installation IDs.
    count = 0
    for timestamp, increment in sorted(Counter(first).items()):
        count += increment
        result["points"].append({"at": timestamp.isoformat(), "updated": count})
    if len(first) == eligible:
        result["completed_at"] = first[-1].isoformat()
    return result


def upgrade_events(db, *, scope, since, now):
    params = {"scope": scope, "since": since, "now": now}
    changes = _rows(db.execute(_scoped_query("""
        WITH recent AS (
            SELECT product, installation_id, version, country, received_at, id
            FROM scoped_heartbeats WHERE received_at >= :since AND received_at <= :now
        ), identities AS (
            SELECT DISTINCT product, installation_id FROM recent
        ), baseline AS (
            SELECT p.product, p.installation_id, p.version, p.country, p.received_at, p.id
            FROM identities i CROSS JOIN LATERAL (
                SELECT h.product, h.installation_id, h.version, h.country, h.received_at, h.id
                FROM scoped_heartbeats h
                WHERE h.product=i.product AND h.installation_id=i.installation_id AND h.received_at < :since
                ORDER BY h.received_at DESC,h.id DESC LIMIT 1
            ) p
        ), sequence AS (
            SELECT * FROM baseline UNION ALL SELECT * FROM recent
        ), transitions AS (
            SELECT *, lag(version) OVER (PARTITION BY product,installation_id ORDER BY received_at,id) AS previous
            FROM sequence
        )
        SELECT product, version, country, received_at, previous
        FROM transitions WHERE received_at >= :since AND previous IS NOT NULL AND previous <> version
        ORDER BY received_at DESC,id DESC
    """), params))
    return [r for r in changes if semver(r["version"]) > semver(r["previous"])]


def updates(db: Session, *, scope: str = "all", catalog=None, now=None):
    now = now or datetime.now(timezone.utc)
    since = now - timedelta(days=30)
    releases, metadata = catalog if catalog is not None else get_releases()
    params = {"scope": scope, "since": since, "now": now}
    events = upgrade_events(db, scope=scope, since=since, now=now)
    days = [(now.date()-timedelta(days=i)).isoformat() for i in range(29,-1,-1)]
    daily = Counter(r["received_at"].astimezone(timezone.utc).date().isoformat() for r in events)
    per_product = Counter(r["product"] for r in events if r["received_at"] >= now-timedelta(days=7))
    current = _rows(db.execute(_scoped_query("""
        WITH latest AS (
            SELECT DISTINCT ON (product, installation_id) product, version, received_at
            FROM scoped_heartbeats WHERE received_at <= :now
            ORDER BY product, installation_id, received_at DESC, id DESC
        )
        SELECT product, version, count(*) AS known, count(*) FILTER (WHERE received_at >= :now - interval '7 days') AS active
        FROM latest GROUP BY product, version
    """), params))
    grouped = defaultdict(list)
    for r in current:
        grouped[r["product"]].append(r)
    rows = []
    covered_active = latest_active = 0
    for product, versions in grouped.items():
        row = {"product": product, "name": product_name(product),
               "updates_7d": per_product[product], "release": None,
               "published_at": None, "eligible": None, "adopted": None,
               "median_hours": None, "curve": [],
               "active_7d": sum(v["active"] for v in versions), "latest_active": None}
        release = releases.get(product)
        if release:
            published = datetime.fromisoformat(release["published_at"].replace("Z","+00:00"))
            if published <= now:
                target = semver(release["version"])
                row.update(release=release["version"], published_at=published.isoformat())
                row["latest_active"] = sum(v["active"] for v in versions if semver(v["version"]) >= target)
                covered_active += row["active_7d"]
                latest_active += row["latest_active"]
                eligible, first = release_cohort(db, scope=scope, product=product,
                                                  published=published, target=target, now=now)
                delays = [(t-published).total_seconds()/3600 for t in first]
                row.update(eligible=eligible, adopted=len(first),
                           median_hours=round(median(delays),1) if delays else None)
                if eligible:
                    age = min(168, (now-published).total_seconds()/3600)
                    checkpoints = sorted(set([0, *range(24,int(age)+1,24), age]))
                    row["curve"] = [{"hours":round(h,4),"percent":round(100*sum(d<=h for d in delays)/eligible,1)}
                                    for h in checkpoints]
        rows.append(row)
    rows.sort(key=lambda r:(-r["updates_7d"],-r["active_7d"],r["name"]))
    return {"updates_24h":sum(r["received_at"]>=now-timedelta(hours=24) for r in events),
            "updates_7d":sum(r["received_at"]>=now-timedelta(days=7) for r in events),
            "updates_30d":len(events),"latest_active":latest_active,"covered_active":covered_active,
            "active_7d":sum(r["active_7d"] for r in rows), "catalog":metadata,
            "products":rows,"history":[{"day":day,"updates":daily[day]} for day in days],
            "recent":[{"name":product_name(r["product"]),"country":r["country"],
                       "from":r["previous"],"to":r["version"],"received_at":r["received_at"].isoformat()}
                      for r in events[:30]]}

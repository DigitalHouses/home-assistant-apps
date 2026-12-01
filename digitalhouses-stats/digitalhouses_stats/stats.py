from __future__ import annotations

from sqlalchemy import text
from sqlalchemy.orm import Session

from .products import PRODUCTS, product_name


def _rows(result) -> list[dict[str, object]]:
    return [dict(row) for row in result.mappings().all()]


def _scoped_query(sql: str):
    """Filter both source relations before aggregation, including historical data."""
    scope = """
        WITH scoped_installations AS (
            SELECT i.* FROM installations i
            WHERE :scope = 'all' OR (
                (:scope = 'my') = EXISTS (
                    SELECT 1 FROM "exclude" e WHERE e.installation_id = i.installation_id
                )
            )
        ), scoped_heartbeats AS (
            SELECT h.* FROM heartbeats h
            WHERE :scope = 'all' OR (
                (:scope = 'my') = EXISTS (
                    SELECT 1 FROM "exclude" e WHERE e.installation_id = h.installation_id
                )
            )
        )
    """
    sql = sql.lstrip()
    if sql.startswith("WITH "):
        return text(scope + ", " + sql[5:])
    return text(scope + sql)


def summary(db: Session, *, scope: str = "all") -> dict[str, object]:
    row = db.execute(
        _scoped_query(
            """
            WITH latest_protocol AS (
                SELECT DISTINCT ON (product, installation_id)
                    telemetry_policy_version
                FROM scoped_heartbeats
                ORDER BY product, installation_id, received_at DESC, id DESC
            )
            SELECT
                (SELECT count(*) FROM scoped_installations) AS observed_installations,
                (SELECT count(*) FROM scoped_installations WHERE created_at >= now() - interval '24 hours') AS new_24h,
                (SELECT count(*) FROM scoped_installations WHERE created_at >= now() - interval '7 days') AS new_7d,
                (SELECT count(*) FROM scoped_installations WHERE created_at >= now() - interval '30 days') AS new_30d,
                (SELECT count(*) FROM latest_protocol
                    WHERE telemetry_policy_version IN (1, 2)) AS protocol_v1,
                (SELECT count(*) FROM latest_protocol
                    WHERE telemetry_policy_version = 3) AS protocol_v2,
                (
                    SELECT count(DISTINCT (product, installation_id))
                    FROM scoped_heartbeats
                    WHERE received_at >= now() - interval '24 hours'
                ) AS active_24h,
                (
                    SELECT count(DISTINCT (product, installation_id))
                    FROM scoped_heartbeats
                    WHERE received_at >= now() - interval '7 days'
                ) AS active_7d,
                (
                    SELECT count(DISTINCT (product, installation_id))
                    FROM scoped_heartbeats
                    WHERE received_at >= now() - interval '30 days'
                ) AS active_30d,
                (SELECT count(*) FROM scoped_heartbeats) AS heartbeats,
                (
                    SELECT count(*) FROM scoped_heartbeats
                    WHERE received_at >= (
                        date_trunc('day', now() AT TIME ZONE 'Asia/Almaty')
                        AT TIME ZONE 'Asia/Almaty'
                    ) AND received_at <= now()
                ) AS heartbeats_today,
                (SELECT max(received_at) FROM scoped_heartbeats) AS last_heartbeat
            """
        ),
        {"scope": scope},
    ).mappings().one()

    last_heartbeat = row["last_heartbeat"]
    return {
        "observed_installations": int(row["observed_installations"]),
        **{key: int(row[key]) for key in ("new_24h", "new_7d", "new_30d")},
        "protocol_v1": int(row["protocol_v1"]),
        "protocol_v2": int(row["protocol_v2"]),
        "active_24h": int(row["active_24h"]),
        "active_7d": int(row["active_7d"]),
        "active_30d": int(row["active_30d"]),
        "heartbeats": int(row["heartbeats"]),
        "heartbeats_today": int(row["heartbeats_today"]),
        "last_heartbeat": (
            last_heartbeat.isoformat() if last_heartbeat is not None else None
        ),
    }


def products(db: Session, *, scope: str = "all") -> list[dict[str, object]]:
    result = db.execute(
        _scoped_query(
            """
            WITH last_seen AS (
                SELECT
                    product,
                    installation_id,
                    max(received_at) AS last_seen
                FROM scoped_heartbeats
                GROUP BY product, installation_id
            )
            SELECT
                i.product,
                count(*) AS observed_installations,
                count(*) FILTER (WHERE i.created_at >= now() - interval '24 hours') AS new_24h,
                count(*) FILTER (WHERE i.created_at >= now() - interval '7 days') AS new_7d,
                count(*) FILTER (WHERE i.created_at >= now() - interval '30 days') AS new_30d,
                count(*) FILTER (
                    WHERE l.last_seen >= now() - interval '24 hours'
                ) AS active_24h,
                count(*) FILTER (
                    WHERE l.last_seen >= now() - interval '7 days'
                ) AS active_7d,
                count(*) FILTER (
                    WHERE l.last_seen >= now() - interval '30 days'
                ) AS active_30d
            FROM scoped_installations AS i
            LEFT JOIN last_seen AS l
              ON l.product = i.product
             AND l.installation_id = i.installation_id
            GROUP BY i.product
            """
        ),
        {"scope": scope},
    )
    observed = {row["product"]: row for row in _rows(result)}

    rows: list[dict[str, object]] = []
    for product in PRODUCTS:
        row = observed.get(product.identifier)
        rows.append(
            {
                "product": product.identifier,
                "name": product.display_name,
                "observed_installations": (
                    int(row["observed_installations"]) if row is not None else 0
                ),
                **{key: int(row[key]) if row is not None else 0 for key in ("new_24h","new_7d","new_30d")},
                "active_24h": int(row["active_24h"]) if row is not None else 0,
                "active_7d": int(row["active_7d"]) if row is not None else 0,
                "active_30d": int(row["active_30d"]) if row is not None else 0,
            }
        )
    return rows


def versions(
    db: Session,
    *,
    product: str | None = None,
    scope: str = "all",
) -> list[dict[str, object]]:
    result = db.execute(
        _scoped_query(
            """
            WITH latest AS (
                SELECT DISTINCT ON (product, installation_id)
                    product,
                    installation_id,
                    version,
                    received_at
                FROM scoped_heartbeats
                WHERE (CAST(:product AS text) IS NULL OR product = CAST(:product AS text))
                ORDER BY
                    product,
                    installation_id,
                    received_at DESC,
                    id DESC
            )
            SELECT
                product,
                version,
                count(*) AS observed_installations,
                count(*) FILTER (
                    WHERE received_at >= now() - interval '7 days'
                ) AS active_7d,
                count(*) FILTER (
                    WHERE received_at >= now() - interval '30 days'
                ) AS active_30d
            FROM latest
            GROUP BY product, version
            ORDER BY product, observed_installations DESC, version
            """
        ),
        {"product": product, "scope": scope},
    )
    rows = _rows(result)
    for row in rows:
        row["name"] = product_name(str(row["product"]))
        for key in ("observed_installations", "active_7d", "active_30d"):
            row[key] = int(row[key])
    return rows


def countries(
    db: Session,
    *,
    product: str | None = None,
    scope: str = "all",
) -> list[dict[str, object]]:
    # Group the latest report from each installation by both country and
    # product, so totals and the per-product breakdown share identical rules.
    result = db.execute(
        _scoped_query(
            """
            WITH latest AS (
                SELECT DISTINCT ON (product, installation_id)
                    product,
                    installation_id,
                    country,
                    received_at
                FROM scoped_heartbeats
                WHERE (CAST(:product AS text) IS NULL OR product = CAST(:product AS text))
                ORDER BY
                    product,
                    installation_id,
                    received_at DESC,
                    id DESC
            ),
            first_seen AS (
                SELECT country, min(received_at) AS first_seen
                FROM scoped_heartbeats
                GROUP BY country
            )
            SELECT
                l.country,
                l.product,
                f.first_seen,
                count(*) AS observed_installations,
                count(*) FILTER (WHERE i.created_at >= now() - interval '24 hours') AS new_24h,
                count(*) FILTER (WHERE i.created_at >= now() - interval '7 days') AS new_7d,
                count(*) FILTER (WHERE i.created_at >= now() - interval '30 days') AS new_30d,
                count(*) FILTER (WHERE l.received_at >= now() - interval '24 hours') AS active_24h,
                count(*) FILTER (
                    WHERE l.received_at >= now() - interval '7 days'
                ) AS active_7d,
                count(*) FILTER (
                    WHERE l.received_at >= now() - interval '30 days'
                ) AS active_30d
            FROM latest AS l
            JOIN first_seen AS f ON f.country = l.country
            JOIN scoped_installations i ON i.product = l.product AND i.installation_id = l.installation_id
            GROUP BY l.country, l.product, f.first_seen
            ORDER BY l.country, observed_installations DESC, l.product
            """
        ),
        {"product": product, "scope": scope},
    )
    by_country: dict[str, dict[str, object]] = {}
    counters = ("observed_installations", "active_24h", "active_7d", "active_30d", "new_24h", "new_7d", "new_30d")
    for row in _rows(result):
        country = str(row["country"])
        group = by_country.setdefault(
            country,
            {
                "country": country,
                "first_seen": row["first_seen"].isoformat(),
                "observed_installations": 0,
                **{key: 0 for key in counters},
                "products": [],
            },
        )
        entry: dict[str, object] = {
            "product": str(row["product"]),
            "name": product_name(str(row["product"])),
        }
        for counter in counters:
            count = int(row[counter])
            entry[counter] = count
            group[counter] += count
        group["products"].append(entry)

    return sorted(
        by_country.values(),
        key=lambda row: (-int(row["observed_installations"]), str(row["country"])),
    )


def history(
    db: Session,
    *,
    days: int,
    product: str | None = None,
    scope: str = "all",
) -> list[dict[str, object]]:
    result = db.execute(
        _scoped_query(
            """
            WITH series AS (
                SELECT generate_series(
                    (now() AT TIME ZONE 'UTC')::date - (:days - 1),
                    (now() AT TIME ZONE 'UTC')::date,
                    interval '1 day'
                )::date AS day
            ),
            daily AS (
                SELECT
                    (received_at AT TIME ZONE 'UTC')::date AS day,
                    count(DISTINCT (product, installation_id))
                        AS active_installations,
                    count(*) AS heartbeats
                FROM scoped_heartbeats
                WHERE received_at >= (
                    (now() AT TIME ZONE 'UTC')::date - (:days - 1)
                )::timestamp AT TIME ZONE 'UTC'
                  AND received_at < (
                    (now() AT TIME ZONE 'UTC')::date + 1
                )::timestamp AT TIME ZONE 'UTC'
                  AND (CAST(:product AS text) IS NULL OR product = CAST(:product AS text))
                GROUP BY (received_at AT TIME ZONE 'UTC')::date
            )
            SELECT
                s.day,
                coalesce(d.active_installations, 0) AS active_installations,
                coalesce(d.heartbeats, 0) AS heartbeats
            FROM series AS s
            LEFT JOIN daily AS d USING (day)
            ORDER BY s.day
            """
        ),
        {"days": days, "product": product, "scope": scope},
    )
    rows = _rows(result)
    for row in rows:
        row["day"] = row["day"].isoformat()
        row["active_installations"] = int(row["active_installations"])
        row["heartbeats"] = int(row["heartbeats"])
    return rows


def installation_history(db: Session, *, days: int = 7, scope: str = "all") -> list[dict[str, object]]:
    """Total registered vs. active in the preceding 7 days, as of each UTC day.

    A row represents the end of a UTC day. Today ends at the current instant,
    not an assumed future midnight. Only currently retained registrations can
    be reconstructed: explicitly deleted installations have been removed.
    """
    result = db.execute(
        _scoped_query(
            """
            WITH days AS (
                SELECT generate_series(
                    (now() AT TIME ZONE 'UTC')::date - (:days - 1),
                    (now() AT TIME ZONE 'UTC')::date,
                    interval '1 day'
                )::date AS day
            ),
            cutoffs AS (
                SELECT
                    day,
                    least(
                        (day + interval '1 day') AT TIME ZONE 'UTC',
                        now()
                    ) AS cutoff
                FROM days
            )
            SELECT
                c.day,
                (
                    SELECT count(*)
                    FROM scoped_installations i
                    WHERE i.created_at < c.cutoff
                ) AS total_installations,
                (
                    SELECT count(DISTINCT (h.product, h.installation_id))
                    FROM scoped_heartbeats h
                    WHERE h.received_at >= c.cutoff - interval '7 days'
                      AND h.received_at < c.cutoff
                ) AS active_installations
            FROM cutoffs c
            ORDER BY c.day
            """
        ),
        {"days": days, "scope": scope},
    )
    return [
        {
            "day": row["day"].isoformat(),
            "total_installations": int(row["total_installations"]),
            "active_installations": int(row["active_installations"]),
        }
        for row in _rows(result)
    ]

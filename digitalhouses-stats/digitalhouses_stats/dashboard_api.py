from __future__ import annotations

import logging
from typing import Literal

from fastapi import Depends, FastAPI, HTTPException, Query, Request, status
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from .config import get_settings
from .local_timezone import zone_metadata
from .db import get_db
from .protocol import ALLOWED_PRODUCTS
from .journal import APP_VERSION, dashboard_proxy, require_confirmation
from .updates import updates, semver, release_detail
from .release_catalog import get_releases
from .product_detail import product_detail
from .kpi_history import METRICS, kpi_history
from .stats import countries, history, installation_history, products, summary, versions


settings = get_settings()
logging.basicConfig(level=settings.log_level.upper())

app = FastAPI(
    title="DigitalHouses Stats Local API",
    version=APP_VERSION,
    docs_url=None,
    redoc_url=None,
)


def _validate_product(product: str | None) -> str | None:
    if product is not None and product not in ALLOWED_PRODUCTS:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="unsupported product",
        )
    return product


@app.get("/healthz")
def healthz() -> dict[str, str]:
    return {"status": "ok"}


def _stats_scope(
    scope: Literal["all", "client", "my"] | None = Query(default=None),
    include_excluded: bool = Query(default=True),
) -> str:
    # Explicit scope wins; older callers retain their existing boolean contract.
    return scope if scope is not None else ("all" if include_excluded else "client")


@app.get("/v1/stats/summary")
def stats_summary(scope: str = Depends(_stats_scope), db: Session = Depends(get_db)) -> dict[str, object]:
    return {**summary(db, scope=scope), **zone_metadata()}


@app.get("/v1/stats/products")
def stats_products(scope: str = Depends(_stats_scope), db: Session = Depends(get_db)) -> list[dict[str, object]]:
    return products(db, scope=scope)


@app.get("/v1/stats/kpi-history")
def stats_kpi_history(metric: str = Query(...), days: int = Query(default=30, ge=7, le=30),
                      product: str | None = Query(default=None), scope: str = Depends(_stats_scope),
                      db: Session = Depends(get_db)) -> dict[str, object]:
    if days not in (7,14,30):
        raise HTTPException(status_code=400, detail="unsupported history period")
    if metric not in METRICS:
        raise HTTPException(status_code=400, detail="unsupported KPI")
    return kpi_history(db, metric=metric, days=days, scope=scope, product=_validate_product(product))


@app.get("/v1/stats/product-detail")
def stats_product_detail(product: str = Query(...), scope: str = Depends(_stats_scope),
                         db: Session = Depends(get_db)) -> dict[str, object]:
    _validate_product(product)
    return product_detail(db, product=product, scope=scope)


@app.get("/v1/stats/versions")
def stats_versions(
    product: str | None = Query(default=None),
    scope: str = Depends(_stats_scope),
    db: Session = Depends(get_db),
) -> list[dict[str, object]]:
    return versions(db, product=_validate_product(product), scope=scope)


@app.get("/v1/stats/version-status")
def stats_version_status(scope: str = Depends(_stats_scope), db: Session = Depends(get_db)) -> dict[str, object]:
    releases, metadata = get_releases()
    rows = versions(db, scope=scope)
    for row in rows:
        release = releases.get(row["product"])
        row["latest"] = release["version"] if release else None
        row["published_at"] = release["published_at"] if release else None
        if not release:
            row["status"] = "unknown"
        else:
            observed, latest = semver(row["version"]), semver(release["version"])
            row["status"] = "current" if observed == latest else "outdated" if observed < latest else "ahead"
    rows.sort(key=lambda row: (row["product"], semver(row["version"])), reverse=True)
    return {"rows": rows, "catalog": metadata}


@app.get("/v1/stats/countries")
def stats_countries(
    product: str | None = Query(default=None),
    scope: str = Depends(_stats_scope),
    db: Session = Depends(get_db),
) -> list[dict[str, object]]:
    return countries(db, product=_validate_product(product), scope=scope)


@app.get("/v1/stats/history")
def stats_history(
    days: int = Query(default=30, ge=1, le=3650),
    product: str | None = Query(default=None),
    scope: str = Depends(_stats_scope),
    db: Session = Depends(get_db),
) -> list[dict[str, object]]:
    return history(db, days=days, product=_validate_product(product), scope=scope)


@app.get("/v1/stats/installation-history")
def stats_installation_history(
    days: int = Query(default=7, ge=1, le=365),
    scope: str = Depends(_stats_scope),
    db: Session = Depends(get_db),
) -> list[dict[str, object]]:
    return installation_history(db, days=days, scope=scope)


@app.get("/v1/stats/updates")
def stats_updates(scope: str = Depends(_stats_scope), db: Session = Depends(get_db)) -> dict[str, object]:
    return updates(db, scope=scope)


@app.get("/v1/stats/release-detail")
def stats_release_detail(product: str = Query(...), scope: str = Depends(_stats_scope),
                         db: Session = Depends(get_db)) -> dict[str, object]:
    _validate_product(product)
    return release_detail(db, product=product, scope=scope)


@app.get("/v1/stats/log")
def stats_log(request: Request):
    return dashboard_proxy(settings, "/log", request.url.query)


@app.get("/v1/stats/log/toasts")
def stats_toasts(request: Request):
    return dashboard_proxy(settings, "/log/toasts", request.url.query)


@app.get("/v1/stats/log/export")
def stats_log_export(request: Request):
    return dashboard_proxy(settings, "/log/export", request.url.query)


@app.post("/v1/stats/log/clear")
async def stats_log_clear(request: Request):
    await require_confirmation(request)
    return await run_in_threadpool(dashboard_proxy, settings, "/log/clear", clear=True)

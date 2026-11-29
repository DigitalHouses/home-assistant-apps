"""Compact admin Ingress, using only cached registry and completed sync report."""
from datetime import datetime
from html import escape
from zoneinfo import ZoneInfo
import re

STYLE = """
*{box-sizing:border-box}body{margin:0;background:var(--dh-lib-ui-bg);color:var(--dh-lib-ui-text)}
h2{font-size:1rem;margin:0 0 10px}.muted,small{color:var(--dh-lib-ui-muted)}.ok{color:var(--dh-lib-ui-success)}.warn{color:var(--dh-lib-ui-warning)}.error{color:var(--dh-lib-ui-error)}
.sync-toolbar{display:flex;align-items:center;justify-content:space-between;gap:12px;flex-wrap:wrap;margin-bottom:12px}
.metrics{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:8px;margin:12px 0}.metric{background:var(--dh-lib-ui-surface);border:1px solid var(--dh-lib-ui-border);border-radius:8px;padding:10px 12px;min-width:0}.metric strong{display:block;font-size:1.4rem}
.changed-count,#tree .dh-lib-ui-tree-row:has(>.dh-lib-ui-tree-status[data-tone=success])>.dh-lib-ui-tree-value{color:var(--dh-lib-ui-primary);font-weight:600}
#tree .dh-lib-ui-tree-status[data-tone=success]{background:var(--dh-lib-ui-primary)}
#tree .dh-lib-ui-tree-row:has(>.dh-lib-ui-tree-status[data-tone=warning])>.dh-lib-ui-tree-value{color:var(--dh-lib-ui-warning);font-weight:600}
#tree .dh-lib-ui-tree-row:has(>.dh-lib-ui-tree-status[data-tone=error])>.dh-lib-ui-tree-value{color:var(--dh-lib-ui-error);font-weight:600}
.restart-warning{padding:12px;border:1px solid var(--dh-lib-ui-warning);border-radius:8px;color:var(--dh-lib-ui-warning);margin:12px 0}.restart-warning ul{margin:6px 0 0;padding-left:22px}
#status,#request_error{padding:5px 0;overflow-wrap:anywhere}.sync-explorer{display:flex;align-items:stretch;gap:12px;margin-top:12px;min-height:360px}
.sync-tree{flex:0 0 auto;width:36%;min-width:240px;max-width:60%;resize:horizontal;overflow:auto;max-height:72dvh}.sync-detail{flex:1;min-width:0;overflow:auto;max-height:72dvh}
.sync-detail dl{margin:0}.sync-detail dt{font-size:.82rem;color:var(--dh-lib-ui-muted);margin-top:12px}.sync-detail dd{margin:2px 0;white-space:pre-wrap;overflow-wrap:anywhere}.sync-detail pre{white-space:pre-wrap;overflow-wrap:anywhere}.sync-detail section{margin-top:16px}.sync-detail button#back{display:none}
@media(max-width:680px){.metrics{grid-template-columns:repeat(2,minmax(0,1fr))}.sync-explorer{display:block}.sync-tree,.sync-detail{width:100%;max-width:none;min-width:0;resize:none;max-height:none}.sync-detail{display:none}.sync-explorer.show-detail .sync-tree{display:none}.sync-explorer.show-detail .sync-detail{display:block}.sync-detail button#back{display:inline-block;margin-bottom:12px}}
"""

def h(value):
    return escape(str(value), quote=True)


def name(value):
    value = str(value)
    return value.removeprefix("digitalhouses_").removesuffix("_app").removesuffix("_agent").replace("_", " ").title()


def time_text(value, zone="UTC"):
    if not value:
        return "Ожидание первой проверки"
    try:
        return datetime.fromisoformat(value).astimezone(ZoneInfo(zone)).strftime("%d.%m.%Y %H:%M:%S")
    except (ValueError, TypeError, KeyError):
        return "—"


LABELS = {"Updated": "Обновлено", "Current": "Актуально", "Removed": "Удалено",
          "Error": "Ошибка", "No active views": "Нет активных Views", "Partial": "С ошибками"}


def result_text(value):
    if str(value).startswith("Skipped:"):
        return "Пропущено: " + str(value)[8:].strip()
    return LABELS.get(value, value)


def css_status(value):
    return "ok" if value in ("Updated", "Removed") else "error" if value == "Error" or str(value).startswith("Skipped:") else "muted"


def resource_line(r):
    return h(r.get("name", "—")) + " · " + h(r.get("kind", "Package"))


def render(records, report, *, running=False, failure="", timezone_info=("UTC", True)):
    zone, fallback = timezone_info
    timezone_label = zone + (" (fallback)" if fallback else "")
    resources = report.get("resources") or []
    issues = list(report.get("issues") or [])
    if failure:
        issues.append(failure)
    changed = [r for r in resources if r.get("status") in ("Updated", "Removed")]
    updated = report.get("updated", 0)
    current = report.get("unchanged", 0)
    metrics = ""
    for label, value, cls in (("Продуктов", len(records), ""), ("Изменено", updated, "ok"),
                              ("Без изменений", current, ""), ("Ошибок", len(issues), "error" if issues else "ok")):
        metrics += f'<div class="metric"><strong class="{cls}">{h(value)}</strong><small>{label}</small></div>'
    if running:
        message, cls = "⟳ Выполняется проверка GitHub…", "muted"
    elif issues or report.get("state") in ("Error", "Partial"):
        message, cls = f"⚠ Синхронизация завершена с ошибками ({len(issues)})", "warn"
    elif not report.get("last_run"):
        message, cls = "Ожидание первой проверки", "muted"
    elif updated:
        message, cls = f"✓ Обновлено: {updated} ресурсов", "ok"
    elif not resources:
        message, cls = "Нет ресурсов для синхронизации", "muted"
    else:
        message, cls = "✓ Все ресурсы актуальны", "ok"
    trigger = {"manual": "Вручную", "automatic": "Авто"}.get(report.get("trigger"), "")
    status = f'<div class="status-line"><strong class="{cls}">{message}</strong><small class="time">Последняя проверка: {h(time_text(report.get("last_run"), zone))} {h(trigger)} · {h(timezone_label)} · Авто / 60 мин</small></div>'
    if report.get("restart_required"):
        status += '<p class="warn" role="alert"><strong>⚠ Требуется перезапуск HA</strong></p><ul class="warn">' + "".join(
            f"<li>{h(item.get('path',''))}</li>" for item in report.get("restart_pending", [])) + "</ul>"
    if not running:
        if issues:
            status += '<ul class="error">' + "".join(f"<li>{h(i)}</li>" for i in issues) + "</ul>"
        if changed:
            status += '<ul class="ok">' + "".join(f"<li>{resource_line(r)} · {h(result_text(r.get('status')))}</li>" for r in changed) + "</ul>"
    dashboard = report.get("dashboard") or {}
    panels = ""
    for panel in dashboard.get("dashboards", []):
        slug = str(panel.get("slug", ""))
        title = h(slug)
        if re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)+", slug):
            title = f'<a href="/{h(slug)}/" target="_top">{title} ↗</a>'
        state = panel.get("state", "")
        panels += f'<tr><td>{title}</td><td class="num">{h(panel.get("views",0))}</td><td class="num {css_status(state)}">{h(result_text(state))}</td></tr>'
    if not panels:
        message = "Панели сохранены без изменений: неполные данные Git" if dashboard.get("state") == "Deferred" else "Нет данных"
        panels = f'<tr><td colspan="3" class="muted">{h(message)}</td></tr>'
    packages = report.get("packages") or {}
    loader = {"Configured":"Подключение создано","Current":"Подключены","Unavailable":"Ошибка подключения"}.get(packages.get("loader"), "Нет данных")
    reload = {"Requested":" · YAML-перезагрузка запрошена","Unavailable":" · YAML-перезагрузка недоступна","Not available":" · YAML-перезагрузка недоступна"}.get(packages.get("reload"), "")
    package_class = "error" if packages.get("loader") == "Unavailable" or packages.get("reload") in ("Unavailable","Not available") else "ok" if packages else "muted"
    package_html = f'<strong>Packages</strong><span class="{package_class}">{h(loader+reload)}</span>'
    product_rows = ""
    for identity, item in sorted(records.items()):
        product = item.get("product_id", "")
        instance = identity.partition("/")[2]
        product_rows += f'<tr><td title="{h(product)}">{h(name(product))}</td><td>{h(item.get("version",""))}</td><td>{h(item.get("type",""))}</td><td>{h(instance)}</td></tr>'
    if not product_rows:
        product_rows = '<tr><td colspan="4" class="muted">Ожидаются retained /sync</td></tr>'
    resource_rows = "".join(f'<tr><td>{resource_line(r)}</td><td class="{css_status(r.get("status"))}">{h(result_text(r.get("status","")))}</td></tr>' for r in resources)
    if not resource_rows:
        resource_rows = '<tr><td colspan="2" class="muted">Нет данных</td></tr>'
    technical = '<p>Источник реестра: MQTT retained /sync</p><p>Источник ресурсов: GitHub DigitalHouses</p><p>DH Lib Journal 2.0.3 · SQLite · 3000 записей</p><p>Home Assistant автоматически не перезапускается. Новые интеграции в пакетах могут требовать обычного перезапуска HA.</p>'
    technical += "<p>Timezone HA: " + h(timezone_label) + "</p>"
    repos = sorted({(str(x.get("repository","")),str(x.get("product_path",""))) for x in records.values()})
    if repos:
        technical += '<p>Источники продуктов:</p>' + "".join(f'<p>{h(repo)} / {h(path)}</p>' for repo,path in repos)
    return {"metrics":metrics,"status":status,"panels":panels,"packages":package_html,
            "product_count":str(len(records)),"product_rows":product_rows,
            "resource_count":str(len(resources)),"resource_rows":resource_rows,"technical":technical}


def page(version, token, fragments, *, can_sync, can_log, running=False):
    button = f'<button class="dh-lib-ui-button dh-lib-ui-primary" id="sync" type="button" data-token="{h(token)}"{" disabled" if running else ""}>Проверить и обновить</button>' if can_sync else ""
    log_assets = '<link rel="stylesheet" href="./toast.css?v=2.0.3">' if can_log else ""
    toast_js = '<script src="./toast.js?v=2.0.3"></script>' if can_log else ""
    return f'''<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>DH Sync</title><link rel="stylesheet" href="./dh-lib-ui.css"><link rel="stylesheet" href="./sync-ui.css">{log_assets}</head>
<body class="dh-lib-ui" data-version="{h(version)}" data-log="{int(can_log)}"><div id="chrome"><h1>DH Sync · v{h(version)}</h1></div>
<main class="dh-lib-ui-main">
<div id="home"><div class="sync-toolbar">{button}<span id="sync-time" class="muted"></span></div>
<div id="restart-warning" class="restart-warning" role="alert" hidden></div>
<div id="metrics" class="metrics"></div><div id="status" role="status" aria-live="polite"></div><div id="request_error" class="error" role="alert"></div>
<div class="sync-explorer" id="explorer"><aside class="dh-lib-ui-panel sync-tree"><h2 id="tree-title">Products</h2><div id="tree"></div></aside>
<section class="dh-lib-ui-panel sync-detail" id="detail"><button id="back" type="button" class="dh-lib-ui-button">Back</button><div id="detail-content"></div></section></div></div>
<div id="app-status" hidden></div><div id="settings" class="dh-lib-ui-panel" hidden><h2 id="settings-title">Settings</h2><div id="toast-settings"></div></div>
<noscript>JavaScript is required for the interactive explorer. <a href="./log">LOG</a></noscript>
</main>{toast_js}<script src="./dh-lib-ui.js"></script><script src="./sync-ui.js"></script></body></html>'''

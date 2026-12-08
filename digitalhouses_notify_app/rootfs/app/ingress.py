"""Small same-origin Ingress API; only Supervisor ingress proxy may connect."""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import json
import hashlib
from dh_lib_journal.http import get as journal_get
from dh_lib_journal import StorageUnavailable, viewer
from notification_viewer import NotificationViewer
import threading
from notification_core import NotificationError
from ha_timezone import timezone_value

HTML=Path(__file__).with_name("index.html")
UI_ASSETS={
    "/dh-lib-ui.css": ("dh_lib_ui/dh-lib-ui.css","text/css"),
    "/dh-lib-ui.js": ("dh_lib_ui/dh-lib-ui.js","application/javascript"),
    "/notify-ui.css": ("notify-ui.css","text/css"),
    "/notify-ui.js": ("notify-ui.js","application/javascript"),
}
ALLOWED={"internal/notifications/"+action for action in ("config","test","clear","vacuum","language")} | {"internal/ha/retry"}


def serve(service,*,host,port,allowed):
    # Version static product/UI resources by content, once per process.
    # An upgrade must not reuse cached JS/CSS under the old resource URL.
    page=HTML.read_bytes()
    for url,(path,_) in UI_ASSETS.items():
        digest=hashlib.sha256((HTML.parent/path).read_bytes()).hexdigest()[:16]
        page=page.replace(('".'+url+'"').encode(),('".'+url+'?v='+digest+'"').encode())
    manager=getattr(service,"notifications",None)
    adapter=NotificationViewer(manager) if manager is not None else None
    class Handler(BaseHTTPRequestHandler):
        def setup(self):
            # Also bound header/idle reads, not just validated POST bodies.
            self.request.settimeout(10)
            super().setup()

        def authorized(self):
            if self.client_address[0] not in allowed:
                self.send_error(403)
                return False
            return True

        def output(self,status,body,content_type="application/json",filename=None,headers=None):
            if content_type=="application/json":
                body=json.dumps(body,ensure_ascii=False,allow_nan=False).encode()
            self.send_response(status)
            self.send_header("Content-Type",content_type if ";" in content_type else content_type+"; charset=utf-8")
            for name,value in (headers or {"Cache-Control":"no-store","X-Content-Type-Options":"nosniff"}).items():
                self.send_header(name,value)
            self.send_header("Content-Security-Policy","default-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; object-src 'none'; base-uri 'none'")
            if filename:
                self.send_header("Content-Disposition",'attachment; filename="'+filename+'"')
            self.send_header("Content-Length",str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def viewer_response(self,method):
            if adapter is None:return False
            # Keep original shared LOG CSS dispatch and bytes.
            if self.path.split("?",1)[0]=="/dh-lib-journal.css" and getattr(service,"journal",None) is not None:
                return False
            response=viewer.get(adapter,self.path,timezone_value(getattr(service,"ha_timezone",None)),method=method)
            if response is None:return False
            self.output(response.status,response.body,response.content_type,response.filename,response.headers)
            return True

        def do_GET(self):
            if not self.authorized():
                return
            if self.viewer_response("GET"):return
            if self.path in ("/","/index.html"):
                self.output(200,page,"text/html")
            elif self.path.split("?",1)[0] in UI_ASSETS:
                path,mime=UI_ASSETS[self.path.split("?",1)[0]]
                self.output(200,(HTML.parent/path).read_bytes(),mime)
            elif self.path=="/api/history" and manager is not None:
                try:self.output(200,manager.history())
                except NotificationError:self.output(503,{"error":"History statistics unavailable"})
            elif self.path=="/api/state":
                self.output(200,service.view())
            elif getattr(service,"journal",None) is not None:
                try:
                    result=journal_get(service.journal,self.path,timezone_value(getattr(service,"ha_timezone",None)))
                    if result is None:
                        self.send_error(404)
                    else:
                        body,mime,filename=result
                        self.output(200,body,mime,filename)
                except StorageUnavailable:
                    self.output(503,{"error":"journal_storage_unavailable"})
                except (ValueError,OverflowError):
                    self.output(400,{"error":"Invalid journal request"})
            else:
                self.send_error(404)

        def do_POST(self):
            if not self.authorized():
                return
            if self.viewer_response("POST"):return
            if self.path=="/api/log/clear" and getattr(service,"journal",None) is not None:
                try:
                    if self.headers.get_content_type()!="application/json" or not 0<int(self.headers.get("Content-Length","0"))<=128:
                        raise ValueError()
                    self.connection.settimeout(5)
                    data=json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                    if not isinstance(data,dict) or set(data)!={"confirm"} or data["confirm"] is not True:
                        raise ValueError()
                    if service.journal.clear():
                        self.output(200,{"ok":True})
                    else:
                        self.output(409,{"error":"journal_clear_unavailable"})
                except (ValueError,OSError):
                    self.output(400,{"error":"Invalid clear request"})
                return
            if self.path!="/api/command":
                self.send_error(404)
                return
            if self.headers.get_content_type()!="application/json":
                self.send_error(415)
                return
            try:
                size=int(self.headers.get("Content-Length","0"))
                if not 0<size<=65536:
                    raise NotificationError("Invalid request size")
                self.connection.settimeout(5)
                data=json.loads(self.rfile.read(size))
                if not isinstance(data,dict) or set(data)!={"topic","payload"} or not isinstance(data["topic"],str) or data["topic"] not in ALLOWED:
                    raise NotificationError("Invalid command")
                result=service.submit(data["topic"],data["payload"])
                self.output(200,result)
            except (ValueError,TypeError,OSError) as exc:
                self.output(400,{"error":str(exc) if isinstance(exc,NotificationError) else "Invalid request"})

        def log_message(self,*args):
            pass
    server=ThreadingHTTPServer((host,port),Handler)
    threading.Thread(target=server.serve_forever,daemon=True,name="ingress").start()
    return server

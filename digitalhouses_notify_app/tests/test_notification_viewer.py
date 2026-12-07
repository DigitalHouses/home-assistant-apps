"""Exercise actual queue schema through the independent read-only viewer."""
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from tempfile import TemporaryDirectory
import hashlib
import json
import sqlite3
import unittest
from urllib.request import urlopen, Request
from urllib.error import HTTPError

from dh_lib_journal.viewer import get, PageQuery, ViewerTooLarge
from notification_core import NotificationQueue, Recipient
from notification_viewer import NotificationViewer, identity
from notifications import Notifications
from ingress import serve

class ViewerTests(unittest.TestCase):
    def setUp(self):
        tmp=TemporaryDirectory();self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        self.path=self.root/"notifications.sqlite3"
        self.ctrl=Notifications(None,self.root)
        self.adapter=NotificationViewer(self.ctrl)
        self.clock=1800000000.0
        self.queue=None
        self.addCleanup(self.close_queue)
        self.a=Recipient("a"*32,"notify.telegram",requires_internet=True,consolidate=False)
        self.b=Recipient("b"*32,"notify.file",requires_internet=False)
        self.ctrl.config["recipients"]=[dict(vars(self.a)),dict(vars(self.b))]
    def open_queue(self):
        self.queue=NotificationQueue(self.path,clock=lambda:self.clock)
        return self.queue
    def close_queue(self):
        if self.queue:self.queue.close();self.queue=None
    def add(self,ident,text="Message",recipients=None,**kw):
        self.clock+=1
        self.queue.enqueue(ident,text,recipients or [self.a,self.b],title="Title",**kw)
    def request(self,path):
        return get(self.adapter,path,"Asia/Almaty")
    def page(self,path="/api/messages"):
        r=self.request(path)
        self.assertEqual(r.status,200,r.body)
        return json.loads(r.body)
    def test_system_rows_localized_and_four_column_status(self):
        q=self.open_queue()
        sensor="binary_sensor.internet"
        q.observe_internet(sensor,False,[self.a])
        self.add("queued","Text",[self.a],internet_online=False)
        q.observe_internet(sensor,True,[self.a])
        q.complete(q.claim(self.a,ha_ready=True,internet_online=True))
        data=self.page()
        self.assertTrue(data["config"]["status_columns"])
        self.assertEqual([r["title"] for r in data["rows"]],["Internet disconnected","Title","Internet restored","Backlog delivery completed"])
        self.assertEqual([r["status"] for r in data["rows"]],["problem","sent","sent","sent"])
        self.assertIn("accumulate",data["rows"][0]["preview"])
        self.assertEqual(self.page("/api/messages?lang=ru")["rows"][0]["title"],"Интернет недоступен")
        detail=json.loads(self.request("/api/messages/detail?id="+data["rows"][-1]["id"]).body)
        self.assertEqual(detail["detail_rows"][0]["label"],"notify.telegram")
        self.assertEqual(detail["detail_rows"][0]["tone"],"success")
        self.assertNotIn("recipients",detail["text"])
        self.assertEqual(len(self.page("/api/messages?f.state=sent")["rows"]),1)
        self.assertIn("Backlog delivery completed",self.request("/api/messages/export").body.decode())

    def test_rate_limit_status_is_visible_and_refreshes(self):
        self.ctrl.config["enabled"]=True
        self.adapter.clock=lambda:self.clock
        self.a=replace(self.a,messages_per_minute=2)
        q=self.open_queue();self.add("one");self.add("two")
        q.complete(q.claim(self.a,ha_ready=True,internet_online=True))
        row=self.page()["rows"][-1]
        self.assertEqual(row["fields"]["summary"],"Rate limit · 1")
        self.assertIn("rate limit",row["fields"]["delivery"])
        self.assertEqual(self.page()["config"]["layout"],"compact")
        self.clock+=30
        new=self.page()["rows"][-1]
        self.assertNotEqual(new["revision"],row["revision"])
        self.assertNotIn("rate limit",new["fields"]["delivery"])

    def test_absent_disabled_and_existing_wal_read_only(self):
        self.assertEqual(self.request("/api/messages").status,503)
        self.assertEqual(list(self.root.iterdir()),[])
        self.open_queue();self.add("юникод: 🏠","First\nSecond")
        first=self.page()
        self.assertEqual(len(first["rows"]),1)
        row=first["rows"][0]
        self.assertNotIn("юникод",row["id"])
        self.assertEqual(json.loads(self.request("/api/messages/detail?id="+row["id"]).body)["text"],"First\nSecond")
        self.assertIsNone(self.ctrl.runtime)
        self.close_queue()
        before=hashlib.sha256(self.path.read_bytes()).hexdigest()
        self.assertEqual(self.page()["rows"],first["rows"])
        self.assertEqual(hashlib.sha256(self.path.read_bytes()).hexdigest(),before)
        self.assertIsNone(self.ctrl.runtime)
    def test_exact_batch_membership_mixed_delivery_and_mutation(self):
        q=self.open_queue();self.add("one");self.add("two")
        batch=q.claim(self.a,ha_ready=True,internet_online=True)
        q.fail(batch,outcome="unknown")
        q.complete(q.claim(self.b,ha_ready=True,internet_online=True))
        data=self.page();first,second=data["rows"]
        self.assertEqual(first["status"],"unknown")
        self.assertEqual(second["status"],"queued")
        self.assertIn("Outcome unknown",first["fields"]["delivery"])
        self.assertIn("Duplicate possible",first["fields"]["delivery"])
        self.assertIn("Sent (HA action confirmed)",first["fields"]["delivery"])
        self.assertNotIn("Outcome unknown",second["fields"]["delivery"])
        self.assertIn("Pending",second["fields"]["delivery"])
        detail=json.loads(self.request("/api/messages/detail?id="+first["id"]).body)
        self.assertTrue(data["config"]["structured_details"])
        self.assertNotIn("delivery",detail["fields"])
        self.assertEqual(detail["detail_rows"],[
            {"label":"notify.telegram","value":"Outcome unknown · Duplicate possible","tone":"warning"},
            {"label":"notify.file","value":"Sent (HA action confirmed)","tone":"success"}])
        pending=json.loads(self.request("/api/messages/detail?id="+second["id"]).body)
        self.assertTrue(all(r["tone"]=="warning" for r in pending["detail_rows"]))
        errors=self.page("/api/messages?f.state=error")
        self.assertEqual([r["id"] for r in errors["rows"]],[first["id"]])
        self.assertEqual(self.page("/api/messages?f.state=sent&f.recipient="+"a"*32)["rows"],[])
        self.clock+=30
        q.complete(q.claim(self.a,ha_ready=True,internet_online=True))
        after=self.page()["rows"][0]
        self.assertEqual(after["id"],first["id"])
        self.assertNotEqual(after["revision"],first["revision"])
        self.assertNotIn("Outcome unknown",after["fields"]["delivery"])
        self.assertIn("Duplicate possible",after["fields"]["summary"])
    def test_paging_refresh_unicode_search_and_reused_seq(self):
        from urllib.parse import urlencode
        q=self.open_queue()
        for i in range(6):self.add(str(i),"Привет" if i==0 else "other")
        newest=self.page("/api/messages?limit=2&q=ПРИВЕТ")
        self.assertEqual(newest["rows"],[])
        self.assertTrue(newest["has_more"])
        cursor=newest["next_cursor"]
        old=self.page("/api/messages?"+urlencode({"limit":2,"cursor":cursor}))
        self.assertEqual(len(old["candidate_ids"]),2)
        path="/api/messages?"+urlencode([("limit","2"),("cursor",cursor),*[("refresh_id",i) for i in old["candidate_ids"]]])
        before=self.page(path)
        self.add("new")
        after=self.page(path)
        self.assertEqual(before["candidate_ids"],after["candidate_ids"])
        self.assertNotEqual(before["latest_revision"],after["latest_revision"])
        newest=self.page()["rows"][-1]
        # Simulate retention removing newest terminal record, then rowid reuse.
        seq=int(newest["id"].split(".")[0])
        with q.transaction():
            q.db.execute("DELETE FROM deliveries WHERE message_id=?",(seq,))
            q.db.execute("DELETE FROM messages WHERE seq=?",(seq,))
        self.add("replacement")
        self.assertEqual(self.request("/api/messages/detail?id="+newest["id"]).status,404)
        search=self.page("/api/messages?q=ПРИВЕТ")
        self.assertEqual(len(search["rows"]),1)
        self.assertEqual(search["rows"][0]["preview"],"Привет")
    def test_multiline_complete_preview(self):
        self.open_queue()
        body="First line\n"+("Long text "*350)+"\nLast line"
        self.add("multiline",body)
        row=self.page()["rows"][0]
        self.assertEqual(row["preview"],body)
        self.assertFalse(row["preview_truncated"])
        self.assertTrue(self.page()["config"]["wrap_messages"])

    def test_bounded_preview_detail_export(self):
        q=self.open_queue()
        body="🏠"*70000+"\nlast line"
        self.add("large",body)
        row=self.page()["rows"][0]
        self.assertEqual(len(row["preview"]),8192)
        self.assertTrue(row["preview_truncated"])
        self.assertTrue(self.page()["config"]["wrap_messages"])
        d=json.loads(self.request("/api/messages/detail?id="+row["id"]).body)
        self.assertEqual(d["text"],body)
        export=self.request("/api/messages/export")
        self.assertEqual(export.status,200)
        self.assertIn(body,export.body.decode())
        query=PageQuery("en","UTC",False,"",(),None,50,())
        with self.assertRaises(ViewerTooLarge):self.adapter.export(query,max_bytes=500)
    def test_authorized_ingress_and_no_mutation(self):
        q=self.open_queue();self.add("message")
        svc=SimpleNamespace(notifications=self.ctrl,journal=None,ha_timezone=SimpleNamespace(snapshot=lambda:("Asia/Almaty",False)))
        def start(allowed):
            server=serve(svc,host="127.0.0.1",port=0,allowed=allowed)
            self.addCleanup(server.server_close);self.addCleanup(server.shutdown)
            return "http://127.0.0.1:"+str(server.server_address[1])
        base=start({"127.0.0.1"})
        for path in ("/messages","/dh-lib-journal-viewer.js","/dh-lib-journal.css","/api/messages"):
            with urlopen(base+path) as r:
                self.assertEqual(r.headers["Cache-Control"],"no-store")
                self.assertEqual(r.headers["Referrer-Policy"],"no-referrer")
                self.assertIn("default-src 'self'",r.headers["Content-Security-Policy"])
        with self.assertRaises(HTTPError) as e:
            urlopen(Request(base+"/api/messages",data=b"{}"))
        self.assertEqual(e.exception.code,405)
        with self.assertRaises(HTTPError) as e:
            urlopen(start(set())+"/api/messages")
        self.assertEqual(e.exception.code,403)
        self.assertEqual(q.pending(),[{"recipient":self.a.key,"count":1},{"recipient":self.b.key,"count":1}])
    def test_indexed_bounded_reads(self):
        q=self.open_queue()
        for i in range(200):self.add(str(i),recipients=[self.b])
        with self.adapter.read() as db:
            self.assertEqual(len(self.adapter.rows(db,before=150,limit=50)),50)
            plans=[r["detail"] for r in db.execute("EXPLAIN QUERY PLAN SELECT seq,id FROM messages WHERE seq<? ORDER BY seq DESC LIMIT 50",(150,))]
            self.assertTrue(any("INTEGER PRIMARY KEY" in p for p in plans),plans)
            plans=[r["detail"] for r in db.execute("EXPLAIN QUERY PLAN SELECT d.seq,b.state FROM deliveries d LEFT JOIN batches b ON d.recipient=b.recipient WHERE d.message_id IN (?,?)",(1,2))]
            self.assertTrue(any("message_id" in p and "SEARCH" in p for p in plans),plans)

if __name__=="__main__":unittest.main()

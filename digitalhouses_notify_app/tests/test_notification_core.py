import sqlite3
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor

from notification_core import (
    NotificationQueue, NotificationError, Recipient, PERSISTENT, units,
    RETRY_DELAYS, MIN_INTERVAL, HISTORY_RETENTION, OFFLINE_MARKER,
)


class QueueTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path=Path(self.temp.name)/"notifications.sqlite3"
        self.now=1700000000.0
        self.q=NotificationQueue(self.path,clock=lambda:self.now,pending_limit=12)
        self.addCleanup(lambda:self.q.close())
        self.tg=Recipient("chat","notify.telegram_client",requires_internet=True)
        self.local=Recipient("ui",PERSISTENT)

    def restart(self):
        self.q.close()
        self.q=NotificationQueue(self.path,clock=lambda:self.now,pending_limit=12)

    def enqueue(self, ident, text, recipients=None, **kw):
        return self.q.enqueue(ident,text,[self.tg,self.local] if recipients is None else recipients,
                              include_time=False,**kw)

    def claim(self, recipient=None, online=True, ready=True, language="en"):
        return self.q.claim(recipient or self.tg,ha_ready=ready,internet_online=online,language=language)

    def test_storage_admission_preserves_pending_and_existing_retry(self):
        from unittest.mock import patch
        from collections import namedtuple
        from notification_core import QueueCapacityError
        r=self.local
        self.enqueue("keep","original",[r])
        self.q.storage_budget=self.q.live_bytes()+4096
        with self.assertRaises(QueueCapacityError):self.enqueue("too-large","x"*10000,[r])
        self.assertFalse(self.enqueue("keep","original",[r]))
        self.q.storage_budget=256*1024*1024
        disk=namedtuple("Disk","total used free")
        with patch("notification_core.shutil.disk_usage",return_value=disk(100,99,1)):
            with self.assertRaises(QueueCapacityError):self.enqueue("disk-full","new",[r])
            self.q.complete(self.claim(r))
        self.assertEqual(self.q.record_count,1)
        self.assertEqual(self.q.pending(),[])

    def test_storage_recovery_marks_interrupted_batch_unknown(self):
        self.enqueue("saved","original",[self.local]);b=self.claim(self.local)
        self.q.recover_interrupted()
        status=self.q.status(self.local.key);self.assertEqual(status["state"],"unknown");self.assertTrue(status["duplicate_possible"])
        self.now+=RETRY_DELAYS[0];retry=self.claim(self.local)
        self.assertEqual(retry.text,b.text);self.assertTrue(retry.duplicate_possible)
        self.q.complete(retry)

    def test_wall_clock_rollback_bounds_live_and_restarted_deadlines(self):
        self.enqueue("first","first",[self.local]);self.q.complete(self.claim(self.local))
        self.enqueue("next","next",[self.local]);self.now-=3600;self.q.reconcile_clock()
        self.assertLessEqual(self.q.next_due(self.local.key)-self.now,60)
        self.assertIsNone(self.claim(self.local));self.now+=1
        batch=self.claim(self.local);self.q.fail(batch)
        self.now-=7200;self.restart()
        self.assertLessEqual(self.q.next_due(self.local.key)-self.now,300)
        self.now+=300;self.q.complete(self.claim(self.local))
        self.assertFalse(self.q.pending())

    def test_retention_guard_checked_for_every_batch(self):
        from contextlib import contextmanager
        from unittest.mock import patch
        for i in range(5):
            self.enqueue(str(i),"terminal",[self.local])
            self.q.complete(self.claim(self.local))
            self.now+=60
        checks=[]
        @contextmanager
        def guard():
            checks.append(1)
            yield len(checks)==1
        with patch("notification_core.PRUNE_BATCH",2):
            removed=self.q.prune_history(1,0,check_age=False,guard=guard)
        self.assertEqual(removed,2)
        self.assertEqual(self.q.record_count,3)
        self.assertEqual(len(checks),2)

    def test_partial_pending_index_migrates_existing_v4_queue(self):
        self.enqueue("sent","terminal",[self.local])
        self.q.complete(self.claim(self.local))
        self.enqueue("waiting","pending",[self.local])
        before=self.q.db.execute("SELECT * FROM deliveries ORDER BY seq").fetchall()
        with self.q.transaction():
            self.q.db.execute("DROP INDEX pending_by_recipient")
            self.q.db.execute("CREATE INDEX pending_by_recipient ON deliveries(recipient,sent,seq)")
        self.restart()
        self.assertEqual(self.q.db.execute("PRAGMA user_version").fetchone()[0],4)
        self.assertEqual(self.q.db.execute("SELECT * FROM deliveries ORDER BY seq").fetchall(),before)
        self.assertEqual(self.q.pending(),[{"recipient":self.local.key,"count":1}])
        sql=self.q.db.execute("SELECT sql FROM sqlite_master WHERE name='pending_by_recipient'").fetchone()[0]
        self.assertIn("WHERE sent=0",sql)
        for query in ("SELECT count(*) FROM deliveries WHERE sent=0","SELECT recipient,count(*) FROM deliveries WHERE sent=0 GROUP BY recipient ORDER BY recipient"):
            plans=[r[3] for r in self.q.db.execute("EXPLAIN QUERY PLAN "+query)]
            self.assertTrue(any("pending_by_recipient" in plan for plan in plans),plans)

    def test_same_id_replayed_with_different_transport_timestamp(self):
        self.assertTrue(self.enqueue("event:stable","same",event_at="2026-12-07T10:00:00+00:00"))
        self.assertFalse(self.enqueue("event:stable","same",event_at="2026-12-07T10:01:00+00:00"))
        self.assertEqual(self.q.record_count,1)
        with self.assertRaisesRegex(NotificationError,"conflict"):
            self.enqueue("event:stable","different",event_at="2026-12-07T10:01:00+00:00")

    def test_persistent_native_title_retry_and_legacy(self):
        from dataclasses import replace
        r=replace(self.local,messages_per_minute=0,include_time=True)
        self.q.enqueue("native","Body",[r],title="Title",event_at="2026-12-07T12:34:56+00:00")
        b=self.claim(r); self.assertEqual((b.native_title,b.native_message),("Title","07/12/26 12:34:56 Body"))
        self.q.fail(b);self.restart();self.now+=5
        retry=self.claim(r);self.assertEqual((retry.text,retry.native_title,retry.native_message),(b.text,b.native_title,b.native_message));self.q.complete(retry)
        r=replace(r,layout="single_line",home="HOME")
        self.q.enqueue("single","Body\nsecond",[r],title="Title\nnext",event_at="2026-12-07T12:34:56+00:00")
        b=self.claim(r);self.assertEqual((b.native_title,b.native_message),("Title next","[HOME] 07/12/26 12:34:56 Body second"));self.q.complete(b)
        self.enqueue("legacy","body",[r],title="old")
        self.q.db.execute("UPDATE deliveries SET format_key=? WHERE sent=0",('["HOME",false,"single_line"]',))
        b=self.claim(r);self.assertIsNone(b.native_message);self.assertIn("old",b.text);self.q.complete(b)
        self.enqueue("untitled","body",[r]);b=self.claim(r);self.assertIsNone(b.native_message);self.q.complete(b)
        r=replace(r,max_length=5,home="",layout="multiline")
        self.enqueue("fragment","body",[r],title="long title");b=self.claim(r);self.assertIsNone(b.native_message);self.assertEqual(b.text,"long ")

    def test_per_recipient_rate_limit_attempts_restart_and_unlimited(self):
        from dataclasses import replace
        r=replace(self.tg,messages_per_minute=2,consolidate=True)
        local=replace(self.local,messages_per_minute=0)
        self.enqueue("a","one",[r,local]);self.enqueue("b","two",[r,local])
        first=self.claim(r);self.q.fail(first)
        self.q.complete(self.claim(local));self.q.complete(self.claim(local))
        self.restart()
        self.now+=5
        self.assertIsNone(self.claim(r))
        self.assertEqual(self.q.waiting_reason(r,ha_ready=True,internet_online=True),"rate_limit")
        self.assertEqual(self.q.next_due(r.key),self.now+25)
        self.now+=25
        retry=self.claim(r);self.assertEqual(retry.text,first.text);self.q.complete(retry)
        self.assertIsNone(self.claim(r))
        self.now+=30
        self.assertEqual(self.claim(r).text,"two")
        for invalid in (-1,3601,True,1.5,None):
            with self.assertRaises(NotificationError):replace(r,messages_per_minute=invalid).validate()

    def test_online_and_unknown_backlogs_are_not_consolidated(self):
        for connectivity in (True,None):
            with self.subTest(connectivity=connectivity):
                self.enqueue(f"{connectivity}-1","one",[self.tg],internet_online=connectivity)
                self.enqueue(f"{connectivity}-2","two",[self.tg],internet_online=connectivity)
                if connectivity is None:
                    self.assertIsNone(self.claim(online=None))
                self.restart()
                first=self.claim()
                self.assertEqual(first.text,"one")
                self.q.complete(first)
                self.assertIsNone(self.claim())
                self.now+=MIN_INTERVAL
                second=self.claim()
                self.assertEqual(second.text,"two")
                self.q.complete(second)
                self.now+=MIN_INTERVAL
                self.assertEqual(self.q.pending(),[])

    def test_rate_limit_backlog_stays_individual(self):
        self.enqueue("1","one",[self.tg],internet_online=True)
        self.q.complete(self.claim())
        self.enqueue("2","two",[self.tg],internet_online=True)
        self.enqueue("3","three",[self.tg],internet_online=True)
        self.assertIsNone(self.claim())
        self.now+=MIN_INTERVAL
        second=self.claim()
        self.assertEqual(second.text,"two")
        self.q.complete(second)
        self.now+=MIN_INTERVAL
        third=self.claim()
        self.assertEqual(third.text,"three")
        self.q.complete(third)
        self.assertEqual(self.q.pending(),[])

    def test_rate_limit_and_retry_backlog_stays_individual(self):
        self.enqueue("1","one",[self.tg],internet_online=True)
        first=self.claim()
        self.q.fail(first)
        self.enqueue("2","two",[self.tg],internet_online=True)
        self.enqueue("3","three",[self.tg],internet_online=True)
        self.now+=RETRY_DELAYS[0]
        retry=self.claim()
        self.assertEqual((retry.id,retry.text),(first.id,"one"))
        self.q.complete(retry)
        self.assertIsNone(self.claim())
        self.now+=MIN_INTERVAL
        second=self.claim()
        self.assertEqual(second.text,"two")
        self.q.complete(second)
        self.now+=MIN_INTERVAL
        third=self.claim()
        self.assertEqual(third.text,"three")
        self.q.complete(third)
        self.assertEqual(self.q.pending(),[])

    def test_independent_fifo_and_internet_recovery_batch(self):
        self.enqueue("1","one",title="Title")
        self.enqueue("2","two")
        self.assertIsNone(self.claim(online=False))
        self.assertIsNone(self.claim(online=None))
        self.assertIsNone(self.claim(ready=False))
        b=self.claim(self.local,online=False)
        self.assertEqual(b.text,"Title\none")
        self.q.complete(b)
        self.now+=MIN_INTERVAL
        local_batch=self.claim(self.local,online=False)
        self.assertEqual(local_batch.text,"two")
        self.q.complete(local_batch)
        self.assertEqual(self.q.pending(),[{"recipient":"chat","count":2}])
        b=self.claim()
        self.assertEqual(b.text,OFFLINE_MARKER+"Consolidated message\n\nTitle\none\n\ntwo")
        self.q.complete(b)
        self.restart()
        self.assertEqual(self.q.pending(),[])
        self.assertIsNone(self.claim())

    def test_localized_consolidated_heading_and_frozen_retry(self):
        self.enqueue("1","one",[self.tg],internet_online=False)
        self.enqueue("2","two",[self.tg],internet_online=False)
        b=self.claim(language="ru")
        self.assertEqual(b.text,OFFLINE_MARKER+"Консолидированное сообщение\n\none\n\ntwo")
        self.q.fail(b)
        self.restart()
        self.now+=RETRY_DELAYS[0]
        self.assertEqual(self.claim(language="en").text,b.text)

    def test_outage_recovery_durable_and_confirmed_counts(self):
        import json
        sensor="binary_sensor.internet"
        def events():
            return [(r[0],json.loads(r[1])) for r in self.q.db.execute(
                "SELECT title,message FROM messages WHERE source='dh_notify_system' ORDER BY seq")]
        self.q.observe_internet(sensor,True,[self.tg])
        self.assertEqual(events(),[])
        self.q.observe_internet(sensor,False,[self.tg])
        self.q.observe_internet(sensor,False,[self.tg])
        self.q.observe_internet(sensor,None,[self.tg])
        self.enqueue("one","one",[self.tg],internet_online=False)
        self.enqueue("two","two",[self.tg],internet_online=False)
        self.restart()
        self.now+=30
        self.q.observe_internet(sensor,True,[self.tg])
        self.assertEqual([r[0] for r in events()],["internet_disconnected","internet_restored"])
        self.assertEqual(events()[1][1]["messages"],2)
        self.assertEqual(events()[1][1]["seconds"],30)
        batch=self.claim()
        self.q.fail(batch,outcome="unknown")
        self.assertEqual(len(events()),2)
        self.restart()
        self.now+=RETRY_DELAYS[0]
        retry=self.claim()
        self.assertEqual(retry.text,batch.text)
        self.q.complete(retry)
        code,stats=events()[-1]
        self.assertEqual(code,"backlog_completed")
        self.assertEqual((stats["confirmed"],stats["consolidated"],stats["batches"]),(2,1,1))
        self.assertEqual(stats["recipients"][self.tg.target]["confirmed"],2)
        self.assertEqual(stats["uncertain_batches"],1)
        self.assertEqual(self.q.pending(),[])
        self.restart()
        self.q.observe_internet(sensor,True,[self.tg])
        self.assertEqual(len(events()),3)
        self.assertEqual(self.q.record_count,5)
        self.now+=HISTORY_RETENTION+1
        self.assertEqual(self.q.prune_history(),5)
        self.assertEqual(self.q.record_count,0)

    def test_outage_two_recipients_distinct_originals_and_migration_v3(self):
        import json
        from dataclasses import replace
        other=replace(self.tg,key="other",target="notify.other")
        # Recreate the previous schema without touching existing delivery data.
        self.enqueue("legacy","older",[self.tg])
        self.q.db.execute("DROP INDEX offline_pending")
        self.q.db.execute("DROP TABLE internet_recovery")
        self.q.db.execute("PRAGMA user_version=3")
        self.restart()
        self.assertEqual(self.q.record_count,1)
        self.assertEqual(self.q.db.execute("PRAGMA user_version").fetchone()[0],4)
        self.q.complete(self.claim())
        self.now+=MIN_INTERVAL
        sensor="binary_sensor.internet"
        self.q.observe_internet(sensor,False,[self.tg,other])
        for i in range(2):
            self.enqueue(str(i),"message",[self.tg,other],internet_online=False)
        self.q.observe_internet(sensor,True,[self.tg,other])
        def events():
            return [(r[0],json.loads(r[1])) for r in self.q.db.execute(
                "SELECT title,message FROM messages WHERE source='dh_notify_system' ORDER BY seq")]
        self.assertEqual(events()[-1][1]["messages"],2)
        self.assertEqual(events()[-1][1]["deliveries"],4)
        self.q.complete(self.claim())
        self.assertEqual(len(events()),2)
        self.q.complete(self.claim(other))
        self.assertEqual(events()[-1][0],"backlog_completed")
        self.assertEqual(events()[-1][1]["confirmed"],4)
        self.assertEqual(events()[-1][1]["consolidated"],2)
        self.assertEqual(len(events()[-1][1]["recipients"]),2)

    def test_repeated_outage_and_cancellation_never_false_success(self):
        import json
        sensor="binary_sensor.internet"
        self.q.observe_internet(sensor,False,[self.tg])
        self.enqueue("one","one",[self.tg],internet_online=False)
        self.q.observe_internet(sensor,True,[self.tg])
        batch=self.claim()
        self.q.fail(batch)
        self.q.observe_internet(sensor,False,[self.tg])
        self.enqueue("two","two",[self.tg],internet_online=False)
        self.q.observe_internet(sensor,True,[self.tg])
        self.q.clear_pending(**self.q.pending_confirmation())
        rows=self.q.db.execute("SELECT title,message FROM messages WHERE source='dh_notify_system' ORDER BY seq").fetchall()
        self.assertEqual([r["title"] for r in rows],["internet_disconnected","internet_restored","internet_disconnected","internet_restored","backlog_cancelled"])
        self.assertEqual(json.loads(rows[-1]["message"])["confirmed"],0)
        self.assertEqual(self.q.pending(),[])

    def test_history_requires_at_least_one_limit(self):
        with self.assertRaises(NotificationError):self.q.prune_history(0,0)
        self.assertEqual(self.q.prune_history(0,90),0)

    def test_offline_marker_survives_restart_and_separates_normal_messages(self):
        self.enqueue("offline","old",internet_online=False)
        self.restart()
        self.enqueue("online","new",internet_online=True)
        b=self.claim()
        self.assertEqual(b.text,OFFLINE_MARKER+"old")
        self.q.fail(b)
        self.restart()
        self.now+=RETRY_DELAYS[0]
        retry=self.claim()
        self.assertEqual(retry.text,b.text)
        self.q.complete(retry)
        self.now+=MIN_INTERVAL
        self.assertEqual(self.claim().text,"new")
        self.assertEqual(self.claim(self.local,online=False).text,"old")

    def test_unknown_and_frozen_retry_never_acquire_false_marker(self):
        self.enqueue("unknown","first",internet_online=None)
        self.assertIsNone(self.claim(online=None))
        frozen=self.claim()
        self.assertEqual(frozen.text,"first")
        self.q.fail(frozen)
        self.assertIsNone(self.claim(online=False))
        self.restart()
        self.now+=RETRY_DELAYS[0]
        self.assertEqual(self.claim().text,"first")

    def test_offline_marker_respects_unicode_limit_and_offsets(self):
        for limit in (2,7,12):
            r=Recipient("chat"+str(limit),self.tg.target,requires_internet=True,max_length=limit)
            original="😀abc漢字"
            self.enqueue(str(limit),original,[r],internet_online=False)
            fragments=[]
            while True:
                b=self.claim(r)
                if not b:break
                self.assertLessEqual(units(b.text),limit)
                if limit>=7:self.assertTrue(b.text.startswith(OFFLINE_MARKER))
                fragments.append(b.text.removeprefix(OFFLINE_MARKER))
                self.q.complete(b)
                self.now+=MIN_INTERVAL
            self.assertEqual("".join(fragments),original)

    def test_unknown_and_retry_resume_exact_frozen_batch(self):
        self.enqueue("1","first")
        batch=self.claim()
        self.restart()
        self.assertEqual(self.q.status("chat")["state"],"unknown")
        self.assertIsNone(self.claim())
        self.enqueue("2","second")
        self.now+=5
        retry=self.claim()
        self.assertEqual((retry.id,retry.text,retry.attempts),(batch.id,batch.text,2))
        self.assertTrue(retry.duplicate_possible)
        with self.assertRaises(NotificationError):
            self.q.complete(batch)
        self.q.complete(retry)
        row=self.q.db.execute("SELECT duplicate_possible,sent FROM deliveries WHERE recipient='chat' ORDER BY seq").fetchone()
        self.assertEqual(tuple(row),(1,1))
        self.assertIsNone(self.claim())
        self.now+=MIN_INTERVAL
        self.assertEqual(self.claim().text,"second")

    def test_service_failure_online_backoff_and_isolation(self):
        self.enqueue("1","payload")
        for delay in RETRY_DELAYS+(RETRY_DELAYS[-1],):
            batch=self.claim()
            self.assertIsNotNone(batch)
            self.q.fail(batch)
            self.assertEqual(self.q.next_due("chat"),self.now+delay)
            self.assertIsNone(self.claim())
            self.now+=delay
        local=self.claim(self.local)
        self.assertEqual(local.text,"payload")
        self.q.complete(local)
        blocked=self.claim()
        self.q.fail(blocked,outcome="blocked")
        self.now+=999
        self.assertIsNone(self.claim())
        self.assertIsNone(self.q.next_due("chat"))
        self.assertTrue(self.q.retry_blocked("chat"))
        self.q.complete(self.claim())

    def test_unicode_split_restart_and_no_loss(self):
        r=Recipient("chat","notify.telegram_client",max_length=4000)
        original="A"*3999+"😀"+"漢字"*3000+"\nend"
        self.enqueue("1",original,[r])
        fragments=[]
        b=self.claim(r)
        self.assertEqual(units(b.text),3999)
        fragments.append(b.text)
        self.q.complete(b)
        self.restart()
        self.now+=1
        b=self.claim(r)
        self.assertTrue(b.text.startswith("😀"))
        self.q.fail(b,outcome="unknown")
        self.restart()
        self.now+=5
        again=self.claim(r)
        self.assertEqual((again.id,again.text),(b.id,b.text))
        self.assertTrue(again.duplicate_possible)
        fragments.append(again.text)
        self.q.complete(again)
        self.now+=1
        while (b:=self.claim(r)) is not None:
            fragments.append(b.text)
            self.q.complete(b)
            self.now+=1
        self.assertTrue(all(units(s)<=4000 for s in fragments))
        self.assertEqual("".join(fragments),original)
        self.assertEqual(self.q.pending(),[])

    def test_batch_budget_and_separator(self):
        self.enqueue("1","a"*1999,[self.tg],internet_online=False)
        self.enqueue("2","b"*1999,[self.tg],internet_online=False)
        self.enqueue("3","c",[self.tg],internet_online=False)
        b=self.claim()
        self.assertEqual(b.text,OFFLINE_MARKER+"a"*1999)
        self.q.complete(b)
        self.now+=1
        self.assertEqual(self.claim().text,OFFLINE_MARKER+"Consolidated message\n\n"+"b"*1999+"\n\nc")

    def test_duplicate_id_and_destination_snapshot(self):
        self.assertTrue(self.enqueue("1","one"))
        self.assertFalse(self.enqueue("1","one",[Recipient("other","notify.other")]))
        with self.assertRaisesRegex(NotificationError,"conflict"):
            self.enqueue("1","different")
        self.assertIsNone(self.claim(Recipient("chat","notify.someone_else")))
        self.assertIsNone(self.claim(Recipient("chat",self.tg.target,enabled=False)))
        self.assertEqual(self.claim().target,self.tg.target)
        self.assertEqual(len(self.q.pending()),2)

    def test_invalid_and_atomic_capacity(self):
        for route in ("admins","unknown",None):
            with self.assertRaises(NotificationError):
                self.enqueue("bad","x",group_id=route)
        for bad in ("","  ","\x00","\ud800"):
            with self.assertRaises(NotificationError):
                self.enqueue("bad",bad)
        with self.assertRaises(NotificationError):
            self.enqueue("bad","x",[Recipient("bad","light.foo")])
        with self.assertRaises(NotificationError):
            self.enqueue("bad","x",[])
        with self.assertRaises(NotificationError):
            self.enqueue("bad","x",[self.tg,self.tg])
        self.assertEqual(self.q.pending(),[])
        for i in range(6):
            self.enqueue(str(i),"ok")
        with self.assertRaisesRegex(NotificationError,"capacity"):
            self.enqueue("overflow","x")
        self.assertIsNone(self.q.db.execute("SELECT id FROM messages WHERE id='overflow'").fetchone())
        self.assertEqual(sum(r["count"] for r in self.q.pending()),12)

    def test_transaction_failure_rolls_back_entire_fanout(self):
        self.q.db.execute("""CREATE TRIGGER inject_failure BEFORE INSERT ON deliveries
            WHEN NEW.recipient='ui' BEGIN SELECT RAISE(ABORT,'fault'); END""")
        with self.assertRaises(sqlite3.Error):
            self.enqueue("1","test")
        self.assertEqual(self.q.pending(),[])
        self.assertEqual(self.q.db.execute("SELECT count(*) FROM messages").fetchone()[0],0)
        self.q.db.execute("DROP TRIGGER inject_failure")
        self.assertTrue(self.enqueue("1","test"))

    def test_completion_rollback_preserves_all_batch_parts(self):
        self.enqueue("1","one",[self.tg],internet_online=False)
        self.enqueue("2","two",[self.tg],internet_online=False)
        b=self.claim()
        self.q.db.execute("""CREATE TRIGGER fail_commit BEFORE UPDATE ON deliveries
            WHEN OLD.seq=2 BEGIN SELECT RAISE(ABORT,'fault'); END""")
        with self.assertRaises(sqlite3.Error):
            self.q.complete(b)
        self.assertEqual(self.q.pending(),[{"recipient":"chat","count":2}])
        self.q.db.execute("DROP TRIGGER fail_commit")
        self.restart()
        self.now+=5
        again=self.claim()
        self.assertEqual(again.text,OFFLINE_MARKER+"Consolidated message\n\none\n\ntwo")
        self.q.complete(again)
        self.assertEqual(self.q.pending(),[])

    def test_no_grouping_and_changed_format(self):
        r=Recipient("chat",self.tg.target,requires_internet=True,consolidate=False)
        self.enqueue("1","one",[r])
        self.enqueue("2","two",[r])
        b=self.claim(r)
        self.assertEqual(b.text,"one")
        self.q.complete(b)
        self.now+=1
        self.q.complete(self.claim(r))
        self.enqueue("3","three",[self.tg],home="HOME",internet_online=False)
        self.enqueue("4","four",[self.tg],home="OTHER",internet_online=False)
        self.now+=1
        self.assertEqual(self.claim().text,OFFLINE_MARKER+"[HOME]\nthree")

    def test_concurrent_enqueue_idempotent(self):
        with ThreadPoolExecutor(max_workers=5) as executor:
            results=list(executor.map(lambda _:self.enqueue("same","content"),range(8)))
        self.assertEqual(results.count(True),1)
        self.assertEqual(sum(r["count"] for r in self.q.pending()),2)

    def test_timestamp_and_unknown_schema(self):
        self.q.enqueue("1","message",[self.tg],title="Hello",home="HOME",
                       event_at="2026-12-02T06:00:00+05:00")
        self.assertEqual(self.claim().text,"[HOME]\nHello\n02/12/26 01:00:00 message")
        with self.assertRaises(NotificationError):
            self.q.enqueue("2","message",[self.tg],event_at="2026-12-02T06:00:00")
        self.q.db.execute("PRAGMA user_version=99")
        self.q.close()
        with self.assertRaisesRegex(NotificationError,"Unsupported"):
            NotificationQueue(self.path)

    def test_per_recipient_format_local_time_and_batch(self):
        from dataclasses import replace
        single=replace(self.tg,layout="single_line",include_time=True)
        multi=replace(self.local,layout="multiline",include_time=False,home="My home",requires_internet=True)
        for i in range(2):
            self.q.enqueue(str(i),"Body\nsecond",[single,multi],title="Title",
                           event_at="2026-12-04T04:31:05+00:00",timezone_name="Asia/Almaty",internet_online=False)
        b=self.claim(single)
        self.assertEqual(b.text,OFFLINE_MARKER+"Consolidated message\n"+("04/12/26 09:31:05 Title | Body second\n"*2).rstrip())
        self.assertEqual(self.claim(multi).text,OFFLINE_MARKER+"Consolidated message\n\n[My home]\nTitle\nBody\nsecond\n\n[My home]\nTitle\nBody\nsecond")
        self.restart()
        self.now+=5
        self.assertEqual(self.claim(single).text,b.text)

    def test_multiline_timestamp_prefixes_message_not_separate_line(self):
        from dataclasses import replace
        multi=replace(self.local,layout="multiline",include_time=True)
        self.q.enqueue("1","Body\nsecond",[multi],title="Title",
                       event_at="2026-12-04T05:42:37+00:00",timezone_name="Asia/Almaty")
        b=self.claim(multi)
        self.assertEqual(b.text,"Title\n04/12/26 10:42:37 Body\nsecond")
        self.q.complete(b)
        self.now+=MIN_INTERVAL
        self.q.enqueue("2","Body",[multi],title="",
                       event_at="2026-12-04T05:42:37+00:00",timezone_name="Asia/Almaty")
        self.assertEqual(self.claim(multi).text,"04/12/26 10:42:37 Body")

    def test_non_internet_never_consolidates_and_notes_not_delivered(self):
        from dataclasses import replace
        local=replace(self.local,consolidate=True,note="Private recipient note")
        for i in range(2):
            self.enqueue(str(i),"body",[local],title="Title")
        b=self.claim(local,online=False)
        self.assertEqual(b.text,"Title\nbody")
        self.q.complete(b)
        self.now+=MIN_INTERVAL
        self.assertEqual(self.claim(local,online=False).text,"Title\nbody")
        rows=self.q.db.execute("SELECT rendered,format_key,consolidate FROM deliveries").fetchall()
        self.assertTrue(all("Private recipient note" not in str(tuple(r)) and r["consolidate"]==0 for r in rows))

    def test_preexisting_frozen_batch_unchanged_when_internet_disabled(self):
        from dataclasses import replace
        self.enqueue("1","one",[self.tg],internet_online=False)
        self.enqueue("2","two",[self.tg],internet_online=False)
        b=self.claim()
        self.q.fail(b,outcome="unknown")
        self.restart()
        self.now+=5
        offline=replace(self.tg,requires_internet=False,consolidate=False)
        retry=self.claim(offline,online=True)
        self.assertEqual((retry.id,retry.text),(b.id,OFFLINE_MARKER+"Consolidated message\n\none\n\ntwo"))
        self.q.complete(retry)

    def test_legacy_frozen_online_batch_payload_survives_upgrade(self):
        # Simulate a batch already persisted by the previous implementation.
        self.enqueue("1","one",[self.tg],internet_online=True)
        self.enqueue("2","two",[self.tg],internet_online=True)
        first=self.claim()
        import json
        payload="Consolidated message\n\none\n\ntwo"
        self.q.db.execute("UPDATE batches SET payload=?,parts=? WHERE id=?",
                          (payload,json.dumps([[1,0,3],[2,0,3]]),first.id))
        self.restart()
        self.now+=RETRY_DELAYS[0]
        retry=self.claim()
        self.assertEqual((retry.id,retry.text),(first.id,payload))
        self.q.complete(retry)
        self.assertEqual(self.q.pending(),[])

    def test_actual_process_exit_after_claim(self):
        self.q.close()
        script = """
import os, sys
from notification_core import NotificationQueue, Recipient
q=NotificationQueue(sys.argv[1],clock=lambda:1700000000.0)
r=Recipient("chat","notify.telegram_client")
q.enqueue("crash","durable",[r],include_time=False)
assert q.claim(r,ha_ready=True,internet_online=True).text=="durable"
os._exit(17)
"""
        result=subprocess.run([sys.executable,"-c",script,str(self.path)],timeout=10)
        self.assertEqual(result.returncode,17)
        self.q=NotificationQueue(self.path,clock=lambda:self.now,pending_limit=12)
        self.assertEqual(self.q.status("chat")["state"],"unknown")
        self.now+=5
        b=self.claim()
        self.assertTrue(b.duplicate_possible)
        self.assertEqual(b.text,"durable")
        self.q.complete(b)
        self.assertEqual(self.q.pending(),[])

    def test_consistent_online_backup_restore_preserves_pending_and_progress(self):
        # An SQLite online backup includes committed WAL pages. A plain copy
        # of the main database file while the queue runs is not equivalent.
        r=Recipient("chat",self.tg.target,max_length=5)
        self.enqueue("1","abcde😀tail",[r,self.local])
        self.q.complete(self.claim(self.local))
        first=self.claim(r)
        self.assertEqual(first.text,"abcde")
        self.q.complete(first)
        self.now+=MIN_INTERVAL
        frozen=self.claim(r)
        self.assertEqual(frozen.text,"😀tai")
        backup=Path(self.temp.name)/"snapshot.sqlite3"
        with sqlite3.connect(backup) as destination:
            self.q.db.backup(destination)
        self.enqueue("later","outside snapshot",[r])
        with self.subTest("restore into separate queue"):
            restored=NotificationQueue(backup,clock=lambda:self.now,pending_limit=12)
            try:
                self.assertEqual(restored.pending(),[{"recipient":"chat","count":1}])
                self.assertIsNone(restored.claim(self.local,ha_ready=True,internet_online=True))
                self.assertEqual(restored.status("chat")["state"],"unknown")
                self.assertFalse(restored.enqueue("1","abcde😀tail",[r],include_time=False))
                self.assertEqual(restored.message_status("later")["deliveries"],[])
                self.now+=RETRY_DELAYS[0]
                retry=restored.claim(r,ha_ready=True,internet_online=True)
                self.assertEqual((retry.id,retry.text),(frozen.id,frozen.text))
                self.assertTrue(retry.duplicate_possible)
                restored.complete(retry)
                self.now+=MIN_INTERVAL
                tail=restored.claim(r,ha_ready=True,internet_online=True)
                self.assertEqual(tail.text,"l")
                restored.complete(tail)
                self.assertEqual(restored.pending(),[])
                self.assertTrue(all(x["state"]=="sent" for x in restored.message_status("1")["deliveries"]))
            finally:
                restored.close()
        self.assertEqual(self.q.status("chat")["state"],"sending")
        self.assertEqual(self.q.pending(),[{"recipient":"chat","count":2}])

    def test_history_count_age_and_manual_vacuum(self):
        from unittest.mock import patch
        from types import SimpleNamespace
        for i in range(8):
            self.enqueue(str(i),"x"*12000,[self.local])
            while self.q.pending():
                self.q.complete(self.claim(self.local))
                self.now+=MIN_INTERVAL
        self.enqueue("pending","keep",[self.tg])
        self.assertEqual(self.q.record_count,9)
        self.assertEqual(self.q.prune_history(4,0),5)
        self.assertEqual(self.q.record_count,4)
        self.assertEqual(self.q.pending(),[{"recipient":"chat","count":1}])
        self.assertEqual(self.q.message_status("0")["deliveries"],[])
        self.assertEqual(len(self.q.message_status("7")["deliveries"]),1)
        with patch("notification_core.shutil.disk_usage",return_value=SimpleNamespace(free=0)):
            with self.assertRaisesRegex(NotificationError,"free disk"):
                self.q.vacuum()
        result=self.q.vacuum()
        self.assertGreaterEqual(result["before_bytes"],result["after_bytes"])
        self.restart()
        self.assertEqual(self.q.record_count,4)
        self.assertEqual(self.q.pending(),[{"recipient":"chat","count":1}])
        self.now+=366*86400
        self.assertEqual(self.q.prune_history(4,0),0)
        self.assertEqual(self.q.prune_history(4,365),3)
        self.assertEqual(self.q.record_count,1)
        self.assertEqual(self.q.prune_history(1,1),0)

    def test_retention_keeps_pending_and_mixed_until_last_terminal(self):
        self.enqueue("old","complete",[self.local])
        self.q.complete(self.claim(self.local))
        self.now+=MIN_INTERVAL
        self.enqueue("mixed","both")
        self.q.complete(self.claim(self.local))
        self.enqueue("pending","never expire",[self.tg])
        self.now+=HISTORY_RETENTION-2
        self.assertEqual(self.q.prune_history(),0)
        self.now+=2
        self.assertEqual(self.q.prune_history(),1)
        self.assertEqual(self.q.message_status("old")["deliveries"],[])
        self.assertFalse(self.enqueue("mixed","both"))
        self.assertEqual(self.q.pending(),[{"recipient":"chat","count":2}])
        b=self.claim()
        self.q.complete(b)
        self.now+=MIN_INTERVAL
        self.q.complete(self.claim())
        self.now+=HISTORY_RETENTION
        self.assertEqual(self.q.prune_history(),2)
        self.assertEqual(self.q.pending(),[])

    def test_clear_rejects_stale_or_sending_and_preserves_dedup(self):
        self.enqueue("first","one")
        self.q.complete(self.claim(self.local))
        stale=self.q.pending_confirmation()
        self.enqueue("second","two",[self.tg])
        with self.assertRaisesRegex(NotificationError,"Queue changed"):
            self.q.clear_pending(**stale)
        batch=self.claim()
        with self.assertRaisesRegex(NotificationError,"in progress"):
            self.q.clear_pending(**self.q.pending_confirmation())
        self.q.fail(batch,outcome="unknown")
        confirm=self.q.pending_confirmation()
        self.assertEqual(confirm["count"],2)
        self.assertEqual(self.q.clear_pending(**confirm),2)
        self.assertEqual(self.q.pending(),[])
        self.assertIsNone(self.q.status("chat"))
        self.assertEqual(self.q.message_status("first")["deliveries"],[
            {"recipient":"chat","state":"cancelled","duplicate_possible":True},
            {"recipient":"ui","state":"sent","duplicate_possible":False}])
        self.restart()
        self.assertFalse(self.enqueue("first","one"))
        self.assertIsNone(self.claim())
        self.now+=HISTORY_RETENTION
        self.assertEqual(self.q.prune_history(),2)

    def test_clear_rolls_back_and_migrates_schema_one(self):
        self.enqueue("original","abc")
        self.q.complete(self.claim(self.local))
        batch=self.claim()
        self.q.fail(batch,outcome="unknown")
        self.q.db.execute("DROP INDEX offline_pending")
        self.q.db.execute("DROP TABLE internet_recovery")
        self.q.db.execute("ALTER TABLE deliveries DROP COLUMN offline_wait")
        self.q.db.execute("PRAGMA user_version=1")
        self.restart()
        self.assertEqual(self.q.db.execute("PRAGMA user_version").fetchone()[0],4)
        self.assertEqual(self.q.status("chat")["state"],"unknown")
        confirm=self.q.pending_confirmation()
        self.q.db.execute("""CREATE TRIGGER cancel_fail BEFORE DELETE ON batches
            BEGIN SELECT RAISE(ABORT,'injected failure'); END""")
        with self.assertRaises(sqlite3.Error):
            self.q.clear_pending(**confirm)
        self.assertEqual(self.q.pending_confirmation(),confirm)
        self.assertEqual(self.q.pending(),[{"recipient":"chat","count":1}])
        self.q.db.execute("DROP TRIGGER cancel_fail")
        self.assertEqual(self.q.clear_pending(**confirm),1)

    def test_prune_rolls_back_atomically(self):
        self.enqueue("old","one",[self.local])
        self.q.complete(self.claim(self.local))
        self.now+=HISTORY_RETENTION
        self.q.db.execute("""CREATE TRIGGER prune_fail BEFORE DELETE ON messages
            BEGIN SELECT RAISE(ABORT,'injected failure'); END""")
        with self.assertRaises(sqlite3.Error):
            self.q.prune_history()
        self.assertEqual(self.q.message_status("old")["deliveries"][0]["state"],"sent")
        self.q.db.execute("DROP TRIGGER prune_fail")
        self.assertEqual(self.q.prune_history(),1)

    def test_sqlite_full_rejects_new_message_without_losing_old(self):
        self.enqueue("old","durable",[self.tg])
        pages=self.q.db.execute("PRAGMA page_count").fetchone()[0]
        self.q.db.execute("PRAGMA max_page_count="+str(pages))
        with self.assertRaises(sqlite3.Error):
            self.enqueue("too-big","x"*100000,[self.tg])
        self.assertIsNone(self.q.db.execute("SELECT id FROM messages WHERE id='too-big'").fetchone())
        self.assertEqual(self.q.pending(),[{"recipient":"chat","count":1}])
        self.assertEqual(self.claim().text,"durable")

    def test_second_owner_cannot_recover_live_inflight(self):
        self.enqueue("1","payload",[self.tg])
        b=self.claim()
        with self.assertRaisesRegex(NotificationError,"owner"):
            NotificationQueue(self.path)
        self.assertEqual(self.q.status("chat")["state"],"sending")
        self.q.complete(b)

    def test_waiting_reasons_no_content(self):
        self.enqueue("1","private payload",[self.tg])
        self.assertEqual(self.q.waiting_reason(self.tg,ha_ready=True,internet_online=None),"internet_unknown")
        self.assertEqual(self.q.waiting_reason(self.tg,ha_ready=False,internet_online=True),"ha_unavailable")
        self.assertEqual(self.q.waiting_reason(Recipient("chat","notify.other"),
            ha_ready=True,internet_online=True),"recipient_changed")
        b=self.claim()
        self.q.fail(b)
        self.assertEqual(self.q.waiting_reason(self.tg,ha_ready=True,internet_online=True),"retry")

    def test_lower_limit_cannot_send_frozen_oversize(self):
        self.enqueue("1","x"*100,[self.tg])
        b=self.claim()
        self.q.fail(b)
        self.now+=5
        changed=Recipient("chat",self.tg.target,max_length=20)
        self.assertIsNone(self.claim(changed))
        self.assertEqual(self.q.waiting_reason(changed,ha_ready=True,internet_online=True),
                         "frozen_batch_exceeds_limit")
        self.assertEqual(self.q.pending(),[{"recipient":"chat","count":1}])
        self.assertEqual(self.claim().text,b.text)


if __name__=="__main__":
    unittest.main()

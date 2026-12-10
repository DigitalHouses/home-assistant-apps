"""Local single-group notification queue. No HA, MQTT, UI or background threads.

One instance per database. All mutations are serialized and committed before
return. The caller owns scheduling, recipient authorization and transport.
"""
from contextlib import contextmanager, nullcontext
from dataclasses import dataclass
from copy import deepcopy
from datetime import datetime, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
import fcntl
import hashlib
import json
from pathlib import Path
import re
import sqlite3
import shutil
import threading
import time
import uuid


class NotificationError(ValueError):
    """Sanitized local contract or queue error."""


class QueueCapacityError(NotificationError):
    """Pending delivery count or storage admission limit exceeded."""


# Admission guard only: never prune pending records to meet a byte budget.
# Account for allocated live pages, incoming UTF-8 copies and shared free disk.
STORAGE_BUDGET_BYTES = 256 * 1024 * 1024
DISK_RESERVE_BYTES = 64 * 1024 * 1024


RETRY_DELAYS = (5, 15, 30, 60, 120, 300)
SEPARATOR = "\n\n"
OFFLINE_MARKER = "🛜🚫 "
CONSOLIDATED = {"en":"Consolidated message","ru":"Консолидированное сообщение"}
MIN_INTERVAL = 1
DEFAULT_MESSAGES_PER_MINUTE = 60
MAX_MESSAGES_PER_MINUTE = 3600
HISTORY_RETENTION = 90 * 86400
DEFAULT_HISTORY_RECORDS = 10000
MAX_HISTORY_RECORDS = 100000
DEFAULT_HISTORY_DAYS = 90
MAX_HISTORY_DAYS = 365
PRUNE_BATCH = 500
HISTORY_CLEANUP_INTERVAL = 86400
PERSISTENT = "persistent_notification.create"
ENTITY = re.compile(r"notify\.[a-z0-9_]+\Z")


def units(text):
    """Conservative UTF-16 code unit budget, without splitting code points."""
    try:
        return len(text.encode("utf-16-le")) // 2
    except UnicodeError:
        raise NotificationError("Invalid Unicode") from None


def take(text, limit):
    end = 0
    used = 0
    for char in text:
        size = 2 if ord(char) > 0xFFFF else 1
        if used + size > limit:
            break
        end += 1
        used += size
    return text[:end]


def text_value(value, label, *, required=False, max_size=262144):
    if not isinstance(value, str) or "\x00" in value or (required and not value.strip()):
        raise NotificationError("Invalid " + label)
    if units(value) > max_size:
        raise NotificationError(label + " too long")
    return value


def timestamp(value):
    if not isinstance(value, str):
        raise NotificationError("Invalid event time")
    try:
        parsed = datetime.fromisoformat(value)
        if parsed.utcoffset() is None:
            raise ValueError
    except (ValueError, OverflowError):
        raise NotificationError("Event time requires UTC offset") from None
    return parsed.isoformat()


@dataclass(frozen=True)
class Recipient:
    key: str
    target: str
    requires_internet: bool = False
    consolidate: bool = True
    max_length: int = 4000
    enabled: bool = True
    layout: str = "multiline"
    include_time: bool = True
    home: str = ""
    note: str = ""
    messages_per_minute: int = DEFAULT_MESSAGES_PER_MINUTE

    def validate(self):
        text_value(self.key, "recipient key", required=True, max_size=256)
        if self.target != PERSISTENT and (
                not isinstance(self.target, str) or not ENTITY.fullmatch(self.target)):
            raise NotificationError("Unsupported recipient")
        if any(type(v) is not bool for v in (
                self.requires_internet, self.consolidate, self.enabled, self.include_time)):
            raise NotificationError("Invalid recipient flags")
        if type(self.max_length) is not int or not 2 <= self.max_length <= 4000:
            raise NotificationError("Invalid length budget")
        if type(self.messages_per_minute) is not int or not 0 <= self.messages_per_minute <= MAX_MESSAGES_PER_MINUTE:
            raise NotificationError("Invalid messages per minute")
        if self.layout not in ("single_line", "multiline"):
            raise NotificationError("Invalid notification layout")
        text_value(self.home, "home", max_size=256)
        text_value(self.note, "note", max_size=1024)


@dataclass(frozen=True)
class Batch:
    id: str
    recipient: str
    target: str
    text: str
    attempts: int
    duplicate_possible: bool
    requires_internet: bool = False
    native_title: str = ""
    native_message: str | None = None


_SCHEMA = (
    """CREATE TABLE messages (
      seq INTEGER PRIMARY KEY, id TEXT NOT NULL UNIQUE, fingerprint TEXT NOT NULL,
      title TEXT NOT NULL, message TEXT NOT NULL, event_at TEXT,
      accepted_at TEXT NOT NULL, source TEXT, severity TEXT)""",
    """CREATE TABLE deliveries (
      seq INTEGER PRIMARY KEY, message_id INTEGER NOT NULL REFERENCES messages(seq),
      recipient TEXT NOT NULL, target TEXT NOT NULL, requires_internet INTEGER NOT NULL,
      consolidate INTEGER NOT NULL, max_length INTEGER NOT NULL, rendered TEXT NOT NULL,
      format_key TEXT NOT NULL, offset INTEGER NOT NULL DEFAULT 0, sent INTEGER NOT NULL DEFAULT 0,
      duplicate_possible INTEGER NOT NULL DEFAULT 0, sent_at TEXT,
      offline_wait INTEGER NOT NULL DEFAULT 0,
      UNIQUE(message_id, recipient))""",
    """CREATE INDEX pending_by_recipient ON deliveries(recipient, sent, seq) WHERE sent=0""",
    """CREATE TABLE batches (
      id TEXT PRIMARY KEY, recipient TEXT NOT NULL UNIQUE, target TEXT NOT NULL,
      payload TEXT NOT NULL, parts TEXT NOT NULL, state TEXT NOT NULL,
      attempts INTEGER NOT NULL DEFAULT 0, next_at REAL NOT NULL DEFAULT 0,
      duplicate_possible INTEGER NOT NULL DEFAULT 0, reason TEXT)""",
    """CREATE TABLE channel_progress (
      recipient TEXT PRIMARY KEY, next_at REAL NOT NULL DEFAULT 0)""",
    """CREATE TABLE internet_recovery (id INTEGER PRIMARY KEY CHECK(id=1), state TEXT NOT NULL)""",
    """CREATE INDEX offline_pending ON deliveries(seq) WHERE sent=0 AND offline_wait=1""",
)


def history_stats(db, path):
    records,oldest=db.execute("SELECT count(*),min(accepted_at) FROM messages").fetchone()
    page_size=db.execute("PRAGMA page_size").fetchone()[0]
    free_pages=db.execute("PRAGMA freelist_count").fetchone()[0]
    size=0
    for file in (path,path.with_name(path.name+"-wal")):
        try:size+=file.stat().st_size
        except FileNotFoundError:pass
    return {"records":records,"oldest_at":oldest,"database_bytes":size,
            "reclaimable_bytes":page_size*free_pages}


class NotificationQueue:
    def __init__(self, path, *, clock=time.time, pending_limit=10000, storage_budget=STORAGE_BUDGET_BYTES, disk_reserve=DISK_RESERVE_BYTES):
        if type(pending_limit) is not int or pending_limit < 1:
            raise NotificationError("Invalid pending limit")
        self.clock = clock
        self._last_clock=clock()
        self.pending_limit = pending_limit
        self.storage_budget=storage_budget
        self.disk_reserve=disk_reserve
        self.lock = threading.RLock()
        path = Path(path)
        self.path = path
        self.owner = path.with_name(path.name + ".lock").open("a")
        self.db = None
        self._confirmation_cache = None
        try:
            try:
                fcntl.flock(self.owner.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                raise NotificationError("Queue already has an owner") from None
            self.db = sqlite3.connect(str(path), isolation_level=None,
                                      check_same_thread=False, timeout=5)
            self.db.row_factory = sqlite3.Row
            self.db.execute("PRAGMA foreign_keys=ON")
            self.db.execute("PRAGMA journal_mode=WAL")
            self.db.execute("PRAGMA synchronous=FULL")
            if (self.db.execute("PRAGMA quick_check").fetchone()[0] != "ok"
                    or self.db.execute("PRAGMA foreign_key_check").fetchone()):
                raise NotificationError("Queue integrity check failed")
            with self.transaction():
                version = self.db.execute("PRAGMA user_version").fetchone()[0]
                if version == 0:
                    if self.db.execute("SELECT 1 FROM sqlite_master WHERE type='table'").fetchone():
                        raise NotificationError("Unrecognized queue schema")
                    for statement in _SCHEMA:
                        self.db.execute(statement)
                    self.db.execute("PRAGMA user_version=4")
                elif version in (1,2):
                    # v1 -> v2 added cancelled state; v3 adds a delivery-local
                    # observed-outage flag. Never infer old outage history.
                    self.db.execute("ALTER TABLE deliveries ADD COLUMN offline_wait INTEGER NOT NULL DEFAULT 0")
                if version in (1,2,3):
                    self.db.execute(_SCHEMA[-2])
                    self.db.execute(_SCHEMA[-1])
                    self.db.execute("PRAGMA user_version=4")
                elif version not in (0,4):
                    raise NotificationError("Unsupported queue schema")
                # Index-only migration: keep schema v4 and all records intact.
                # The former full index included every terminal delivery.
                index=self.db.execute("SELECT sql FROM sqlite_master WHERE type='index' AND name='pending_by_recipient'").fetchone()
                if index is None or "WHERE sent=0" not in index[0]:
                    self.db.execute("DROP INDEX IF EXISTS pending_by_recipient")
                    self.db.execute("CREATE INDEX pending_by_recipient ON deliveries(recipient, sent, seq) WHERE sent=0")
                # An external action might have succeeded before its commit.
                self.db.execute("""UPDATE batches SET state='unknown',
                    duplicate_possible=1, reason='interrupted', next_at=?
                    WHERE state='sending'""", (self.clock() + RETRY_DELAYS[0],))
                # Persisted absolute deadlines may refer to a previous wall clock.
                self._bound_deadlines(self._last_clock,0)
            self.page_size=self.db.execute("PRAGMA page_size").fetchone()[0]
            self.record_count=self.db.execute("SELECT count(*) FROM messages").fetchone()[0]
            recovery=self.db.execute("SELECT state FROM internet_recovery WHERE id=1").fetchone()
            self.internet_state=json.loads(recovery["state"]) if recovery else {}
        except BaseException:
            self.close()
            raise

    @contextmanager
    def transaction(self):
        with self.lock:
            self.db.execute("BEGIN IMMEDIATE")
            try:
                yield
                self.db.execute("COMMIT")
            except BaseException:
                if self.db.in_transaction:
                    self.db.execute("ROLLBACK")
                raise

    def close(self):
        with self.lock:
            try:
                if self.db is not None:
                    self.db.close()
                    self.db = None
            finally:
                self.owner.close()

    def _bound_deadlines(self, now, shift):
        self.db.execute("UPDATE channel_progress SET next_at=max(?,min(next_at-?,?)) WHERE next_at>?",(now,shift,now+60,now))
        self.db.execute("UPDATE batches SET next_at=max(?,min(next_at-?,?)) WHERE state IN ('retry','unknown') AND next_at>?",(now,shift,now+max(RETRY_DELAYS),now))

    def reconcile_clock(self):
        with self.lock:
            now=self.clock()
            if now<self._last_clock:
                with self.transaction():self._bound_deadlines(now,self._last_clock-now)
            self._last_clock=now
            return now

    def live_bytes(self):
        return self.page_size*(self.db.execute("PRAGMA page_count").fetchone()[0]-self.db.execute("PRAGMA freelist_count").fetchone()[0])

    def recover_interrupted(self):
        # Only the sole dispatch worker calls this after its previous attempt
        # returned or failed. Sending could already have external side effects.
        with self.transaction():
            self.db.execute("""UPDATE batches SET state='unknown', duplicate_possible=1,
                reason='interrupted', next_at=? WHERE state='sending'""",(self.clock()+RETRY_DELAYS[0],))
        with self.lock:
            self.record_count=self.db.execute("SELECT count(*) FROM messages").fetchone()[0]
            row=self.db.execute("SELECT state FROM internet_recovery WHERE id=1").fetchone()
            self.internet_state=json.loads(row["state"]) if row else {}

    def enqueue(self, message_id, message, recipients, *, title="", group_id="default",
                event_at=None, source=None, severity=None, timezone_name=None, home=None, include_time=None,
                internet_online=None):
        if group_id != "default":
            raise NotificationError("Unsupported notification group")
        text_value(message_id, "message ID", required=True, max_size=256)
        text_value(message, "message", required=True)
        text_value(title, "title")
        if home is not None:
            text_value(home, "home", max_size=256)
        for label, value in (("source", source), ("severity", severity)):
            if value is not None:
                text_value(value, label, max_size=256)
        if event_at is not None:
            event_at = timestamp(event_at)
        if include_time is not None and type(include_time) is not bool:
            raise NotificationError("Invalid timestamp flag")
        fingerprint = hashlib.sha256(json.dumps(
            [title, message, event_at, source, severity], ensure_ascii=False,
            separators=(",", ":")).encode("utf-8")).hexdigest()
        with self.lock:
            old = self.db.execute("SELECT title,message,source,severity FROM messages WHERE id=?",
                                  (message_id,)).fetchone()
            if old:
                # The HA event timestamp is transport metadata, not the
                # semantic identity of a producer's explicitly retried ID.
                if tuple(old) != (title,message,source,severity):
                    raise NotificationError("Message ID conflict")
                return False  # Identical retry: never fan out to new recipients.
            selected = {}
            for recipient in recipients:
                if not isinstance(recipient, Recipient):
                    raise NotificationError("Invalid recipient")
                recipient.validate()
                if not recipient.enabled:
                    continue
                if recipient.key in selected:
                    raise NotificationError("Duplicate recipient")
                selected[recipient.key] = recipient
            if not selected:
                raise NotificationError("No enabled recipients")
            pending = self.db.execute(
                "SELECT count(*) FROM deliveries WHERE sent=0").fetchone()[0]
            if pending + len(selected) > self.pending_limit:
                raise QueueCapacityError("Pending queue capacity exceeded")
            # Bound storage before inserting: conservative UTF-8 copies,
            # page/row overhead and transaction headroom. Existing accepted
            # deliveries remain eligible for retry/drain at all times.
            incoming=(len(title.encode("utf-8"))+len(message.encode("utf-8"))+2*self.page_size)*(len(selected)+1)
            if (incoming>self.storage_budget or
                    shutil.disk_usage(self.path.parent).free<self.disk_reserve+2*incoming):
                raise QueueCapacityError("Notification storage admission limit exceeded")
            if self.live_bytes()+incoming>self.storage_budget:
                self.prune_history(MAX_HISTORY_RECORDS,0,check_age=False,
                                   live_limit=self.storage_budget-incoming)
            if self.live_bytes()+incoming>self.storage_budget:
                raise QueueCapacityError("Notification storage admission limit exceeded")
            with self.transaction():
                accepted = datetime.fromtimestamp(self.clock(), timezone.utc).isoformat()
                try:
                    zone = ZoneInfo(timezone_name) if timezone_name else timezone.utc
                except (ZoneInfoNotFoundError, ValueError, TypeError):
                    zone = timezone.utc
                local_time = datetime.fromisoformat(event_at or accepted).astimezone(zone).strftime("%d/%m/%y %H:%M:%S")
                def render(r):
                    prefix = r.home if home is None else home
                    show_time = r.include_time if include_time is None else include_time
                    head = (("[" + prefix + "]") if prefix else "")
                    if r.layout == "single_line":
                        # One logical record per line, including multiline producer input.
                        flatten = lambda s: " ".join(s.splitlines()).strip()
                        body = " | ".join(filter(None,(flatten(title),flatten(message))))
                        rendered = " ".join(filter(None,(flatten(head),local_time if show_time else "",body)))
                    else:
                        body = (local_time + " " + message) if show_time else message
                        rendered = "\n".join(filter(None,(head,title,body)))
                    fmt=[prefix,show_time]
                    if r.target==PERSISTENT:fmt.append("persistent-title-v1")
                    return rendered, json.dumps([*fmt,r.layout])
                seq = self.db.execute("""INSERT INTO messages
                    (id,fingerprint,title,message,event_at,accepted_at,source,severity)
                    VALUES (?,?,?,?,?,?,?,?)""",
                    (message_id,fingerprint,title,message,event_at,accepted,source,severity)).lastrowid
                self.db.executemany("""INSERT INTO deliveries
                    (message_id,recipient,target,requires_internet,consolidate,max_length,rendered,format_key,offline_wait)
                    VALUES (?,?,?,?,?,?,?,?,?)""",
                    [(seq,r.key,r.target,r.requires_internet,r.requires_internet and r.consolidate,r.max_length,*render(r),
                      int(r.requires_internet and internet_online is False))
                     for r in selected.values()])
                if self.live_bytes()>self.storage_budget:
                    raise QueueCapacityError("Notification storage admission limit exceeded")
            self.record_count+=1
        return True

    def _note_offline(self, recipient):
        # One idempotent update; no rendered text or frozen payload changes.
        self.db.execute("""UPDATE deliveries SET offline_wait=1
            WHERE recipient=? AND sent=0 AND offline_wait=0
            AND (requires_internet=1 OR ?=1)""",
            (recipient.key, int(recipient.requires_internet)))

    def note_internet_offline(self, recipient):
        """Persist an observed OFF state for unfinished internet deliveries."""
        if recipient.enabled:
            with self.lock:
                self._note_offline(recipient)

    def _save_internet_state(self, state):
        self.db.execute("INSERT INTO internet_recovery(id,state) VALUES(1,?) ON CONFLICT(id) DO UPDATE SET state=excluded.state",
                        (json.dumps(state,ensure_ascii=False,separators=(",",":")),))

    def _system_message(self, code, data, observed_at):
        # Internal records have no deliveries. Their source is reserved metadata;
        # public events always use different ID namespaces.
        ident="system:"+uuid.uuid4().hex
        accepted=datetime.fromtimestamp(self.clock(),timezone.utc).isoformat()
        stamp=datetime.fromtimestamp(observed_at,timezone.utc).isoformat()
        payload=json.dumps(data,ensure_ascii=False,separators=(",",":"))
        fingerprint=hashlib.sha256((code+payload).encode()).hexdigest()
        self.db.execute("""INSERT INTO messages(id,fingerprint,title,message,event_at,accepted_at,source,severity)
            VALUES(?,?,?,?,?,?,?,?)""",(ident,fingerprint,code,payload,stamp,accepted,"dh_notify_system",None))

    def _finish_recovery(self, state, *, cancelled=False, interrupted=False):
        stats=state.get("recovery")
        if stats is None:return 0
        if not cancelled and not interrupted:
            if not state.get("online") or self.db.execute("SELECT 1 FROM deliveries WHERE sent=0 AND offline_wait=1 LIMIT 1").fetchone():
                return 0
        code="backlog_interrupted" if interrupted else "backlog_cancelled" if cancelled else "backlog_completed"
        self._system_message(code,stats,self.clock())
        state.pop("recovery",None)
        return 1

    def observe_internet(self, sensor, online, recipients=(), *, observed_at=None):
        if online is not True and online is not False:online=None
        with self.lock:
            prior=self.internet_state
            if prior.get("sensor")==sensor and (online is None or prior.get("online") is online):return
            if not prior and not sensor:return
            state=deepcopy(prior)
            observed_at=self.clock() if observed_at is None else observed_at
            inserted=0
            with self.transaction():
                if state.get("sensor")!=sensor:
                    inserted+=self._finish_recovery(state,interrupted=True)
                    state={"sensor":sensor}
                previous=state.get("online")
                if online is not None and sensor:state["online"]=online
                if sensor and online is False:
                    state["offline_at"]=observed_at
                    # Flag already waiting internet deliveries before recovery.
                    for recipient in recipients:
                        if recipient.enabled:self._note_offline(recipient)
                    self._system_message("internet_disconnected",{"sensor":sensor},observed_at)
                    inserted+=1
                elif sensor and online is True and previous is False:
                    row=self.db.execute("""SELECT count(DISTINCT message_id),count(*) FROM deliveries
                                            WHERE sent=0 AND offline_wait=1""").fetchone()
                    self._system_message("internet_restored",{"sensor":sensor,"seconds":max(0,int(observed_at-state.pop("offline_at",observed_at))),
                                         "messages":row[0],"deliveries":row[1]},observed_at)
                    inserted+=1
                    if row[1] and "recovery" not in state:
                        state["recovery"]={"confirmed":0,"consolidated":0,"batches":0,"recipients":{}}
                    inserted+=self._finish_recovery(state)
                # Initial ON is a baseline, not a fabricated recovery. Pending
                # flags from a previous version are not attributed to a new outage.
                self._save_internet_state(state)
            self.internet_state=state
            self.record_count+=inserted

    def pending(self):
        with self.lock:
            return [dict(r) for r in self.db.execute("""SELECT recipient, count(*) AS count
                FROM deliveries WHERE sent=0 GROUP BY recipient ORDER BY recipient""")]

    def message_status(self, ident):
        with self.lock:
            rows=self.db.execute("""SELECT d.recipient,d.sent,d.duplicate_possible
                FROM deliveries d JOIN messages m ON d.message_id=m.seq
                WHERE m.id=? ORDER BY d.seq""",(ident,)).fetchall()
            # A recipient batch may contain an older message; never label a
            # later test as sent until its own delivery is committed.
            return {"id":ident,"deliveries":[{"recipient":r["recipient"],
                "state":{0:"pending",1:"sent",2:"cancelled"}[r["sent"]],
                "duplicate_possible":bool(r["duplicate_possible"])} for r in rows]}

    def _pending_token(self):
        """Exact pending delivery identities/progress, without payload content."""
        digest = hashlib.sha256()
        count = 0
        for row in self.db.execute("""SELECT d.seq,m.id,m.accepted_at,d.recipient,d.offset
            FROM deliveries d JOIN messages m ON d.message_id=m.seq
            WHERE d.sent=0 ORDER BY d.seq"""):
            digest.update(json.dumps(tuple(row),ensure_ascii=False,separators=(",",":")).encode("utf-8"))
            digest.update(b"\n")
            count += 1
        for row in self.db.execute("SELECT id,state,attempts,duplicate_possible FROM batches ORDER BY id"):
            digest.update(json.dumps(tuple(row),separators=(",",":")).encode("utf-8"))
            digest.update(b"\n")
        return count, digest.hexdigest()

    def pending_confirmation(self):
        with self.lock:
            revision = self.db.total_changes
            if self._confirmation_cache is None or self._confirmation_cache[0] != revision:
                self._confirmation_cache = (revision,self._pending_token())
            count, token = self._confirmation_cache[1]
            return {"count":count,"token":token}

    def clear_pending(self, *, count, token):
        """Explicit cancellation, never deletion of an in-flight HA action."""
        with self.lock:
            state=deepcopy(self.internet_state)
            inserted=0
            with self.transaction():
                if type(count) is not int or count <= 0 or (count,token) != self._pending_token():
                    raise NotificationError("Queue changed; refresh and confirm again")
                if self.db.execute("SELECT 1 FROM batches WHERE state='sending'").fetchone():
                    raise NotificationError("Delivery in progress; try again")
                # Preserve evidence of possible external side effects in frozen
                # unknown batches. Cancellation cannot retract delivered fragments.
                for row in self.db.execute("SELECT parts FROM batches WHERE duplicate_possible=1"):
                    for seq,_,_ in json.loads(row["parts"]):
                        self.db.execute("UPDATE deliveries SET duplicate_possible=1 WHERE seq=? AND sent=0",(seq,))
                now = datetime.fromtimestamp(self.clock(),timezone.utc).isoformat()
                self.db.execute("UPDATE deliveries SET sent=2,sent_at=? WHERE sent=0",(now,))
                self.db.execute("DELETE FROM batches")

                inserted=self._finish_recovery(state,cancelled=True)
                if inserted:self._save_internet_state(state)
            if inserted:self.internet_state=state
            self.record_count+=inserted
            return count

    def prune_history(self, max_records=DEFAULT_HISTORY_RECORDS, retention_days=DEFAULT_HISTORY_DAYS, *, check_age=True, guard=None, live_limit=None):
        """Bound terminal history; pending, sending and uncertain deliveries survive."""
        if type(max_records) is not int or not 0<=max_records<=MAX_HISTORY_RECORDS:
            raise NotificationError("Invalid history record limit")
        if type(retention_days) is not int or not 0<=retention_days<=MAX_HISTORY_DAYS:
            raise NotificationError("Invalid history retention")
        if not max_records and not retention_days:
            raise NotificationError("At least one history limit must be enabled")
        max_records=max_records or MAX_HISTORY_RECORDS
        cutoff=datetime.fromtimestamp(self.clock()-retention_days*86400,timezone.utc).isoformat()
        count=0
        # Optional caller-owned policy guard linearizes each destructive batch
        # against settings changes without holding the runtime lock across
        # the whole maintenance pass. Acquire it before the queue lock.
        guard=guard or (lambda:nullcontext(True))
        # Each batch commits independently to bound lock time and WAL growth.
        for age in (True,False):
            if age and (not check_age or not retention_days):
                continue
            while True:
                with guard() as current, self.lock:
                    if not current:return count
                    excess=max(0,self.record_count-max_records)
                    byte_pressure=live_limit is not None and self.live_bytes()>live_limit
                    if not age and not excess and not byte_pressure:
                        break
                    limit=PRUNE_BATCH if age else min(max(excess,32 if byte_pressure else 0),PRUNE_BATCH)
                    condition=" AND (d.sent=0 OR d.sent_at IS NULL"+(" OR d.sent_at>?" if age else "")+")"
                    args=(cutoff,cutoff,limit) if age else (limit,)
                    with self.transaction():
                        self.db.execute("""CREATE TEMP TABLE IF NOT EXISTS expired_messages
                            (seq INTEGER PRIMARY KEY)""")
                        self.db.execute("DELETE FROM expired_messages")
                        self.db.execute("""INSERT INTO expired_messages SELECT m.seq FROM messages m
                            WHERE ((m.id LIKE 'system:%' AND m.source='dh_notify_system'"""+
                            (" AND m.accepted_at<=?" if age else "")+""")
                            OR (EXISTS (SELECT 1 FROM deliveries d WHERE d.message_id=m.seq)
                            AND NOT EXISTS (SELECT 1 FROM deliveries d WHERE d.message_id=m.seq"""+condition+
                            "))) ORDER BY m.seq LIMIT ?",args)
                        self.db.execute("DELETE FROM deliveries WHERE message_id IN (SELECT seq FROM expired_messages)")
                        removed=self.db.execute("DELETE FROM messages WHERE seq IN (SELECT seq FROM expired_messages)").rowcount
                        self.db.execute("DELETE FROM expired_messages")
                    self.record_count-=removed
                    count+=removed
                if removed<limit:
                    break
        if check_age:
            with guard() as current:
                if not current:return count
                with self.transaction():
                    self.db.execute("""DELETE FROM channel_progress WHERE NOT EXISTS
                    (SELECT 1 FROM deliveries d WHERE d.recipient=channel_progress.recipient AND d.sent=0)
                    AND next_at<=?""",(self.clock(),))
        return count

    def vacuum(self):
        """Explicit native SQLite compaction, serialized with queue mutations."""
        with self.lock:
            if self.db.execute("SELECT 1 FROM batches WHERE state='sending' LIMIT 1").fetchone():
                raise NotificationError("Delivery in progress; retry VACUUM later")
            before=history_stats(self.db,self.path)
            # SQLite VACUUM can require up to twice the database size in free disk.
            if shutil.disk_usage(self.path.parent).free<2*before["database_bytes"]+1024*1024:
                raise NotificationError("Not enough free disk space for VACUUM")
            if self.db.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone()[0]:
                raise NotificationError("Database is busy; retry VACUUM later")
            self.db.execute("VACUUM")
            # A concurrent read-only Viewer may delay physical WAL truncation.
            busy=bool(self.db.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone()[0])
            after=history_stats(self.db,self.path)
            return {"before_bytes":before["database_bytes"],"after_bytes":after["database_bytes"],"checkpoint_busy":busy}

    def status(self, recipient):
        with self.lock:
            row = self.db.execute("""SELECT state,attempts,next_at,duplicate_possible,reason
                FROM batches WHERE recipient=?""",(recipient,)).fetchone()
            return dict(row) if row else None

    def waiting_reason(self, recipient, *, ha_ready, internet_online):
        """Explicit diagnostic projection; never includes content or target names."""
        recipient.validate()
        with self.lock:
            head=self.db.execute("""SELECT target,requires_internet FROM deliveries
                WHERE recipient=? AND sent=0 ORDER BY seq LIMIT 1""",(recipient.key,)).fetchone()
            if not head:
                return None
            if not recipient.enabled:
                return "recipient_disabled"
            if ha_ready is not True:
                return "ha_unavailable"
            if (head["requires_internet"] or recipient.requires_internet) and internet_online is not True:
                return "internet_offline" if internet_online is False else "internet_unknown"
            batch=self.db.execute("SELECT state,payload,next_at FROM batches WHERE recipient=?",
                                  (recipient.key,)).fetchone()
            if batch:
                if units(batch["payload"])>recipient.max_length:
                    return "frozen_batch_exceeds_limit"
                if batch["state"] in ("sending","blocked"):
                    return batch["state"]
                if batch["next_at"]>self.clock():
                    return batch["state"]
            due=self.next_due(recipient.key)
            return "rate_limit" if due is not None and due>self.clock() else "ready"

    def _reserve_interval(self, recipient, now):
        # Count each outbound attempt, including retries and split fragments.
        # Reserve atomically with the batch claim, including across restarts.
        interval = 60 / recipient.messages_per_minute if recipient.messages_per_minute else 0
        self.db.execute("""INSERT INTO channel_progress(recipient,next_at) VALUES (?,?)
            ON CONFLICT(recipient) DO UPDATE SET next_at=excluded.next_at""",
            (recipient.key,now+interval))

    def _persistent_fields(self, head, parts, payload):
        """Project only new immutable snapshots into native HA fields.

        Old snapshots/frozen retries, consolidated batches and fragments which
        cannot contain the complete title and some body retain their exact text.
        """
        if head["target"]!=PERSISTENT or len(parts)!=1 or parts[0][1]!=0:
            return "",None
        fmt=json.loads(head["format_key"])
        if len(fmt)!=4 or fmt[2]!="persistent-title-v1":
            return "",None
        prefix,show_time,_,layout=fmt
        title=self.db.execute("SELECT title FROM messages WHERE seq=?",(head["message_id"],)).fetchone()[0]
        if not title:return "",None
        home="["+prefix+"]" if prefix else ""
        marker=OFFLINE_MARKER if payload==OFFLINE_MARKER+head["rendered"][:parts[0][2]] else ""
        text=payload[len(marker):]
        if layout=="single_line":
            flatten=lambda v:" ".join(v.splitlines()).strip()
            title=flatten(title)
            start=len(flatten(home))+1 if home else 0
            if show_time:start+=18 # dd/mm/yy hh:mm:ss followed by space
            sep=" | "
        else:
            start=len(home)+1 if home else 0
            sep="\n"
        expected=title+sep
        if not title or not text[start:].startswith(expected):return "",None
        body=text[:start]+text[start+len(expected):]
        if not body.strip():return "",None
        return title,marker+body

    def claim(self, recipient, *, ha_ready, internet_online, language="en"):
        """Durably claim at most one batch. The immutable recipient key is the identity.

        Unknown internet is fail-closed for internet-dependent channels only.
        A recipient cannot be re-targeted by changing its configuration.
        """
        recipient.validate()
        if ha_ready is not True or not recipient.enabled:
            return None
        now = self.reconcile_clock()
        with self.transaction():
            head = self.db.execute("""SELECT * FROM deliveries WHERE recipient=?
                AND sent=0 ORDER BY seq LIMIT 1""",(recipient.key,)).fetchone()
            if not head:
                return None
            if (head["requires_internet"] or recipient.requires_internet) and internet_online is not True:
                if internet_online is False:
                    self._note_offline(recipient)
                return None
            progress = self.db.execute("SELECT next_at FROM channel_progress WHERE recipient=?",
                                       (recipient.key,)).fetchone()
            if progress and progress["next_at"] > now:
                return None
            batch = self.db.execute("SELECT * FROM batches WHERE recipient=?",
                                    (recipient.key,)).fetchone()
            if batch:
                if batch["state"] in ("sending","blocked") or batch["next_at"] > now:
                    return None
                # A previously frozen payload must never bypass a lowered limit.
                if units(batch["payload"]) > recipient.max_length:
                    return None
                self.db.execute("""UPDATE batches SET state='sending',attempts=attempts+1
                    WHERE id=?""",(batch["id"],))
                self._reserve_interval(recipient,now)
                return Batch(batch["id"],recipient.key,batch["target"],batch["payload"],
                             batch["attempts"]+1,bool(batch["duplicate_possible"]),
                             bool(head["requires_internet"] or recipient.requires_internet),
                             *self._persistent_fields(head,json.loads(batch["parts"]),batch["payload"]))
            limit = min(head["max_length"], recipient.max_length)
            # Marker belongs to the outgoing batch, not the original event.
            # A deliberately tiny length limit may leave no room for it.
            marker = OFFLINE_MARKER if (
                head["offline_wait"] and take(head["rendered"][head["offset"]:], limit-units(OFFLINE_MARKER))
            ) else ""
            heading=CONSOLIDATED.get(language,CONSOLIDATED["en"])+("\n" if json.loads(head["format_key"])[-1]=="single_line" else SEPARATOR)
            # A consolidated header must fit together with every included original.
            # If it cannot, fall back to individual batches without losing content.
            pieces, parts, used = [], [], units(marker)
            rows = self.db.execute("""SELECT * FROM deliveries WHERE recipient=? AND sent=0
                ORDER BY seq""",(recipient.key,))
            for row in rows:
                if (row["target"],row["requires_internet"],row["consolidate"],row["max_length"],row["format_key"],row["offline_wait"]) != (
                        head["target"],head["requires_internet"],head["consolidate"],head["max_length"],head["format_key"],head["offline_wait"]):
                    break
                remaining = row["rendered"][row["offset"]:]
                # Existing v2 frozen/queued payloads and old format keys are immutable.
                separator = ("\n" if json.loads(head["format_key"])[-1]=="single_line" else SEPARATOR) if pieces else ""
                room = limit-used-units(separator)-(units(heading) if len(pieces)==1 else 0)
                if pieces and (not head["offline_wait"]
                               or not head["requires_internet"] or not recipient.requires_internet
                               or not head["consolidate"] or not recipient.consolidate
                               or units(remaining)>room or row["offset"]):
                    break
                piece = take(remaining, room)
                if not piece:
                    break
                if len(pieces)==1:
                    used+=units(heading)
                pieces.append(separator+piece)
                used += units(separator+piece)
                end = row["offset"]+len(piece)
                parts.append([row["seq"],row["offset"],end])
                if end < len(row["rendered"]):
                    break
            if not parts:
                raise NotificationError("Unable to form bounded batch")
            payload=marker+(heading if len(parts)>1 else "")+"".join(pieces)
            ident=uuid.uuid4().hex
            self.db.execute("""INSERT INTO batches
                (id,recipient,target,payload,parts,state,attempts)
                VALUES (?,?,?,?,?,'sending',1)""",
                (ident,recipient.key,head["target"],payload,json.dumps(parts)))
            self._reserve_interval(recipient,now)
            return Batch(ident,recipient.key,head["target"],payload,1,False,
                         bool(head["requires_internet"] or recipient.requires_internet),
                         *self._persistent_fields(head,parts,payload))

    def _inflight(self, batch):
        row = self.db.execute("SELECT * FROM batches WHERE id=?", (batch.id,)).fetchone()
        if (not row or row["state"] != "sending" or row["attempts"] != batch.attempts
                or row["recipient"] != batch.recipient or row["target"] != batch.target
                or row["payload"] != batch.text):
            raise NotificationError("Stale batch completion")
        return row

    def complete(self, batch):
        with self.lock:
            state=self.internet_state
            active=state.get("recovery") is not None
            inserted=0
            with self.transaction():
                row=self._inflight(batch)
                parts=json.loads(row["parts"])
                confirmed=0
                tracked=False
                for seq,start,end in parts:
                    changed=self.db.execute("""UPDATE deliveries SET offset=?,
                        sent=(?=length(rendered)),
                        sent_at=CASE WHEN ?=length(rendered) THEN ? ELSE NULL END,
                        duplicate_possible=(duplicate_possible OR ?)
                        WHERE seq=? AND offset=? AND sent=0 RETURNING sent,offline_wait""",
                        (end,end,end,datetime.fromtimestamp(self.clock(),timezone.utc).isoformat(),
                         row["duplicate_possible"],seq,start)).fetchone()
                    if changed is None:
                        raise NotificationError("Inconsistent batch progress")
                    if active and changed["offline_wait"]:
                        tracked=True
                        confirmed+=changed["sent"]
                self.db.execute("DELETE FROM batches WHERE id=?",(batch.id,))
                if tracked:
                    state=deepcopy(state)
                    stats=state["recovery"]
                    recipient=stats["recipients"].setdefault(batch.target,{"confirmed":0,"consolidated":0,"batches":0})
                    for item in (stats,recipient):
                        item["confirmed"]+=confirmed
                        if row["duplicate_possible"]:
                            item["uncertain_batches"]=item.get("uncertain_batches",0)+1
                        item["consolidated"]+=int(len(parts)>1)
                        item["batches"]+=1
                    inserted=self._finish_recovery(state)
                    self._save_internet_state(state)
            if tracked:self.internet_state=state
            self.record_count+=inserted
            return bool(inserted)

    def fail(self, batch, *, outcome="retry"):
        """No raw transport errors or notification content in diagnostic reason."""
        if outcome not in ("retry","unknown","blocked"):
            raise NotificationError("Invalid outcome")
        self.reconcile_clock()
        with self.transaction():
            row=self._inflight(batch)
            delay=RETRY_DELAYS[min(row["attempts"]-1,len(RETRY_DELAYS)-1)]
            self.db.execute("""UPDATE batches SET state=?,next_at=?,reason=?,
                duplicate_possible=(duplicate_possible OR ?) WHERE id=?""",
                (outcome,self.clock()+delay,outcome,int(outcome=="unknown"),batch.id))

    def next_due(self, recipient):
        """Earliest timer deadline; caller must also check external dependencies."""
        with self.lock:
            head=self.db.execute("SELECT 1 FROM deliveries WHERE recipient=? AND sent=0",
                                 (recipient,)).fetchone()
            if not head:
                return None
            batch=self.db.execute("SELECT state,next_at FROM batches WHERE recipient=?",
                                  (recipient,)).fetchone()
            if batch and batch["state"] in ("sending","blocked"):
                return None
            row=self.db.execute("SELECT next_at FROM channel_progress WHERE recipient=?",
                                (recipient,)).fetchone()
            return max(row["next_at"] if row else 0, batch["next_at"] if batch else 0)

    def retry_blocked(self, recipient):
        with self.transaction():
            return bool(self.db.execute("""UPDATE batches SET state='retry',next_at=?,
                reason='manual_retry' WHERE recipient=? AND state='blocked'""",
                (self.clock(),recipient)).rowcount)

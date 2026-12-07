"""Product-owned, read-only projection of the existing notification history."""
from contextlib import contextmanager
from datetime import datetime
import hashlib
import json
from pathlib import Path
import re
import sqlite3
import time
from zoneinfo import ZoneInfo

from dh_lib_journal.viewer import ViewerUnavailable, ViewerTooLarge

LABELS = {
    "en": {"title":"MESSAGES","group":"Notification group","default_group":"Default group","recipient":"Recipient","delivery":"Delivery",
           "sent":"Sent (HA action confirmed)","pending":"Pending","cancelled":"Cancelled",
           "retry":"Retry pending","unknown":"Outcome unknown","blocked":"Blocked","sending":"Sending",
           "error":"Errors / uncertain","duplicate":"Duplicate possible","more":"Open details for all recipients","rate_limit":"Pending · rate limit","summary":"Status","rate_summary":"Rate limit"},
    "ru": {"title":"СООБЩЕНИЯ","group":"Группа уведомлений","default_group":"Группа по умолчанию","recipient":"Получатель","delivery":"Доставка",
           "sent":"Отправлено (действие HA подтверждено)","pending":"В очереди","cancelled":"Отменено",
           "retry":"Повторная попытка","unknown":"Результат неизвестен","blocked":"Заблокировано","sending":"Отправляется",
           "error":"Ошибки / неопределённость","duplicate":"Возможен дубль","more":"Все получатели в подробностях","rate_limit":"В очереди · ограничение скорости","summary":"Статус","rate_summary":"Ограничение скорости"}
}
IDENT = re.compile(r"([1-9][0-9]{0,18})\.([0-9a-f]{64})\Z")
FIELDS = "seq,id,fingerprint,accepted_at,event_at,source"
PREVIEW = """substr(title,1,8192) AS title,
    CASE WHEN id LIKE 'system:%' AND source='dh_notify_system' THEN json_remove(message,'$.recipients')
         ELSE substr(message,1,8192) END AS message,
    length(title) AS title_len,length(message) AS message_len"""
MAX_DELIVERIES = 10000

def digest(value):
    return hashlib.sha256(json.dumps(value,ensure_ascii=False,separators=(",",":")).encode()).hexdigest()

def identity(row):
    return str(row["seq"])+"."+digest([row["id"],row["accepted_at"],row["fingerprint"]])

def seq_of(value):
    match=IDENT.fullmatch(value or "")
    if not match or int(match[1])>=2**63:
        raise ValueError("Invalid history identity")
    return int(match[1])

def local_time(row,zone):
    return datetime.fromisoformat(row["event_at"] or row["accepted_at"]).astimezone(ZoneInfo(zone)).strftime("%d/%m/%y %H:%M:%S")

def encoded(value):
    return len(json.dumps(value,ensure_ascii=False,separators=(",",":")).encode())

def is_system(row):
    return row["id"].startswith("system:") and row["source"]=="dh_notify_system"

SYSTEM_LABELS={
    "en":{"internet_disconnected":"Internet disconnected","internet_restored":"Internet restored",
          "backlog_completed":"Queued messages delivered","backlog_cancelled":"Queued message delivery cancelled",
          "backlog_interrupted":"Queued message tracking interrupted","accumulate":"Internet-dependent messages will accumulate in the queue.",
          "downtime":"Observed downtime","messages":"Queued original messages","deliveries":"Queued recipient deliveries",
          "confirmed":"Confirmed recipient deliveries","consolidated":"Consolidated messages confirmed by HA",
          "batches":"Confirmed outgoing batches","uncertain":"Batches with possible duplicates","sensor":"Internet sensor",
          "remaining":"Remaining outage deliveries","system":"System event","zero":"No queued outage messages.",
          "resume":"Queued messages resume delivery when recipients are available."},
    "ru":{"internet_disconnected":"Интернет недоступен","internet_restored":"Интернет восстановлен",
          "backlog_completed":"Отправка накопленной очереди завершена","backlog_cancelled":"Отправка накопленной очереди отменена",
          "backlog_interrupted":"Учёт восстановления прерван","accumulate":"Сообщения, требующие интернет, накапливаются в очереди.",
          "downtime":"Наблюдаемая длительность сбоя","messages":"Исходных сообщений в очереди","deliveries":"Доставок получателям в очереди",
          "confirmed":"Подтверждённых доставок получателям","consolidated":"Консолидированных сообщений подтверждено HA",
          "batches":"Подтверждённых исходящих пакетов","uncertain":"Пакетов с возможными дублями","sensor":"Сенсор интернета",
          "remaining":"Осталось доставок после сбоя","system":"Системное событие","zero":"Нет накопленных сообщений.",
          "resume":"Отправка накопленных сообщений возобновляется при доступности получателей."}
}

def system_projection(row,lang):
    t=SYSTEM_LABELS[lang]
    code=row["title"]
    data=json.loads(row["message"])
    title=t[code]
    fields={}
    detail=[]
    if code=="internet_disconnected":
        body=t["accumulate"]
        status="problem"
    elif code=="internet_restored":
        seconds=data["seconds"]
        hours,rem=divmod(seconds,3600);minutes,seconds=divmod(rem,60)
        duration=f"{hours:02d}:{minutes:02d}:{seconds:02d}"
        body="\n".join((t["downtime"]+": "+duration,t["messages"]+": "+str(data["messages"]),
                        t["deliveries"]+": "+str(data["deliveries"]),t["resume"] if data["deliveries"] else t["zero"]))
        status="sent"
    else:
        body="\n".join((t["confirmed"]+": "+str(data["confirmed"]),t["consolidated"]+": "+str(data["consolidated"]),
                        t["batches"]+": "+str(data["batches"])))
        if code=="backlog_completed":body+="\n"+t["remaining"]+": 0"
        if data.get("uncertain_batches"):body+="\n"+t["uncertain"]+": "+str(data["uncertain_batches"])
        status="sent" if code=="backlog_completed" else "cancelled" if code=="backlog_cancelled" else "unknown"
        for target,stats in data.get("recipients",{}).items():
            value="; ".join((t["confirmed"]+": "+str(stats["confirmed"]),t["consolidated"]+": "+str(stats["consolidated"]),t["batches"]+": "+str(stats["batches"])))
            if stats.get("uncertain_batches"):value+="; "+t["uncertain"]+": "+str(stats["uncertain_batches"])
            detail.append({"label":target,"value":value,"tone":"warning" if stats.get("uncertain_batches") else "success"})
    if data.get("sensor"):
        detail.append({"label":t["sensor"],"value":data["sensor"],"tone":"neutral"})
    fields["summary"]=t["system"]
    if len(detail)>128 or any(len(r["label"])>256 for r in detail):
        fields["delivery"]="\n".join(r["label"]+": "+r["value"] for r in detail)
        detail=[]
    return title,body,status,fields,detail

def delivery_status(deliveries):
    states=[d[2] for d in deliveries]
    if not states:return "unknown"
    if "blocked" in states:return "problem"
    if "unknown" in states:return "unknown"
    if "sending" in states:return "sending"
    if any(s in ("pending","rate_limit","retry") for s in states):return "queued"
    if all(s=="sent" for s in states):return "sent"
    if all(s=="cancelled" for s in states):return "cancelled"
    return "unknown"


class NotificationViewer:
    def __init__(self, manager, *, clock=time.time):
        self.manager=manager
        self.clock=clock
        self.path=Path(manager.directory)/"notifications.sqlite3"

    @contextmanager
    def read(self):
        # No NotificationQueue constructor, recovery, migration, owner lock or worker.
        # SQLite handles WAL snapshots natively; never use immutable=1 on a live DB.
        db=None
        try:
            if not self.path.is_file():
                raise ViewerUnavailable()
            db=sqlite3.connect(self.path.resolve().as_uri()+"?mode=ro",uri=True,timeout=0.25)
            db.row_factory=sqlite3.Row
            db.execute("PRAGMA query_only=ON")
            db.execute("BEGIN")
            if db.execute("PRAGMA user_version").fetchone()[0] not in (1,2,3,4):
                raise ViewerUnavailable()
            db.create_function("fold",1,lambda s:s.casefold() if s else "",deterministic=True)
            yield db
        except (sqlite3.Error,OSError):
            raise ViewerUnavailable() from None
        finally:
            if db is not None:
                db.close()

    def describe(self,lang):
        t=LABELS[lang]
        # Current configured destinations plus a bounded recent history sample.
        # Older removed destinations remain searchable by original target.
        recipients={r["key"]:r["target"] for r in self.manager.config["recipients"]}
        try:
            with self.read() as db:
                for r in db.execute("""SELECT d.recipient,d.target FROM
                    (SELECT seq FROM messages ORDER BY seq DESC LIMIT 50) m
                    JOIN deliveries d ON d.message_id=m.seq LIMIT 256"""):
                    recipients.setdefault(r["recipient"],r["target"])
        except ViewerUnavailable:
            pass
        return {"title":t["title"],"layout":"compact","wrap_messages":True,"structured_details":True,"status_columns":True,"summary_field":"summary","fields":[{"key":k,"label":t[k]} for k in ("group","delivery","summary")],
                "filters":[{"key":"recipient","label":t["recipient"],"options":[
                    {"value":key,"label":target[:256]} for key,target in list(recipients.items())[:256]]},
                    {"key":"state","label":t["delivery"],"options":[
                    {"value":k,"label":t[k]} for k in ("sent","pending","error","cancelled")]}]}

    def rows(self,db,*,before=None,ids=None,limit=50,search=""):
        where,args="",[]
        if ids is not None:
            if not ids:return []
            where=" WHERE seq IN ("+",".join("?" for _ in ids)+")"
            args=[seq_of(i) for i in ids]
        elif before is not None:
            where=" WHERE seq<?";args=[before]
        # Read full content only inside the bounded candidate search, never materialize
        # large bodies in page responses. Preview uses SQLite substr.
        match="1"
        prefix=[]
        if search:
            match="(instr(fold(title),?)>0 OR instr(fold(message),?)>0)"
            prefix=[search.casefold()]*2
        data=db.execute("SELECT "+FIELDS+","+PREVIEW+","+match+" AS matches FROM messages"+where+
                        " ORDER BY seq DESC LIMIT ?",[*prefix,*args,limit]).fetchall()
        if ids is not None:
            allowed=set(ids)
            data=[r for r in data if identity(r) in allowed]
        return data

    def deliveries(self,db,rows):
        if not rows:return {}
        marks=",".join("?" for _ in rows)
        # Indexed by message_id, then lookup a possible batch by unique recipient.
        # Read parts once per active batch; exact delivery seq membership is required.
        sql="""SELECT d.seq,d.message_id,d.recipient,d.target,d.sent,d.sent_at,
                 d.duplicate_possible,d.offset,b.id AS batch_id,b.parts,b.state,b.attempts,
                 b.duplicate_possible AS batch_duplicate,p.next_at AS cooldown
                 FROM deliveries d LEFT JOIN batches b ON b.recipient=d.recipient
                 LEFT JOIN channel_progress p ON p.recipient=d.recipient
                 WHERE d.message_id IN ("""+marks+") ORDER BY d.message_id,d.seq LIMIT ?"
        result={r["seq"]:[] for r in rows};parts={}
        config=self.manager.config
        enabled={(r["key"],r["target"]) for r in config["recipients"] if r["enabled"]} if config["enabled"] else set()
        now=self.clock()
        for n,d in enumerate(db.execute(sql,[*(r["seq"] for r in rows),MAX_DELIVERIES+1])):
            if n>=MAX_DELIVERIES:raise ViewerTooLarge()
            state={0:"pending",1:"sent",2:"cancelled"}[d["sent"]]
            duplicate=bool(d["duplicate_possible"])
            if state=="pending" and d["batch_id"]:
                bid=d["batch_id"]
                if bid not in parts:parts[bid]={p[0] for p in json.loads(d["parts"])}
                if d["seq"] in parts[bid]:
                    state=d["state"]
                    duplicate=duplicate or bool(d["batch_duplicate"])
            # Display the observed cooldown, not a claim that other gates are ready.
            if state=="pending" and d["cooldown"] is not None and d["cooldown"]>now and (d["recipient"],d["target"]) in enabled:
                state="rate_limit"
            result[d["message_id"]].append((d["recipient"],d["target"],state,duplicate,d["sent_at"],d["offset"]))
        return result

    def matches(self,row,deliveries,query):
        f=dict(query.filters)
        if is_system(row):
            if f:return False
            title,body,_,_,_=system_projection(row,query.lang)
            return not query.search or query.search.casefold() in (title+"\n"+body).casefold()
        found=bool(row["matches"]) or any(query.search.casefold() in d[1].casefold() for d in deliveries)
        if not found:return False
        chosen=[d for d in deliveries if not f.get("recipient") or d[0]==f["recipient"]]
        if not chosen:return False
        state=f.get("state")
        if state=="pending":return any(d[2] in ("pending","sending","retry","unknown","blocked","rate_limit") for d in chosen)
        if state=="error":return any(d[2] in ("retry","unknown","blocked") for d in chosen)
        return not state or any(d[2]==state for d in chosen)

    def fields(self,deliveries,lang,*,preview=False):
        t=LABELS[lang]
        lines=[];size=0
        for _,target,state,duplicate,_,_ in deliveries:
            line=target+" — "+t[state]+(" · "+t["duplicate"] if duplicate else "")
            if preview and size+len(line)>1500:
                lines.append("… "+t["more"]);break
            lines.append(line);size+=len(line)+1
        states=[d[2] for d in deliveries]
        limited=states.count("rate_limit")
        pending=sum(s in ("pending","sending","retry","unknown","blocked","rate_limit") for s in states)
        summary=(t["rate_summary"]+" · "+str(limited)) if limited else (
            t["error"] if any(s in ("retry","unknown","blocked") for s in states) else
            t["pending"]+" · "+str(pending) if pending else
            t["sent"] if states and all(s=="sent" for s in states) else t["cancelled"] if states and all(s=="cancelled" for s in states) else
            str(states.count("sent"))+"/"+str(len(states)))
        if any(d[3] for d in deliveries):summary+=" · "+t["duplicate"]
        return {"group":t["default_group"],"delivery":"\n".join(lines),"summary":summary}

    def latest(self,db,query):
        rows=self.rows(db,limit=query.limit)
        ds=self.deliveries(db,rows)
        return digest([(identity(r),ds[r["seq"]]) for r in rows])

    def page(self,query,*,max_bytes):
        with self.read() as db:
            before=None
            if query.cursor:
                before=seq_of(query.cursor)
                anchor=db.execute("SELECT "+FIELDS+" FROM messages WHERE seq=?",(before,)).fetchone()
                if not anchor or identity(anchor)!=query.cursor:
                    return {"rows":[],"candidate_ids":[],"has_more":False,"next_cursor":None,
                            "rebase":True,"latest_revision":self.latest(db,query)}
            rows=self.rows(db,before=before,ids=query.refresh_ids or None,limit=query.limit,search=query.search)
            if query.refresh_ids and not rows:
                return {"rows":[],"candidate_ids":[],"has_more":False,"next_cursor":None,
                        "rebase":True,"latest_revision":self.latest(db,query)}
            ds=self.deliveries(db,rows)
            result=[];candidates=[];size=0;last=None
            # Leave generous headroom for config and JSON wrapper.
            for r in rows:
                i=identity(r);deliveries=ds[r["seq"]]
                item=None
                if self.matches(r,deliveries,query):
                    system=is_system(r)
                    if system:
                        title,preview,status,fields,_=system_projection(r,query.lang)
                    else:
                        title,preview,status,fields=r["title"],r["message"],delivery_status(deliveries),self.fields(deliveries,query.lang,preview=True)
                    item={"id":i,"timestamp":local_time(r,query.timezone),
                          "title":title,"preview":preview,"status":status,
                          "preview_truncated":False if system else r["title_len"]>8192 or r["message_len"]>8192,
                          "fields":fields,
                          "revision":digest([i,deliveries,query.timezone,query.lang])}
                    if size+encoded(item)>max_bytes-128*1024:
                        if not candidates:raise ViewerTooLarge()
                        break
                    result.append(item);size+=encoded(item)+1
                candidates.append(i);last=r
            more=bool(last and db.execute("SELECT 1 FROM messages WHERE seq<? LIMIT 1",(last["seq"],)).fetchone())
            # Refresh exact old candidate window; stable IDs include reused seq discriminator.
            latest=self.latest(db,query) if query.cursor else digest([(identity(r),ds[r["seq"]]) for r in rows])
            return {"rows":result[::-1],"candidate_ids":candidates,"has_more":more,
                    "next_cursor":identity(last) if more else None,"latest_revision":latest}

    def detail(self,record_id,query,*,max_bytes):
        with self.read() as db:
            r=db.execute("SELECT "+FIELDS+",title,message FROM messages WHERE seq=?",(seq_of(record_id),)).fetchone()
            if not r or identity(r)!=record_id:return None
            if is_system(r):
                title,body,_,fields,detail=system_projection(r,query.lang)
                value={"id":record_id,"title":title,"text":body,"fields":fields,"detail_rows":detail}
                if encoded(value)>max_bytes:raise ViewerTooLarge()
                return value
            ds=self.deliveries(db,[r])[r["seq"]]
            fields=self.fields(ds,query.lang)
            if len(fields["delivery"])>262144:raise ViewerTooLarge()
            t=LABELS[query.lang]
            tones={"sent":"success","pending":"warning","rate_limit":"warning","retry":"warning",
                   "unknown":"warning","blocked":"error","sending":"info","cancelled":"neutral"}
            detail_rows=[{"label":target,"value":t[state]+(" · "+t["duplicate"] if duplicate else ""),
                          "tone":"warning" if duplicate and state=="sent" else tones[state]}
                         for _,target,state,duplicate,_,_ in ds]
            # Preserve complete delivery metadata if the bounded structured contract cannot fit.
            if len(detail_rows)<=128 and all(len(row["label"])<=256 for row in detail_rows):
                fields.pop("delivery")
            else:
                detail_rows=[]
            fields.pop("summary")
            value={"id":record_id,"title":r["title"],"text":r["message"],"fields":fields,"detail_rows":detail_rows}
            if encoded(value)>max_bytes:raise ViewerTooLarge()
            return value

    def export(self,query,*,max_bytes):
        # User-triggered filtered export only. Bounded chunks, one consistent read snapshot.
        out=[];size=0
        with self.read() as db:
            before=None
            while True:
                rows=self.rows(db,before=before,limit=50,search=query.search)
                if not rows:break
                ds=self.deliveries(db,rows)
                for r in rows:
                    deliveries=ds[r["seq"]]
                    if not self.matches(r,deliveries,query):continue
                    full=db.execute("SELECT title,message FROM messages WHERE seq=?",(r["seq"],)).fetchone()
                    if is_system(r):
                        system=dict(r);system["message"]=full["message"]
                        title,body,_,fields,detail=system_projection(system,query.lang)
                        text="\n".join((local_time(r,query.timezone),title,body,fields.get("delivery",""),
                                         *(x["label"]+": "+x["value"] for x in detail)))+"\n\n"
                    else:
                        text="\n".join((local_time(r,query.timezone),full["title"],full["message"],
                                        LABELS[query.lang]["default_group"],self.fields(deliveries,query.lang)["delivery"]))+"\n\n"
                    size+=len(text.encode())
                    if size>max_bytes:raise ViewerTooLarge()
                    out.append(text)
                before=rows[-1]["seq"]
        return "".join(reversed(out))

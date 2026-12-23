"""Single-process, owner-scoped transactional SQLite history and object storage."""

import json
import os
import sqlite3
from contextlib import contextmanager, closing
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from backend.history.errors import missing


def now():
    return datetime.now(timezone.utc).isoformat()


class PrivateStore:
    def __init__(self, path):
        self.path = Path(path)
        if not self.path.is_absolute() or not self.path.parent.is_dir():
            raise ValueError(
                "Configure an absolute database path in a private directory."
            )
        # POSIX creation mode is owner-only. Windows inherits the directory ACL.
        fd = os.open(self.path, os.O_CREAT | os.O_RDWR, 0o600)
        os.close(fd)
        with self.transaction() as db:
            version = db.execute("pragma user_version").fetchone()[0]
            if version == 0:
                sql = (
                    Path(__file__).resolve().parents[1]
                    / "history/migrations/001_private_history.sql"
                )
                db.executescript("begin immediate;\n" + sql.read_text() + "\ncommit;")
            elif version != 1:
                raise RuntimeError("Unsupported history schema.")
            for row in db.execute(
                "select id from screenings where status in ('queued','processing')"
            ).fetchall():
                self.finish(db, row["id"], None)

    @contextmanager
    def transaction(self):
        with closing(sqlite3.connect(self.path, timeout=10)) as db:
            db.row_factory = sqlite3.Row
            db.execute("pragma foreign_keys=on")
            db.execute("pragma secure_delete=on")
            with db:
                yield db

    @staticmethod
    def owned(db, owner, sid):
        row = db.execute(
            "select * from screenings where owner=? and id=?", (owner, sid)
        ).fetchone()
        if row is None:
            raise missing()
        return row

    def create(self, owner, lesion, context, version, retain, source):
        sid, created = str(uuid4()), now()
        with self.transaction() as db:
            db.execute("insert or ignore into profiles values (?)", (owner,))
            if lesion:
                if not db.execute(
                    "select 1 from lesions where owner=? and lesion_id=?",
                    (owner, lesion),
                ).fetchone():
                    raise missing()
            else:
                lesion = str(uuid4())
                db.execute("insert into lesions values (?,?)", (owner, lesion))
            db.execute(
                """insert into screenings(id,owner,lesion_id,created,context,version,status)
                          values(?,?,?,?,?,?,'queued')""",
                (sid, owner, lesion, created, json.dumps(context), version),
            )
            db.execute(
                "insert into consents values (?,?,?)", (sid, int(retain), created)
            )
            if retain and source:
                self.put(db, sid, "image", *source)
            self.event(db, sid, "validation", "completed")
            for stage in (
                "A0",
                "A1",
                "A2",
                "A3",
                "A4",
                "A5",
                "A6",
                "visuals",
                "persistence",
            ):
                self.event(db, sid, stage, "pending")
        return sid, created

    @staticmethod
    def put(db, sid, kind, media, metadata, content):
        db.execute(
            "insert into assets values (?,?,?,?,?)",
            (sid, kind, media, json.dumps(metadata), content),
        )

    @staticmethod
    def event(db, sid, stage, status, kind="stage"):
        seq = db.execute(
            "select coalesce(max(sequence),0)+1 from events where screening=?", (sid,)
        ).fetchone()[0]
        # Fraction of the ten defined stages resolved, including explicit skips.
        finished = db.execute(
            """select count(distinct json_extract(payload,'$.stage')) from events
            where screening=? and json_extract(payload,'$.status') in ('completed','skipped','warning')""",
            (sid,),
        ).fetchone()[0]
        if status in ("completed", "skipped", "warning") and kind == "stage":
            finished += 1
        payload = dict(
            event_id=str(seq),
            sequence=seq,
            screening_id=sid,
            type=kind,
            stage=stage,
            status=status,
            progress=min(100, finished * 10),
            message=f"{stage} {status}.",
            occurred_at=now(),
        )
        if kind in {"completed","failed"}:
            payload["data"] = {"result_url":f"/api/v2/screenings/{sid}"}
        db.execute("insert into events values (?,?,?)", (sid, seq, json.dumps(payload)))

    def finish(self, db, sid, result):
        status = "completed" if result is not None else "failed"
        db.execute(
            "update screenings set status=?, result=? where id=?",
            (status, json.dumps(result), sid),
        )
        self.event(db, sid, "screening", status, status)

    def read_asset(self, db, owner, sid, kind):
        self.owned(db, owner, sid)
        row = db.execute(
            "select * from assets where screening=? and kind=?", (sid, kind)
        ).fetchone()
        if row is None:
            raise missing()
        return row

    def delete(self, owner, sid):
        with self.transaction() as db:
            db.execute("begin immediate")
            row = self.owned(db, owner, sid)
            if row["status"] in ("processing", "queued"):
                from backend.history.errors import Problem

                raise Problem(409, "BUSY", "Wait for processing to finish.")
            db.execute("delete from screenings where id=? and owner=?", (sid, owner))
            db.execute(
                """delete from lesions where owner=? and lesion_id=? and not exists
                          (select 1 from screenings where owner=? and lesion_id=?)""",
                (owner, row["lesion_id"], owner, row["lesion_id"]),
            )

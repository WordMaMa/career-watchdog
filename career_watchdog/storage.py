"""管理本地数据、岗位去重和投递记录。"""

import hashlib
import json
import sqlite3
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path

from .matching import Profile, display_match
from .settings import Settings

SCHEMA = Path(__file__).with_name("schema.sql")


def now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def dump(value: object) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True)


def digest(value: object) -> str:
    return hashlib.sha256(dump(value).encode()).hexdigest()


def new_id() -> str:
    return uuid.uuid4().hex


class Store:
    def __init__(self, root: Path):
        self.path = root / "data/jobs.sqlite3"
        self.path.parent.mkdir(parents=True, exist_ok=True)
        marker = self.path.with_suffix(".initialized")
        if marker.exists() and not self.path.is_file():
            raise ValueError("数据库缺失，请恢复 data/jobs.sqlite3")
        with self.open() as db:
            db.execute("PRAGMA journal_mode=WAL")
            self._initialize(db)
            db.execute(
                "UPDATE runs SET status='partial',error='服务中断',finished=? WHERE status='running'",
                (now(),),
            )
            db.execute("UPDATE messages SET status='unknown' WHERE status='sending'")
        marker.touch()

    @staticmethod
    def _initialize(db: sqlite3.Connection) -> None:
        """一次性更新原有通知、来源上限和批次画像关联。"""
        version = db.execute("PRAGMA user_version").fetchone()[0]
        if version > 3:
            raise ValueError("数据库版本较新，请升级应用")
        schema = SCHEMA.read_text(encoding="utf8")
        before = after = ""
        if version == 1:
            before = """ALTER TABLE messages ADD COLUMN account_id TEXT NOT NULL DEFAULT 'legacy';
                DROP INDEX IF EXISTS items_message;
                DROP INDEX IF EXISTS message_status;
                ALTER TABLE message_items RENAME TO original_items;"""
            after = """INSERT INTO message_items(job_id,message_id,part,account_id)
                SELECT job_id,message_id,part,'legacy' FROM original_items;
                DROP TABLE original_items;"""
        if version in (1, 2):
            before += """DROP INDEX IF EXISTS active_profile;
                ALTER TABLE scopes ADD COLUMN job_limit INTEGER NOT NULL DEFAULT 50 CHECK(job_limit BETWEEN 1 AND 500);
                ALTER TABLE runs ADD COLUMN collected INTEGER DEFAULT 0;
                ALTER TABLE runs ADD COLUMN limited INTEGER DEFAULT 0;
                ALTER TABLE runs ADD COLUMN manual INTEGER DEFAULT 0;"""
            after += """INSERT INTO batch_profiles SELECT id, profile_id, profile_version
                FROM batches WHERE profile_id IS NOT NULL;"""
        db.executescript("BEGIN IMMEDIATE;\n" + before + schema + after + "COMMIT;")

    @contextmanager
    def open(self, write: bool = False) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(self.path, timeout=10)
        conn.row_factory = sqlite3.Row
        try:
            conn.execute("PRAGMA foreign_keys=ON")
            if write:
                conn.execute("BEGIN IMMEDIATE")
            with conn:
                yield conn
        finally:
            conn.close()

    def read(self, sql: str, args: tuple = ()) -> list[dict]:
        with self.open() as db:
            return [dict(x) for x in db.execute(sql, args)]

    def write(self, sql: str, args: tuple = ()) -> None:
        with self.open(True) as db:
            db.execute(sql, args)

    def register(
        self, key: str, company: str, host: str, url: str, label: str, rules: dict | None = None
    ) -> None:
        with self.open(True) as db:
            db.execute(
                "INSERT OR IGNORE INTO sites(site_key,company,host,builtin) VALUES(?,?,?,?)",
                (key, company, host, int(bool(rules))),
            )
            if not db.execute(
                "SELECT 1 FROM sites WHERE site_key=? AND host=? AND NOT blocked", (key, host)
            ).fetchone():
                if rules:
                    return
                raise ValueError("该网站已登记或已屏蔽")
            db.execute(
                "INSERT OR IGNORE INTO scopes(site_key,url,label) VALUES(?,?,?)", (key, url, label)
            )
            if rules:
                db.execute(
                    """INSERT OR IGNORE INTO adapter_versions VALUES(?,1,'verified',?,?,?,?,1)""",
                    (
                        key,
                        dump(rules),
                        digest(rules),
                        dump({"note": "内置模板，请先验证范围"}),
                        now(),
                    ),
                )

    def sites(self) -> list[dict]:
        rows = self.read("""SELECT s.*,c.*,v.version,v.rules,v.digest,r.pages,r.total,r.status,r.error,
            r.started,r.added,r.collected,r.limited,r.id AS run_id,(SELECT count(*) FROM sightings WHERE scope=c.id AND missed<2) AS count
            FROM sites s JOIN scopes c USING(site_key)
            LEFT JOIN adapter_versions v ON v.site_key=s.site_key AND v.active
            LEFT JOIN runs r ON r.id=(SELECT max(id) FROM runs WHERE scope=c.id) ORDER BY c.id""")
        for row in rows:
            row["rules"] = json.loads(row["rules"] or "{}")
        return rows

    def scope(self, scope: int) -> dict:
        row = next((s for s in self.sites() if s["id"] == scope), None)
        if not row:
            raise ValueError("范围不存在")
        return row

    def enabled(self, site: dict, preview: bool = False, manual: bool = False) -> bool:
        return bool(
            self.read(
                """SELECT 1 FROM sites JOIN scopes USING(site_key)
          WHERE id=? AND NOT blocked AND epoch=? AND (enabled OR ? OR (? AND paused_reason IS NULL))""",
                (site["id"], site["epoch"], preview, manual),
            )
        )

    def toggle(
        self, scope: int, blocked: bool | None, enabled: bool | None, job_limit: int | None = None
    ) -> None:
        site = self.scope(scope)
        key = site["site_key"]
        with self.open(True) as db:
            if job_limit is not None:
                if not 1 <= job_limit <= 500:
                    raise ValueError("每轮岗位数量应在 1 到 500 之间")
                db.execute("UPDATE scopes SET job_limit=? WHERE id=?", (job_limit, scope))
            if blocked is not None and bool(site["blocked"]) != blocked:
                db.execute(
                    "UPDATE sites SET blocked=?,epoch=epoch+1 WHERE site_key=?", (blocked, key)
                )
                db.execute(
                    "UPDATE scopes SET baseline=0,cursor=1,cycle=cycle+1 WHERE site_key=?", (key,)
                )
                if blocked:
                    jobs = [
                        r[0]
                        for r in db.execute(
                            "SELECT id FROM jobs WHERE site_key=? AND stage IN ('ready','queued','needs_detail','needs_match')",
                            (key,),
                        )
                    ]
                    self._cancel(db, jobs)
            if enabled is not None:
                if enabled and (not site["version"] or site["blocked"]):
                    raise ValueError("请先解除屏蔽并启用通过验证的版本")
                db.execute(
                    "UPDATE scopes SET enabled=?,paused_reason=NULL WHERE id=?", (enabled, scope)
                )

    @staticmethod
    def _cancel(db: sqlite3.Connection, jobs: list[int], erase: bool = False) -> None:
        db.execute("CREATE TEMP TABLE affected(id INTEGER PRIMARY KEY)")
        db.executemany("INSERT OR IGNORE INTO affected VALUES(?)", [(i,) for i in jobs])
        rows = db.execute("""SELECT DISTINCT m.id,m.status,m.account_id FROM messages m JOIN message_items i ON i.message_id=m.id
            JOIN affected a ON i.job_id=a.id""").fetchall()
        for mid, state, account_id in rows:
            if state in {"pending", "retry", "blocked", "review"}:
                db.execute("UPDATE messages SET status='cancelled',body='' WHERE id=?", (mid,))
                rest = db.execute(
                    """SELECT job_id,part FROM message_items WHERE message_id=?
                    AND job_id NOT IN (SELECT id FROM affected)""",
                    (mid,),
                ).fetchall()
                if rest:
                    body = f"【其他新增 {len(rest)} 岗】\n\n" + "\n\n".join(r[1] for r in rest)
                    new = db.execute(
                        """INSERT INTO messages(client_id,body,status,created,account_id)
                        VALUES(?,?,'pending',?,?)""",
                        (new_id(), body, now(), account_id),
                    ).lastrowid
                    db.executemany(
                        "UPDATE message_items SET message_id=? WHERE job_id=? AND message_id=?",
                        [(new, r[0], mid) for r in rest],
                    )
            if erase:
                db.execute("UPDATE messages SET body='' WHERE id=?", (mid,))
        if erase:
            db.execute("UPDATE message_items SET part='' WHERE job_id IN (SELECT id FROM affected)")
        db.execute("UPDATE jobs SET stage='suppressed' WHERE id IN (SELECT id FROM affected)")

    def profiles(self) -> list[dict]:
        rows = self.read(
            "SELECT * FROM profile_versions WHERE state!='erased' ORDER BY active DESC, rowid DESC"
        )
        for row in rows:
            row["body"] = json.loads(row["body"])
        return rows

    def profile(self, pid: str | None, version: int | None) -> Profile | None:
        if not pid:
            return None
        rows = self.read(
            "SELECT body FROM profile_versions WHERE id=? AND version=? AND state!='erased'",
            (pid, version),
        )
        if not rows:
            raise ValueError("画像已删除")
        return Profile.model_validate_json(rows[0]["body"])

    def save_profile(
        self, p: Profile, pid: str | None, expected: int | None, activate: bool, draft: bool = False
    ) -> dict:
        pid = pid or new_id()
        if draft and activate:
            raise ValueError("草稿不能生效")
        with self.open(True) as db:
            latest = db.execute(
                "SELECT max(version) FROM profile_versions WHERE id=?", (pid,)
            ).fetchone()[0]
            if latest != expected:
                raise ValueError("画像版本已更新，请刷新")
            version = (latest or 0) + 1
            if activate:
                db.execute("UPDATE profile_versions SET active=0 WHERE id=? AND active", (pid,))
            db.execute(
                "INSERT INTO profile_versions VALUES(?,?,?,?,?,?)",
                (
                    pid,
                    version,
                    p.model_dump_json(),
                    "draft" if draft else "confirmed",
                    now(),
                    activate,
                ),
            )
        return {"id": pid, "version": version}

    def activate(self, pid: str | None, version: int | None, active: bool = True) -> None:
        """同一画像同时只启用一个版本，各个方向可分别启停。"""
        with self.open(True) as db:
            if not pid:
                raise ValueError("请选择画像")
            if active:
                db.execute("UPDATE profile_versions SET active=0 WHERE id=? AND active", (pid,))
            if not db.execute(
                "UPDATE profile_versions SET active=? WHERE id=? AND version=? AND state='confirmed'",
                (active, pid, version),
            ).rowcount:
                raise ValueError("请选择已确认的画像版本")

    def erase(self, pid: str) -> None:
        with self.open(True) as db:
            db.execute(
                "UPDATE profile_versions SET body=NULL,state='erased',active=0 WHERE id=?", (pid,)
            )
            jobs = [
                r[0]
                for r in db.execute(
                    """SELECT job_id FROM matches WHERE json_extract(result,'$.profile_id')=?
                UNION SELECT j.id FROM jobs j JOIN runs r ON r.id=j.first_run
                WHERE j.stage='needs_match' AND r.batch_id IN
                (SELECT batch_id FROM batch_profiles GROUP BY batch_id HAVING count(*)=1 AND max(profile_id)=?)""",
                    (pid, pid),
                )
            ]
            self._cancel(db, jobs, True)
            db.execute(
                "DELETE FROM matches WHERE json_extract(result,'$.profile_id')=?",
                (pid,),
            )

    def batch(self) -> int:
        """把本轮所有生效的画像版本固定在同一事务中。"""
        with self.open(True) as db:
            batch = db.execute("INSERT INTO batches(started) VALUES(?)", (now(),)).lastrowid
            db.execute(
                """INSERT INTO batch_profiles SELECT ?,id,version
                        FROM profile_versions WHERE active""",
                (batch,),
            )
            return batch

    def targets(self, batch: int | None = None) -> list[tuple[str, int, Profile]]:
        """读取当前或批次对应的画像，跳过已删除版本。"""
        rows = self.read(
            """SELECT p.id,p.version,p.body FROM profile_versions p
            WHERE p.state='confirmed' AND ((? IS NULL AND active) OR EXISTS(
                SELECT 1 FROM batch_profiles b WHERE b.batch_id=? AND b.profile_id=p.id
                AND b.profile_version=p.version)) ORDER BY p.rowid DESC""",
            (batch, batch),
        )
        return [(r["id"], r["version"], Profile.model_validate_json(r["body"])) for r in rows]

    def begin_run(self, site: dict, batch: int, manual: bool = False) -> int:
        """登记来源同步，记录本次是否由用户手动发起。"""
        with self.open(True) as db:
            return db.execute(
                """INSERT INTO runs(batch_id,scope,version,epoch,started,status,manual)
                VALUES(?,?,?,?,?,'running',?)""",
                (batch, site["id"], site["version"], site["epoch"], now(), manual),
            ).lastrowid

    def page(
        self,
        site: dict,
        run: int,
        jobs: list[dict],
        page: int,
        total: int | None,
        final: bool,
        limited: bool = False,
    ) -> None:
        stamp = now()
        with self.open(True) as db:
            if not db.execute(
                """SELECT 1 FROM scopes JOIN sites USING(site_key)
                WHERE id=? AND NOT blocked AND epoch=? AND EXISTS(
                  SELECT 1 FROM runs r WHERE r.id=? AND r.scope=scopes.id AND r.status='running'
                  AND (enabled OR (r.manual AND paused_reason IS NULL)) AND r.collected+?<=?)""",
                (site["id"], site["epoch"], run, len(jobs), site["job_limit"]),
            ).fetchone():
                raise ValueError("检查已取消")
            added = 0
            for job in jobs:
                key = (site["site_key"], job["external_id"])
                old = db.execute(
                    """SELECT j.id,j.revision,v.digest,v.payload FROM jobs j JOIN job_versions v
                    ON j.id=v.job_id AND j.revision=v.revision WHERE j.site_key=? AND j.external_id=?""",
                    key,
                ).fetchone()
                if old:
                    jid = old["id"]
                    db.execute("UPDATE jobs SET last_seen=? WHERE id=?", (stamp, jid))
                    previous = json.loads(old["payload"])
                    if previous["detail_state"] == "complete" and job["detail_state"] != "complete":
                        job = {
                            **previous,
                            **{
                                k: job[k]
                                for k in (
                                    "title",
                                    "locations",
                                    "department",
                                    "category",
                                    "updated_at",
                                )
                                if job.get(k)
                            },
                        }
                    revision = old["revision"] + 1
                else:
                    stage = "baseline" if not site["baseline"] else "needs_match"
                    added += int(stage != "baseline")
                    jid = db.execute(
                        """INSERT INTO jobs(site_key,external_id,first_run,first_seen,last_seen,stage)
                        VALUES(?,?,?,?,?,?)""",
                        (*key, run, stamp, stamp, stage),
                    ).lastrowid
                    revision = 1
                h = digest({k: v for k, v in job.items() if k != "original_url"})
                if not old or old["digest"] != h:
                    db.execute(
                        "INSERT INTO job_versions VALUES(?,?,?,?,?)",
                        (jid, revision, run, dump(job), h),
                    )
                    db.execute("UPDATE jobs SET revision=? WHERE id=?", (revision, jid))
                db.execute(
                    "INSERT OR REPLACE INTO sightings VALUES(?,?,?,0)",
                    (site["id"], jid, site["cycle"]),
                )
            db.execute(
                "UPDATE runs SET pages=?,total=?,added=added+?,collected=collected+?,limited=? WHERE id=?",
                (page, total, added, len(jobs), limited, run),
            )
            if final:
                if not limited:
                    db.execute(
                        "UPDATE sightings SET missed=missed+1 WHERE scope=? AND cycle<>?",
                        (site["id"], site["cycle"]),
                    )
                db.execute(
                    "UPDATE scopes SET baseline=1,last_full=?,cursor=1,cycle=cycle+1 WHERE id=?",
                    (stamp, site["id"]),
                )
                db.execute("UPDATE runs SET status='complete',finished=? WHERE id=?", (stamp, run))
            else:
                db.execute(
                    "UPDATE scopes SET cursor=max(cursor,?) WHERE id=?", (page + 1, site["id"])
                )

    def finish(
        self, run: int, page: int, error: str, pause: bool = False, cancelled: bool = False
    ) -> None:
        with self.open(True) as db:
            db.execute(
                "UPDATE runs SET status=?,error=?,finished=? WHERE id=? AND status='running'",
                ("cancelled" if cancelled else "partial", error, now(), run),
            )
            if cancelled:
                return
            db.execute("INSERT INTO import_issues VALUES(?,?,?)", (run, page, error))
            if pause:
                db.execute(
                    "UPDATE scopes SET enabled=0,paused_reason=? WHERE id=(SELECT scope FROM runs WHERE id=?)",
                    (error, run),
                )

    def known(self, site_key: str, external_id: str) -> bool:
        return bool(
            self.read(
                "SELECT 1 FROM jobs WHERE site_key=? AND external_id=?", (site_key, external_id)
            )
        )

    def jobs(
        self,
        search: str = "",
        key: str = "",
        limit: int = 60,
        offset: int = 0,
        blocked: bool = False,
        minimum: int = 0,
        job_id: int = 0,
        scope: int = 0,
    ) -> list[dict]:
        rows = self.read(
            """SELECT j.*,v.payload,m.result,m.revision AS matched_revision,s.blocked,
            (SELECT CASE WHEN min(msg.status)=max(msg.status) THEN min(msg.status)
                         WHEN count(*)>0 THEN 'mixed' END
             FROM message_items i JOIN messages msg ON msg.id=i.message_id
             WHERE i.job_id=j.id) AS notification,
            EXISTS(SELECT 1 FROM sightings WHERE job_id=j.id AND missed<2) AS visible
            FROM jobs j JOIN sites s USING(site_key)
            JOIN job_versions v ON j.id=v.job_id AND v.revision=j.revision
            LEFT JOIN matches m ON m.job_id=j.id
            WHERE (? OR NOT s.blocked) AND (?='' OR s.site_key=?) AND (?=0 OR j.id=?)
            AND (?=0 OR EXISTS(SELECT 1 FROM sightings WHERE scope=? AND job_id=j.id AND missed<2))
            AND (json_extract(v.payload,'$.title') LIKE ? OR json_extract(v.payload,'$.locations') LIKE ?)
            AND COALESCE(json_extract(m.result,'$.score'),0)>=?
            ORDER BY j.id DESC LIMIT ? OFFSET ?""",
            (
                blocked,
                key,
                key,
                job_id,
                job_id,
                scope,
                scope,
                f"%{search}%",
                f"%{search}%",
                minimum,
                limit,
                offset,
            ),
        )
        for row in rows:
            row.update(
                payload=json.loads(row["payload"]), result=json.loads(row["result"] or "null")
            )
        return rows

    def ranked(
        self,
        scope: int,
        settings: Settings,
        search: str,
        minimum: int,
        pid: str | None,
        version: int | None,
        offset: int,
        blocked: bool,
    ) -> dict:
        """对来源内全部候选按当前筛选条件打分，排序后再分页，含首次静默收录的岗位。"""
        self.scope(scope)
        targets = self.targets() if not pid else [(pid, version, self.profile(pid, version))]
        # 查看列表时以用户指定的最低分为准，微信的通知门槛不应隐藏岗位。
        settings = settings.model_copy(update={"digest_min_score": 0})
        ranked = []
        rows = self.jobs(search, limit=-1, blocked=blocked, scope=scope)
        for row in rows:
            result = display_match(row, targets, settings)
            score = result["score"]
            if (pid and (result["tier"] == "excluded" or not score)) or (score or 0) < minimum:
                continue
            row["result"] = result
            ranked.append(row)
        ranked.sort(
            key=lambda row: (
                row["result"]["score"] if row["result"]["score"] is not None else -1,
                row["payload"].get("updated_at") or "",
                row["first_seen"],
                -row["id"],
            ),
            reverse=True,
        )
        return {"total": len(ranked), "jobs": ranked[offset : offset + 20]}

    def waiting(self) -> list[dict]:
        return self.read("""SELECT j.id,j.revision,v.payload,b.id AS batch
            FROM jobs j JOIN sites s USING(site_key) JOIN runs r ON r.id=j.first_run
            JOIN batches b ON b.id=r.batch_id JOIN job_versions v ON v.job_id=j.id AND v.revision=j.revision
            WHERE j.stage='needs_match' AND NOT s.blocked ORDER BY j.id""")

    def matched(self, item: dict, result: dict) -> None:
        with self.open(True) as db:
            if (
                result.get("profile_id")
                and not db.execute(
                    "SELECT 1 FROM profile_versions WHERE id=? AND version=? AND state!='erased'",
                    (result["profile_id"], result["version"]),
                ).fetchone()
            ):
                return
            if db.execute(
                "UPDATE jobs SET stage=? WHERE id=? AND stage='needs_match' AND revision=?",
                (
                    "excluded" if result["tier"] == "excluded" else "ready",
                    item["id"],
                    item["revision"],
                ),
            ).rowcount:
                db.execute(
                    "INSERT INTO matches VALUES(?,?,?,?)",
                    (item["id"], item["revision"], item["batch"], dump(result)),
                )

    def ready(self) -> list[dict]:
        return self.read("""SELECT j.id,j.first_seen,v.payload,m.result,m.batch_id FROM jobs j JOIN matches m ON m.job_id=j.id
            JOIN job_versions v ON v.job_id=j.id AND v.revision=m.revision JOIN sites s ON s.site_key=j.site_key
            WHERE j.stage='ready' AND NOT s.blocked ORDER BY m.batch_id,json_extract(m.result,'$.score') DESC""")

    def accounts(self) -> list[dict]:
        """读取账号显示信息和推送开关。"""
        return self.read("SELECT id,label,enabled FROM wechat_accounts ORDER BY rowid")

    def save_account(self, account_id: str, label: str, enabled: bool) -> None:
        """停用后取消未发出的通知，保留历史记录和需要人工核实的结果。"""
        with self.open(True) as db:
            if db.execute(
                "SELECT 1 FROM wechat_accounts WHERE label=? AND id<>?", (label, account_id)
            ).fetchone():
                raise ValueError("账号名称已存在，请换一个名称")
            previous = db.execute(
                "SELECT enabled FROM wechat_accounts WHERE id=?", (account_id,)
            ).fetchone()
            db.execute(
                """INSERT INTO wechat_accounts(id,label,enabled) VALUES(?,?,?)
                ON CONFLICT(id) DO UPDATE SET label=excluded.label,enabled=excluded.enabled""",
                (account_id, label, enabled),
            )
            if previous and previous["enabled"] and not enabled:
                db.execute(
                    """UPDATE messages SET status='cancelled',body='' WHERE account_id=?
                    AND status IN ('pending','blocked','retry')""",
                    (account_id,),
                )

    def remove_account(self, account_id: str) -> None:
        """移除账号时仅取消该账号尚未发出的通知。"""
        with self.open(True) as db:
            if db.execute(
                "SELECT 1 FROM messages WHERE account_id=? AND status='sending'", (account_id,)
            ).fetchone():
                raise ValueError("该账号正在发送通知，请稍后再移除")
            db.execute(
                """UPDATE messages SET status='cancelled',body='' WHERE account_id=?
                AND status IN ('pending','blocked','retry')""",
                (account_id,),
            )
            db.execute("DELETE FROM wechat_accounts WHERE id=?", (account_id,))

    def enqueue(self, body: str, parts: list[tuple[int, str]]) -> None:
        """在岗位入队事务中固定接收人，每个接收人使用独立的回执和重试状态。"""
        with self.open(True) as db:
            if not all(
                db.execute("SELECT 1 FROM jobs WHERE id=? AND stage='ready'", (jid,)).fetchone()
                for jid, _ in parts
            ):
                return
            recipients = db.execute("SELECT id FROM wechat_accounts WHERE enabled=1").fetchall()
            stamp = now()
            for (account_id,) in recipients:
                mid = db.execute(
                    """INSERT INTO messages(client_id,body,status,created,account_id)
                    VALUES(?,?,'pending',?,?)""",
                    (new_id(), body, stamp, account_id),
                ).lastrowid
                db.executemany(
                    "INSERT INTO message_items(job_id,message_id,part,account_id) VALUES(?,?,?,?)",
                    [(jid, mid, part, account_id) for jid, part in parts],
                )
            stage = "queued" if recipients else "skipped"
            db.executemany("UPDATE jobs SET stage=? WHERE id=?", [(stage, jid) for jid, _ in parts])

    def claim(self, account_id: str, connected: bool) -> dict | None:
        """领取指定账号的下一条通知，发送前在事务内复核开关。"""
        with self.open(True) as db:
            if not db.execute(
                "SELECT 1 FROM wechat_accounts WHERE id=? AND enabled=1", (account_id,)
            ).fetchone():
                return None
            if not connected:
                db.execute(
                    "UPDATE messages SET status='blocked' WHERE account_id=? AND status='pending'",
                    (account_id,),
                )
                return None
            row = db.execute(
                """SELECT * FROM messages WHERE account_id=? AND status IN ('pending','retry','blocked')
                AND (next_attempt IS NULL OR next_attempt<=?) ORDER BY id LIMIT 1""",
                (account_id, now()),
            ).fetchone()
            if not row:
                return None
            db.execute(
                "UPDATE messages SET status='sending',attempts=attempts+1 WHERE id=?", (row["id"],)
            )
            return dict(row)

    def stats(self) -> dict:
        return self.read("""SELECT (SELECT count(*) FROM jobs JOIN sites USING(site_key) WHERE NOT blocked) AS jobs,
         (SELECT count(*) FROM jobs JOIN sites USING(site_key) WHERE NOT blocked AND stage!='baseline' AND datetime(first_seen)>=datetime('now','-24 hours')) AS recent,
         (SELECT count(*) FROM messages m JOIN wechat_accounts a ON a.id=m.account_id WHERE a.enabled AND m.status NOT IN ('cancelled','accepted')) AS pending,
         (SELECT count(*) FROM matches WHERE json_extract(result,'$.tier')='solo') AS high""")[0]

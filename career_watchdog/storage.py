"""管理本地数据、岗位去重和投递记录。"""

import hashlib
import json
import sqlite3
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, date, datetime
from pathlib import Path

from .notification import batch_parts, digest_message
from .settings import Profile, Settings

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

    def _initialize(self, db: sqlite3.Connection) -> None:
        """升级前保留本机快照，旧画像只迁移名称，不将原内容发送给模型。"""
        version = db.execute("PRAGMA user_version").fetchone()[0]
        if version > 6:
            raise ValueError("数据库版本较新，请升级应用")
        schema = SCHEMA.read_text(encoding="utf8")
        if 0 < version < 5:
            schema += "\nUPDATE scopes SET job_limit=10 WHERE job_limit=50;\n"
        before = after = ""
        if 0 < version < 4:
            backup = self.path.with_name(f"jobs-before-v4-{new_id()}.sqlite3")
            target = sqlite3.connect(backup)
            try:
                db.backup(target)
            finally:
                target.close()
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
                ALTER TABLE scopes ADD COLUMN job_limit INTEGER NOT NULL DEFAULT 10 CHECK(job_limit BETWEEN 1 AND 500);
                ALTER TABLE runs ADD COLUMN collected INTEGER DEFAULT 0;
                ALTER TABLE runs ADD COLUMN limited INTEGER DEFAULT 0;
                ALTER TABLE runs ADD COLUMN manual INTEGER DEFAULT 0;"""
        if version in (2, 3, 4, 5) and self._legacy_message_items(db):
            # 手动推送允许同一岗位再次发送给同一微信，放开按岗位和账号唯一的旧主键。
            before += """
                DROP VIEW IF EXISTS eligible_messages;
                CREATE TABLE message_items_next(
                    job_id INTEGER NOT NULL REFERENCES jobs,
                    message_id INTEGER NOT NULL REFERENCES messages,
                    part TEXT, account_id TEXT NOT NULL, PRIMARY KEY(message_id,job_id)
                );
                INSERT INTO message_items_next
                    SELECT job_id,message_id,part,account_id FROM message_items;
                DROP TABLE message_items;
                ALTER TABLE message_items_next RENAME TO message_items;"""
        if 0 < version < 4:
            if version >= 2:
                before += "ALTER TABLE wechat_accounts ADD COLUMN profile_id TEXT REFERENCES profiles ON DELETE SET NULL;"
            # 早期数据库即使已升至第三版，批次仍可能引用已废弃的画像版本表。
            legacy = any(
                col["name"] == "profile_id" for col in db.execute("PRAGMA table_info(batches)")
            )
            if legacy:
                before += """CREATE TABLE batch_copy(id INTEGER PRIMARY KEY,started TEXT);
                    INSERT INTO batch_copy SELECT id,started FROM batches;
                    DROP TABLE batches;
                    ALTER TABLE batch_copy RENAME TO batches;"""
            before += """
                DROP TABLE IF EXISTS matches;
                DROP TABLE IF EXISTS batch_profiles;
                ALTER TABLE messages ADD COLUMN profile_id TEXT REFERENCES profiles ON DELETE SET NULL;
                UPDATE messages SET status='cancelled',body=''
                  WHERE status IN ('pending','retry','blocked','review');
                UPDATE jobs SET stage='skipped' WHERE stage IN ('needs_match','ready','needs_detail');"""
            after += """
                INSERT INTO profiles(id,name,statement)
                SELECT id,COALESCE(json_extract(body,'$.name'),'待完善画像'),''
                FROM profile_versions p WHERE state!='erased'
                AND version=(SELECT max(version) FROM profile_versions WHERE id=p.id AND state!='erased');
                DROP TABLE profile_versions;"""
        if not 0 < version < 4:
            db.executescript("BEGIN IMMEDIATE;\n" + before + schema + "COMMIT;")
            return
        # 重建批次表时延迟外键检查，升级中断或外键异常时整笔回滚。
        db.execute("PRAGMA foreign_keys=OFF")
        try:
            db.executescript("BEGIN IMMEDIATE;\n" + before + schema + after)
            if db.execute("PRAGMA foreign_key_check").fetchone():
                raise ValueError("升级后关联检查失败，已恢复原库")
            db.commit()
        finally:
            db.rollback()
            db.execute("PRAGMA foreign_keys=ON")

    @staticmethod
    def _legacy_message_items(db: sqlite3.Connection) -> bool:
        """判断消息岗位表是否仍使用按岗位和账号唯一的旧主键。"""
        keys = sorted(
            (row["pk"], row["name"])
            for row in db.execute("PRAGMA table_info(message_items)")
            if row["pk"]
        )
        return [name for _, name in keys] == ["job_id", "account_id"]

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

    def read(self, sql: str, args: tuple | dict = ()) -> list[dict]:
        with self.open() as db:
            return [dict(x) for x in db.execute(sql, args)]

    def write(self, sql: str, args: tuple | dict = ()) -> None:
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
                "INSERT OR IGNORE INTO scopes(site_key,url,label,job_limit) VALUES(?,?,?,10)",
                (key, url, label),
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
            r.started,r.finished,r.added,r.collected,r.limited,r.id AS run_id,(SELECT count(*) FROM sightings WHERE scope=c.id AND missed<2) AS count
            FROM sites s JOIN scopes c USING(site_key)
            LEFT JOIN adapter_versions v ON v.site_key=s.site_key AND v.active
            LEFT JOIN runs r ON r.id=(SELECT max(id) FROM runs WHERE scope=c.id)
            LEFT JOIN runs inc ON inc.id=(SELECT id FROM runs WHERE scope=c.id AND status='complete'
                AND added>0 ORDER BY batch_id DESC,id DESC LIMIT 1)
            ORDER BY inc.batch_id DESC,inc.added DESC,inc.finished DESC,c.id""")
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
                            "SELECT id FROM jobs WHERE site_key=? AND stage IN ('ready','queued')",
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
    def _cancel(db: sqlite3.Connection, jobs: list[int]) -> None:
        db.execute("CREATE TEMP TABLE affected(id INTEGER PRIMARY KEY)")
        db.executemany("INSERT OR IGNORE INTO affected VALUES(?)", [(i,) for i in jobs])
        rows = db.execute("""SELECT DISTINCT m.id,m.status,m.account_id,m.profile_id FROM messages m JOIN message_items i ON i.message_id=m.id
            JOIN affected a ON i.job_id=a.id""").fetchall()
        for mid, state, account_id, profile_id in rows:
            if state in {"pending", "retry", "blocked", "review"}:
                db.execute("UPDATE messages SET status='cancelled',body='' WHERE id=?", (mid,))
                rest = db.execute(
                    """SELECT job_id,part FROM message_items WHERE message_id=?
                    AND job_id NOT IN (SELECT id FROM affected)""",
                    (mid,),
                ).fetchall()
                if rest:
                    body = digest_message([r[1] for r in rest])
                    new = db.execute(
                        """INSERT INTO messages(client_id,body,status,created,account_id,profile_id)
                        VALUES(?,?,'pending',?,?,?)""",
                        (new_id(), body, now(), account_id, profile_id),
                    ).lastrowid
                    db.executemany(
                        "UPDATE message_items SET message_id=? WHERE job_id=? AND message_id=?",
                        [(new, r[0], mid) for r in rest],
                    )
        db.execute("UPDATE jobs SET stage='suppressed' WHERE id IN (SELECT id FROM affected)")

    def removed(self, scope: int) -> set[str]:
        """下轮采集不重复导入用户已移除的岗位。"""
        return {
            r["external_id"]
            for r in self.read("SELECT external_id FROM removed_jobs WHERE scope=?", (scope,))
        }

    def remove_jobs(self, scope: int, ids: list[int]) -> int:
        """在同一事务内核实来源并批量移除，保留其他来源的引用和历史回执。"""
        selected = set(ids)
        if not selected:
            raise ValueError("请选择要删除的岗位")
        with self.open(True) as db:
            rows = db.execute(
                """SELECT j.id,j.external_id FROM jobs j JOIN sightings x ON x.job_id=j.id
                WHERE x.scope=? AND x.missed<2 AND j.id IN (SELECT value FROM json_each(?))""",
                (scope, dump(list(selected))),
            ).fetchall()
            # 重试只忽略本来源已删除的编号，其他来源的编号仍整批拒绝。
            if len(rows) != len(selected):
                removed = db.execute(
                    """SELECT j.id FROM jobs j JOIN scopes c ON c.site_key=j.site_key
                    JOIN removed_jobs d ON d.scope=c.id AND d.external_id=j.external_id
                    WHERE c.id=? AND j.id IN (SELECT value FROM json_each(?))""",
                    (scope, dump(list(selected))),
                )
                selected.difference_update(row[0] for row in removed)
            if len(rows) != len(selected):
                raise ValueError("部分岗位已变更或不属于该来源，请刷新重试")
            db.executemany(
                "INSERT INTO removed_jobs(scope,external_id) VALUES(?,?)",
                [(scope, r["external_id"]) for r in rows],
            )
            db.executemany(
                "DELETE FROM sightings WHERE scope=? AND job_id=?", [(scope, j) for j in selected]
            )
            orphaned = [
                j
                for j in selected
                if not db.execute("SELECT 1 FROM sightings WHERE job_id=?", (j,)).fetchone()
            ]
            if orphaned:
                self._cancel(db, orphaned)
                db.execute("DELETE FROM job_profiles WHERE job_id IN (SELECT id FROM affected)")
                db.execute("DELETE FROM job_versions WHERE job_id IN (SELECT id FROM affected)")
                db.execute("UPDATE jobs SET stage='deleted' WHERE id IN (SELECT id FROM affected)")
        return len(selected)

    def profiles(self) -> list[dict]:
        """每个画像只有一个当前对象，绑定和生效状态单独管理。"""
        rows = self.read("""
            SELECT id,version,active,json_object('name',name,'statement',statement) AS body,
                (SELECT json_group_array(a.id) FROM wechat_accounts a WHERE a.profile_id=p.id) AS accounts
            FROM profiles p ORDER BY rowid DESC""")
        for row in rows:
            row["body"] = json.loads(row["body"])
            row["accounts"] = json.loads(row["accounts"])
        return rows

    @staticmethod
    def _stop_pending(db: sqlite3.Connection, pid: str, account: str | None = None) -> None:
        db.execute(
            """UPDATE messages SET status='cancelled',body=''
            WHERE profile_id=? AND (? IS NULL OR account_id=?)
              AND status IN ('pending','retry','blocked','review')""",
            (pid, account, account),
        )

    def save_profile(
        self,
        p: Profile,
        pid: str | None,
        expected: int | None,
        activate: bool,
        accounts: list[str] | None = None,
    ) -> dict:
        """原子保存画像和绑定，拒绝覆盖其他画像的微信或过期编辑。"""
        with self.open(True) as db:
            if pid is None:
                if expected is not None:
                    raise ValueError("请检查画像版本")
                pid = new_id()
                version = 1
                db.execute(
                    "INSERT INTO profiles(id,name,statement,active) VALUES(?,?,?,?)",
                    (pid, p.name, p.statement, activate),
                )
            else:
                old = db.execute("SELECT * FROM profiles WHERE id=?", (pid,)).fetchone()
                if not old or old["version"] != expected:
                    raise ValueError("画像已更改或删除，请刷新")
                version = old["version"] + 1
                if old["statement"] != p.statement:
                    db.execute("DELETE FROM job_profiles WHERE profile_id=?", (pid,))
                    self._stop_pending(db, pid)
                elif not activate:
                    self._stop_pending(db, pid)
                db.execute(
                    "UPDATE profiles SET name=?, statement=?, active=?, version=?, statement_version=statement_version+(statement<>?) WHERE id=?",
                    (p.name, p.statement, activate, version, p.statement, pid),
                )
            if accounts is not None:
                current = {
                    r[0]
                    for r in db.execute("SELECT id FROM wechat_accounts WHERE profile_id=?", (pid,))
                }
                selected = set(accounts)
                for aid in current - selected:
                    self._stop_pending(db, pid, aid)
                    db.execute("UPDATE wechat_accounts SET profile_id=NULL WHERE id=?", (aid,))
                for aid in selected - current:
                    if not db.execute(
                        "UPDATE wechat_accounts SET profile_id=? WHERE id=? AND profile_id IS NULL",
                        (pid, aid),
                    ).rowcount:
                        raise ValueError("微信账号不存在或已绑定其他画像，请先解绑")
        return {"id": pid, "version": version}

    def activate(self, ids: list[str], active: bool = True) -> None:
        """批量启停时任一画像不可用则全部回滚。"""
        if not ids:
            raise ValueError("请选择画像")
        with self.open(True) as db:
            for pid in set(ids):
                if not db.execute(
                    """UPDATE profiles SET active=?,version=version+(active<>?)
                    WHERE id=? AND (NOT ? OR statement!='')""",
                    (active, active, pid, active),
                ).rowcount:
                    raise ValueError("画像不存在或尚未填写求职宣言")
                if not active:
                    self._stop_pending(db, pid)

    def push_jobs(self, ids: list[str], since: date, until: date, settings: Settings) -> dict:
        """按发布日期闭区间向所选画像绑定的微信推送现有岗位，跳过缺少发布时间的岗位。

        只考虑未屏蔽来源中与画像关联、未被删除、替换或取消的岗位。
        仅向生效画像绑定且已开启推送的微信入队消息；重复调用会再次入队。
        """
        selected = list(dict.fromkeys(ids))
        if not selected:
            raise ValueError("请选择画像")
        with self.open(True) as db:
            profiles = db.execute(
                "SELECT id,name FROM profiles WHERE id IN (SELECT value FROM json_each(?))",
                (dump(selected),),
            ).fetchall()
            names = {row["id"]: row["name"] for row in profiles}
            if len(names) != len(selected):
                raise ValueError("画像不存在或已删除，请刷新")
            recipients = db.execute(
                """SELECT a.id AS account_id,p.id AS profile_id FROM profiles p
                JOIN wechat_accounts a ON a.profile_id=p.id AND a.enabled
                WHERE p.active AND p.id IN (SELECT value FROM json_each(?))
                ORDER BY p.rowid,a.rowid""",
                (dump(selected),),
            ).fetchall()
            if not recipients:
                raise ValueError("所选画像没有可推送的微信，请确认画像已生效且微信已开启推送")
            served = {row["profile_id"] for row in recipients}
            skipped = [names[pid] for pid in selected if pid not in served]
            stamp = now()
            jobs = messages = 0
            accounts = 0
            for recipient in recipients:
                rows = db.execute(
                    """SELECT j.id,v.payload FROM jobs j
                    JOIN job_versions v ON j.id=v.job_id AND v.revision=j.revision
                    JOIN sites s ON s.site_key=j.site_key
                    JOIN job_profiles x ON x.job_id=j.id AND x.profile_id=?
                    WHERE NOT s.blocked AND j.stage NOT IN ('deleted','superseded','suppressed')
                    AND substr(COALESCE(json_extract(v.payload,'$.published_at'),''),1,10)
                        GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]'
                    AND substr(json_extract(v.payload,'$.published_at'),1,10) BETWEEN ? AND ?
                    ORDER BY substr(json_extract(v.payload,'$.published_at'),1,10) DESC,j.id DESC""",
                    (recipient["profile_id"], since.isoformat(), until.isoformat()),
                ).fetchall()
                pushed = 0
                for parts in batch_parts(
                    (dict(row) for row in rows),
                    settings.text_budget_chars,
                    settings.digest_max_jobs,
                    manual=True,
                ):
                    body = digest_message([text for _, text in parts], manual=True)
                    mid = db.execute(
                        """INSERT INTO messages(client_id,body,status,created,account_id,profile_id)
                        VALUES(?,?,'pending',?,?,?)""",
                        (
                            new_id(),
                            body,
                            stamp,
                            recipient["account_id"],
                            recipient["profile_id"],
                        ),
                    ).lastrowid
                    db.executemany(
                        "INSERT INTO message_items(job_id,message_id,part,account_id) VALUES(?,?,?,?)",
                        [(jid, mid, part, recipient["account_id"]) for jid, part in parts],
                    )
                    messages += 1
                    pushed += len(parts)
                jobs += pushed
                accounts += int(pushed > 0)
            if not jobs:
                raise ValueError("所选时间范围内没有已采集发布时间的关联岗位")
        return {"jobs": jobs, "messages": messages, "accounts": accounts, "skipped": skipped}

    def erase(self, pid: str) -> None:
        """解除绑定并清理该画像的岗位关联，其他画像不受影响。"""
        with self.open(True) as db:
            self._stop_pending(db, pid)
            db.execute("DELETE FROM profiles WHERE id=?", (pid,))

    def batch(self) -> int:
        """固定全部已填写的宣言，生效状态只控制微信推送。"""
        with self.open(True) as db:
            batch = db.execute("INSERT INTO batches(started) VALUES(?)", (now(),)).lastrowid
            db.execute(
                """INSERT INTO batch_profiles SELECT ?,id,statement_version FROM profiles
                WHERE statement!=''""",
                (batch,),
            )
            return batch

    def targets(self, batch: int) -> dict[str, str]:
        """返回批次画像与宣言，不把名称、账号等元数据交给模型。"""
        rows = self.read(
            """SELECT p.id,p.statement FROM profiles p JOIN batch_profiles b
            ON b.profile_id=p.id AND b.profile_version=p.statement_version
            WHERE b.batch_id=? ORDER BY p.rowid""",
            (batch,),
        )
        return {row["id"]: row["statement"] for row in rows}

    def begin_run(self, site: dict, batch: int, manual: bool = False) -> int:
        """登记来源采集，记录本次是否由用户手动发起。"""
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
        associations: dict[str, dict[str, int]] | None = None,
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
                raise ValueError("采集已取消")
            valid = {
                row[0]
                for row in db.execute(
                    """SELECT p.id FROM profiles p
                JOIN batch_profiles b ON b.profile_id=p.id AND b.profile_version=p.statement_version
                JOIN runs r ON r.batch_id=b.batch_id WHERE r.id=?""",
                    (run,),
                )
            }
            removed = {
                r[0]
                for r in db.execute(
                    "SELECT external_id FROM removed_jobs WHERE scope=?", (site["id"],)
                )
            }
            jobs = [j for j in jobs if j["external_id"] not in removed]
            added = 0
            replaced = []
            for job in jobs:
                key = (site["site_key"], job["external_id"])
                old = db.execute(
                    """SELECT j.id,j.revision,v.digest,v.payload FROM jobs j LEFT JOIN job_versions v
                    ON j.id=v.job_id AND j.revision=v.revision WHERE j.site_key=? AND j.external_id=?""",
                    key,
                ).fetchone()
                previous = json.loads(old["payload"] or "{}") if old else {}
                if previous and site["site_key"] in {"tencent", "alibaba", "bytedance"}:
                    prior_date = previous.get("published_at")
                    current_date = job.get("published_at")
                    if prior_date and not current_date:
                        job = {**job, "published_at": prior_date}
                    elif (
                        site["site_key"] in {"tencent", "alibaba"}
                        and prior_date
                        and current_date
                        and prior_date[:10] != current_date[:10]
                    ):
                        # 历史记录保留原始快照和回执，释放官网编号给本次发布，避免旧投递去重拦截。
                        replaced.append(old["id"])
                        db.execute(
                            "UPDATE jobs SET external_id=external_id || '@' || id WHERE id=?",
                            (old["id"],),
                        )
                        old = None
                if old:
                    jid = old["id"]
                    db.execute("UPDATE jobs SET last_seen=? WHERE id=?", (stamp, jid))
                    if old["payload"] is None:
                        db.execute(
                            "UPDATE jobs SET stage='baseline',first_seen=?,first_run=? WHERE id=?",
                            (stamp, run, jid),
                        )
                    if (
                        previous.get("detail_state") == "complete"
                        and job["detail_state"] != "complete"
                    ):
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
                                    "published_at",
                                )
                                if job.get(k)
                            },
                        }
                    revision = old["revision"] + 1
                else:
                    stage = "baseline" if not site["baseline"] else "ready"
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
            if replaced:
                self._cancel(db, replaced)
                db.execute("DELETE FROM sightings WHERE job_id IN (SELECT id FROM affected)")
                db.execute("DELETE FROM job_profiles WHERE job_id IN (SELECT id FROM affected)")
                db.execute(
                    "UPDATE jobs SET stage='superseded' WHERE id IN (SELECT id FROM affected)"
                )
            if associations is not None:
                # 已确认编号的旧岗位即使本次无关，也需清除过期关联，保留原岗位记录。
                for identity, links in associations.items():
                    if identity in removed:
                        continue
                    existing = db.execute(
                        "SELECT id FROM jobs WHERE site_key=? AND external_id=?",
                        (site["site_key"], identity),
                    ).fetchone()
                    if not existing:
                        continue
                    jid = existing["id"]
                    db.executemany(
                        "DELETE FROM job_profiles WHERE job_id=? AND profile_id=?",
                        [(jid, pid) for pid in valid],
                    )
                    db.executemany(
                        "INSERT INTO job_profiles(job_id,profile_id,relevance) VALUES(?,?,?)",
                        [
                            (jid, pid, value)
                            for pid, value in links.items()
                            if pid in valid and value > 0
                        ],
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

    def linked_titles(self, key: str) -> set[str]:
        """对仅支持弹窗的来源，用标题缩小需要重新确认编号的范围。"""
        return {
            r["title"]
            for r in self.read(
                """SELECT DISTINCT json_extract(v.payload,'$.title') AS title
            FROM jobs j JOIN job_versions v ON j.id=v.job_id AND j.revision=v.revision
            WHERE j.site_key=? AND EXISTS(SELECT 1 FROM job_profiles x WHERE x.job_id=j.id)""",
                (key,),
            )
        }

    def known(self, site_key: str, external_id: str) -> bool:
        return bool(
            self.read(
                "SELECT 1 FROM jobs WHERE site_key=? AND external_id=? AND stage!='deleted'",
                (site_key, external_id),
            )
        )

    def jobs(
        self,
        search: str = "",
        key: str = "",
        limit: int = 60,
        offset: int = 0,
        blocked: bool = False,
        job_id: int = 0,
        scope: int = 0,
        profile: str = "",
    ) -> list[dict]:
        """读取岗位和关联，按来源筛选时先排序再分页。"""
        rows = self.read(
            """SELECT j.*,v.payload,s.blocked, count(*) OVER() AS total,
            (SELECT CASE WHEN min(msg.status)=max(msg.status) THEN min(msg.status)
                         WHEN count(*)>0 THEN 'mixed' END
             FROM message_items i JOIN messages msg ON msg.id=i.message_id
             WHERE i.job_id=j.id) AS notification,
            EXISTS(SELECT 1 FROM sightings WHERE job_id=j.id AND missed<2) AS visible,
            (SELECT json_group_array(json_object('id',id,'name',name,'relevance',relevance))
             FROM (SELECT p.id,p.name,x.relevance FROM job_profiles x JOIN profiles p
                   ON x.profile_id=p.id WHERE x.job_id=j.id ORDER BY x.relevance DESC,p.rowid)) AS profiles
            FROM jobs j JOIN sites s USING(site_key)
            JOIN job_versions v ON j.id=v.job_id AND v.revision=j.revision
            WHERE j.stage!='superseded' AND (:blocked OR NOT s.blocked) AND (:key='' OR s.site_key=:key)
            AND (:jid=0 OR j.id=:jid)
            AND (:scope=0 OR EXISTS(SELECT 1 FROM sightings WHERE scope=:scope AND job_id=j.id AND missed<2))
            AND (:pid='' OR EXISTS(SELECT 1 FROM job_profiles WHERE profile_id=:pid AND job_id=j.id))
            AND (json_extract(v.payload,'$.title') LIKE :q OR json_extract(v.payload,'$.locations') LIKE :q)
            ORDER BY j.first_seen DESC,j.first_run DESC,
                coalesce(json_extract(v.payload,'$.published_at'),json_extract(v.payload,'$.updated_at')) DESC,
                j.id DESC LIMIT :n OFFSET :start""",
            dict(
                blocked=blocked,
                key=key,
                jid=job_id,
                scope=scope,
                pid=profile,
                q=f"%{search}%",
                n=limit,
                start=offset,
            ),
        )
        for row in rows:
            row["payload"] = json.loads(row["payload"])
            row["profiles"] = json.loads(row["profiles"])
        return rows

    def scoped_jobs(
        self, scope: int, search: str, profile: str, offset: int, limit: int, blocked: bool
    ) -> dict:
        """筛选后总数发生变化时自动返回第一页。"""
        self.scope(scope)
        params = dict(search=search, scope=scope, profile=profile, limit=limit, blocked=blocked)
        rows = self.jobs(**params, offset=offset)
        if not rows and offset:
            offset = 0
            rows = self.jobs(**params)
        return {
            "total": rows[0]["total"] if rows else 0,
            "offset": offset,
            "limit": limit,
            "jobs": rows,
        }

    def ready(self) -> list[dict]:
        """只准备首次清单之后的新增岗位。"""
        return self.read("""SELECT j.id,v.payload,r.batch_id FROM jobs j JOIN runs r ON r.id=j.first_run
            JOIN job_versions v ON v.job_id=j.id AND v.revision=j.revision JOIN sites s ON s.site_key=j.site_key
            WHERE j.stage='ready' AND NOT s.blocked ORDER BY r.batch_id,j.id""")

    def accounts(self) -> list[dict]:
        """读取账号显示信息和推送开关。"""
        return self.read("SELECT id,label,enabled,profile_id FROM wechat_accounts ORDER BY rowid")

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

    def unbind_account(self, account_id: str) -> None:
        """解除微信账号与画像的绑定，并取消该画像尚未发出的通知。"""
        with self.open(True) as db:
            row = db.execute(
                "SELECT profile_id FROM wechat_accounts WHERE id=?", (account_id,)
            ).fetchone()
            if not row:
                raise ValueError("微信账号不存在，请刷新")
            if row["profile_id"] is not None:
                self._stop_pending(db, row["profile_id"], account_id)
                db.execute("UPDATE wechat_accounts SET profile_id=NULL WHERE id=?", (account_id,))

    def remove_account(self, account_id: str) -> None:
        """删除账号并取消尚未发出的通知，已绑定画像的关系随账号一并移除。"""
        with self.open(True) as db:
            if db.execute(
                "SELECT 1 FROM messages WHERE account_id=? AND status='sending'", (account_id,)
            ).fetchone():
                raise ValueError("该账号正在发送通知，请稍后再删除")
            db.execute(
                """UPDATE messages SET status='cancelled',body='' WHERE account_id=?
                AND status IN ('pending','blocked','retry')""",
                (account_id,),
            )
            db.execute("DELETE FROM wechat_accounts WHERE id=?", (account_id,))

    def enqueue(self, parts: list[tuple[int, str]]) -> None:
        """按画像拆分汇总。入队、记录接收人和岗位去重在同一事务完成。"""
        with self.open(True) as db:
            for_account: dict[tuple[str, str], list[tuple[int, str]]] = {}
            for jid, part in parts:
                recipients = db.execute(
                    """SELECT a.id,p.id FROM job_profiles x
                    JOIN profiles p ON p.id=x.profile_id AND p.active
                    JOIN wechat_accounts a ON a.profile_id=p.id AND a.enabled
                    WHERE x.job_id=?""",
                    (jid,),
                ).fetchall()
                if not db.execute(
                    "UPDATE jobs SET stage=? WHERE id=? AND stage='ready'",
                    ("queued" if recipients else "skipped", jid),
                ).rowcount:
                    continue
                for aid, pid in recipients:
                    for_account.setdefault((aid, pid), []).append((jid, part))
            for (aid, pid), items in for_account.items():
                body = digest_message([text for _, text in items])
                mid = db.execute(
                    """INSERT INTO messages(client_id,body,status,created,account_id,profile_id)
                    VALUES(?,?,'pending',?,?,?)""",
                    (new_id(), body, now(), aid, pid),
                ).lastrowid
                db.executemany(
                    "INSERT INTO message_items(job_id,message_id,part,account_id) VALUES(?,?,?,?)",
                    [(jid, mid, part, aid) for jid, part in items],
                )

    def claim(self, account_id: str, connected: bool) -> dict | None:
        """领取指定账号的下一条通知，发送前在事务内复核开关。"""
        with self.open(True) as db:
            db.execute(
                """UPDATE messages SET status='cancelled',body='' WHERE account_id=?
                AND status IN ('pending','retry','blocked') AND NOT EXISTS (SELECT 1 FROM eligible_messages e WHERE e.id=messages.id)""",
                (account_id,),
            )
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
        """仅统计可见范围及当前仍可处理的通知。"""
        return self.read("""SELECT (SELECT count(*) FROM jobs JOIN sites USING(site_key) WHERE NOT blocked AND stage NOT IN ('deleted','superseded')) AS jobs,
         (SELECT count(*) FROM jobs JOIN sites USING(site_key) WHERE NOT blocked AND stage NOT IN ('deleted','superseded') AND stage!='baseline' AND datetime(first_seen)>=datetime('now','-24 hours')) AS recent,
         (SELECT count(*) FROM messages m JOIN eligible_messages e ON e.id=m.id
          WHERE m.status NOT IN ('cancelled','accepted')) AS pending""")[0]

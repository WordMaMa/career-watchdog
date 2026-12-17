"""组装岗位通知并持久化各接收账号的投递结果。"""

import json
from datetime import UTC, datetime, timedelta
from itertools import groupby
from typing import Protocol

from .settings import Settings
from .storage import Store, now


class Channel(Protocol):
    ready: bool

    def send(self, body: str, client_id: str) -> tuple[str, str]: ...


def render(row: dict, budget: int) -> str:
    """生成只含公开岗位信息的单条文本。"""
    job = json.loads(row["payload"])
    city = "、".join(x["raw"] for x in job["locations"]) or "地点未注明"
    heading = f"{job['company']} · {job['title']}\n{city}"
    if job.get("published_at"):
        heading += " · " + job["published_at"][:10]
    url = job["canonical_url"]
    return heading[: max(0, budget - len(url) - 2)] + "\n" + url


def queue(store: Store, settings: Settings) -> None:
    """先按文本预算分批，再由存储层筛选每个账号可以接收的岗位。"""
    for _, group in groupby(store.ready(), key=lambda r: r["batch_id"]):
        parts = []
        for row in group:
            part = render(row, settings.text_budget_chars - 32)
            if parts and (
                len(parts) >= settings.digest_max_jobs
                or sum(len(t) + 2 for _, t in parts) + len(part) + 32 > settings.text_budget_chars
            ):
                store.enqueue(parts)
                parts = []
            parts.append((row["id"], part))
        if parts:
            store.enqueue(parts)


def deliver(store: Store, account_id: str, channel: Channel) -> None:
    """尝试向一个接收账号投递，失败或重试只更新本次记录。"""
    row = store.claim(account_id, channel.ready)
    if not row:
        return
    try:
        status, receipt = channel.send(row["body"], row["client_id"])
    except Exception:
        status, receipt = "unknown", ""
    due = None
    if status == "retry":
        if row["attempts"] >= 3:
            status = "review"
        else:
            due = (datetime.now(UTC) + timedelta(minutes=(1, 5, 30)[row["attempts"]])).isoformat(
                timespec="seconds"
            )
    store.write(
        """UPDATE messages SET status=CASE WHEN ? IN ('retry','blocked') AND NOT EXISTS
        (SELECT 1 FROM eligible_messages WHERE id=messages.id)
        THEN 'cancelled' ELSE ? END,receipt=?,next_attempt=?,accepted=? WHERE id=?""",
        (status, status, receipt, due, now() if status == "accepted" else None, row["id"]),
    )

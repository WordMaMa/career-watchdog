"""汇总岗位通知并持久化各接收账号的投递结果。"""

from datetime import UTC, datetime, timedelta
from itertools import groupby
from typing import Protocol

from .notification import batch_parts
from .settings import Settings
from .storage import Store, now


class Channel(Protocol):
    ready: bool

    def send(self, body: str, client_id: str) -> tuple[str, str]: ...


def queue(store: Store, settings: Settings) -> None:
    """先按批次、岗位数和字符预算分批，再由存储层筛选每个账号可以接收的岗位。"""
    for _, group in groupby(store.ready(), key=lambda r: r["batch_id"]):
        for parts in batch_parts(group, settings.text_budget_chars, settings.digest_max_jobs):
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

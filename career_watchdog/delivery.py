"""组装岗位通知并持久化各接收账号的投递结果。"""

import json
from datetime import UTC, datetime, timedelta
from itertools import groupby
from typing import Protocol
from zoneinfo import ZoneInfo

from .settings import Settings
from .storage import Store, now


class Channel(Protocol):
    ready: bool

    def send(self, body: str, client_id: str) -> tuple[str, str]: ...


def render(row: dict, solo: bool, budget: int) -> str:
    job = json.loads(row["payload"])
    result = json.loads(row["result"])
    score = result["score"]
    grade = "未评分" if score is None else f"{score} 分"
    city = "、".join(x["raw"] for x in job["locations"]) or "地点待核实"
    stamp = (
        datetime.fromisoformat(row["first_seen"])
        .astimezone(ZoneInfo("Asia/Shanghai"))
        .strftime("%m-%d %H:%M")
    )
    heading = f"{job['company']} · {job['title']}\n{city}｜{grade}｜首次发现 {stamp}"
    summary = " · ".join(x["label"] for x in result["rows"] if x["points"])
    if solo:
        analysis = (
            result.get("analysis")
            or "规则摘要\n" + (job["responsibilities"] or job["requirements"] or "")[:180]
        )
        heading = f"【高匹配】{heading}\n命中 {summary}\n{analysis}"
    if result["pending"]:
        heading += "\n关键条件待核实"
    url = job["canonical_url"]
    return heading[: max(0, budget - len(url) - 2)] + "\n" + url


def queue(store: Store, settings: Settings) -> None:
    rows = store.ready()
    for _, group in groupby(rows, key=lambda r: r["batch_id"]):
        parts = []
        for row in group:
            solo = json.loads(row["result"])["tier"] == "solo"
            part = render(row, solo, settings.text_budget_chars - 32)
            if solo:
                store.enqueue(part, [(row["id"], part)])
                continue
            if parts and (
                len(parts) >= settings.digest_max_jobs
                or sum(len(t) + 2 for _, t in parts) + len(part) + 32 > settings.text_budget_chars
            ):
                digest(store, parts)
                parts = []
            parts.append((row["id"], part))
        if parts:
            digest(store, parts)


def digest(store: Store, parts: list[tuple[int, str]]) -> None:
    body = f"【其他新增 {len(parts)} 岗】\n\n" + "\n\n".join(t for _, t in parts)
    store.enqueue(body, parts)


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
        (SELECT 1 FROM wechat_accounts a WHERE a.id=messages.account_id AND a.enabled)
        THEN 'cancelled' ELSE ? END,receipt=?,next_attempt=?,accepted=? WHERE id=?""",
        (status, status, receipt, due, now() if status == "accepted" else None, row["id"]),
    )

"""统一微信岗位通知的 Markdown 格式与分批规则。"""

import json
import re
from collections.abc import Iterable, Iterator
from datetime import datetime


def literal(value: str) -> str:
    """防止岗位原文中的特殊字符改变消息结构。"""
    return re.sub(r"([\\\[\]*_`<>~])", r"\\\1", " ".join(value.split()))


def render(row: dict, budget: int) -> str:
    """生成岗位摘要。用 Markdown 将岗位名称链接至原文。"""
    job = json.loads(row["payload"])
    city = "、".join(x["raw"] for x in job["locations"]) or "城市未注明"
    experience = (job.get("experience") or {}).get("raw") or []
    exp = experience[0] if experience else "经验未注明"
    published = ""
    if date := job.get("published_at"):
        try:
            published = datetime.fromisoformat(date[:10]).strftime(" · 发布于%m月%d日")
        except ValueError:
            pass
    description = job.get("responsibilities") or job.get("requirements") or ""
    lines = [
        re.sub(r"^\s*\d+[.、．)]\s*", "", line).strip(" ；;。") for line in description.splitlines()
    ]
    summary = "；".join(line for line in lines if line) or "详见职位原文"
    url = job["canonical_url"].replace("(", "%28").replace(")", "%29").replace(" ", "%20")
    title = literal(job["title"])
    company = literal(job["company"])
    heading = (
        f"**{company}** · [{title}]({url})\n\n"
        f"📍 {literal(city)} · **经验** {literal(exp)}{published}\n\n> "
    )
    room = min(110, max(0, budget - len(heading)))
    excerpt = summary if len(summary) <= room else summary[: max(0, room - 1)] + "…"
    if len(summary) > room:
        boundary = max(excerpt.rfind("；"), excerpt.rfind("。"))
        if boundary >= 38:
            excerpt = excerpt[:boundary] + "。"
    result = heading + literal(excerpt)
    if len(result) > budget:
        compact = f"**{company}** · [{title}]({url})"
        if len(compact) <= budget:
            return compact
        return f"[查看岗位]({url})"
    return result


def digest_message(parts: list[str], *, preview: bool = False, manual: bool = False) -> str:
    """按接收人实际可见的岗位生成标题和分隔线。"""
    if preview:
        label = "岗位预览"
    elif manual:
        label = f"推送 {len(parts)} 个岗位"
    else:
        label = f"新增 {len(parts)} 个岗位"
    return f"🔔 **{label}**\n\n" + "\n\n---\n\n".join(parts)


def batch_parts(
    rows: Iterable[dict], budget: int, max_jobs: int, *, manual: bool = False
) -> Iterator[list[tuple[int, str]]]:
    """按岗位数量、字符预算和标题长度把岗位拆成多条不超限的汇总。"""
    parts: list[tuple[int, str]] = []
    for row in rows:
        part = render(row, budget - 32)
        if parts and (
            len(parts) >= max_jobs
            or len(digest_message([text for _, text in parts] + [part], manual=manual)) > budget
        ):
            yield parts
            parts = []
        parts.append((row["id"], part))
    if parts:
        yield parts

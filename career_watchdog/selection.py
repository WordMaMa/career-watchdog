"""在有限的列表窗口内排序，只为入选岗位读取详情。"""

from collections.abc import Callable
from dataclasses import dataclass
from urllib.parse import urljoin

from playwright.sync_api import Page

from .matching import Profile, evaluate
from .normalize import Listing, normalize
from .settings import Settings
from .sources import (
    Restricted,
    Rules,
    advance,
    detail_record,
    linked,
    listing,
    navigate,
    page_info,
    summaries,
)


@dataclass
class Candidate:
    page: int
    index: int
    row: dict
    score: int


def select_jobs(
    page: Page,
    site: dict,
    rules: Rules,
    union: Profile | None,
    settings: Settings,
    checkpoint: Callable[[], None],
    progress: Callable[..., None],
    known: Callable[[str], bool],
) -> tuple[list[dict], int, int | None, bool]:
    """列表摘要按命中度、日期和原顺序择优，严格限制详情数量。"""
    limit = site["job_limit"]
    window = limit * (3 if union else 1)
    candidates = []
    signatures = []
    while True:
        checkpoint()
        number = len(signatures) + 1
        progress(message=f"正在读取第 {number} 页", pages=number)
        signature, total, more = page_info(page, site, rules)
        if signature in signatures or (total and (number > total or (number < total and not more))):
            raise ValueError("列表重复或分页不完整")
        signatures.append(signature)
        rows = summaries(page, rules)
        if not rows:
            raise ValueError("岗位列表为空，请检查定位规则")
        for index, row in enumerate(rows):
            if linked(row):
                row = dict(row, url=urljoin(page.url, row["url"]))
            score = 0
            if union:
                item = Listing(**(row | {"url": site["url"]}))
                brief = normalize(site, item, "preview")
                brief["skills"] = [item.title, item.category, item.department]
                score = evaluate(brief, union, settings)["score"] or 0
            candidates.append(Candidate(number, index, row, score))
        progress(scanned=len(candidates), total=total)
        if not more or len(candidates) >= window:
            break
        checkpoint()
        advance(page, rules, signature)

    candidates.sort(key=lambda c: (c.score, c.row.get("updated_at") or ""), reverse=True)
    selected = candidates[:limit]
    # 有些列表只能通过点击标题获得岗位链接。按原页顺序回访并复核标题，避免列表变化时错配。
    popups = sorted((c for c in selected if not linked(c.row)), key=lambda c: c.page)
    if popups and popups[0].page != number:
        checkpoint()
        navigate(page, site["url"])
        number = 1
    checked_page = 0
    resolved = {}
    progress(message="正在确认岗位链接", selected=len(selected))
    for c in popups:
        checkpoint()
        if checked_page != c.page:
            while number < c.page:
                checkpoint()
                signature, _, _ = page_info(page, site, rules)
                advance(page, rules, signature)
                number += 1
            if page_info(page, site, rules)[0] != signatures[number - 1]:
                raise ValueError("列表已变化，请重新同步")
            current = summaries(page, rules)
            checked_page = number
        if c.index >= len(current) or current[c.index]["title"] != c.row["title"]:
            raise ValueError("岗位顺序已变化，请重新同步")
        resolved[c.page, c.index] = listing(page, site, rules, c.index, c.row)
        progress(message=f"正在确认岗位链接 {len(resolved)} / {len(popups)}")

    jobs = {}
    for index, c in enumerate(selected, 1):
        checkpoint()
        progress(message=f"正在读取岗位 {index} / {len(selected)}")
        item = resolved.get((c.page, c.index)) or listing(page, site, rules, c.index, c.row)
        identity = rules.identity(item.url)
        if identity in jobs:
            raise ValueError("岗位编号重复，请核对来源规则")
        unavailable = False
        if not known(identity):
            try:
                detail_record(page, site, rules, item)
            except Restricted:
                raise
            except Exception:
                checkpoint()
                unavailable = True
        jobs[identity] = normalize(site, item, identity, unavailable)
        progress(collected=len(jobs))
    checkpoint()
    return list(jobs.values()), len(signatures), total, more or len(candidates) > limit

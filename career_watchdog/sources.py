"""按声明式规则读取公开招聘页面。"""

import ipaddress
import os
import re
import socket
import sys
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from functools import lru_cache
from pathlib import Path
from urllib.parse import parse_qs, urlencode, urljoin, urlsplit, urlunsplit

from playwright.sync_api import Error as BrowserError
from playwright.sync_api import Page, Response, Route, sync_playwright
from pydantic import Field, model_validator

from .normalize import Listing, normalize
from .settings import Input


class Rules(Input):
    cards: str = Field(min_length=1)
    title: str = Field(min_length=1)
    link: str = ""
    location: str = ""
    category: str = ""
    department: str = ""
    experience: str = ""
    salary: str = ""
    display_id: str = ""
    published_at: str = ""
    updated_at: str = ""
    next_page: str = ""
    id_query: str = ""
    path_index: int = Field(default=-1, ge=-10, le=10)
    responsibilities: str = ""
    requirements: str = ""

    @model_validator(mode="after")
    def validate_selectors(self):
        for value in self.model_dump().values():
            if isinstance(value, str) and (
                len(value) > 250
                or re.search(r"[{};\\\n]|>>|javascript:|xpath=|:has-text", value, re.I)
            ):
                raise ValueError("仅支持简单 CSS 定位规则")
        return self

    def identity(self, url: str) -> str:
        u = urlsplit(url)
        if self.id_query:
            key = parse_qs(u.query).get(self.id_query, [""])[0]
        else:
            try:
                key = u.path.strip("/").split("/")[self.path_index]
            except IndexError:
                key = ""
        if not re.fullmatch(r"[\w.-]{1,160}", key):
            raise ValueError("无法确认岗位编号")
        return key


BUILTINS = {
    "tencent": (
        "腾讯",
        "社招",
        "https://careers.tencent.com/search.html?query=at_1",
        Rules(
            cards=".recruit-list",
            title=".job-recruit-title",
            location=".job-recruit-location",
            department=".recruit-tips span:nth-child(1)",
            category=".recruit-tips span:nth-child(3)",
            experience=".recruit-tips span:nth-child(5)",
            next_page=".page-list .next",
            id_query="postId",
        ),
    ),
    "bytedance": (
        "字节跳动",
        "社招",
        "https://jobs.bytedance.com/experienced/position",
        Rules(
            cards='.positionList-content a[href*="/experienced/position/"][href*="/detail"]',
            title=".positionItem-title-text",
            location=".positionItem-subTitle span:first-child",
            category=".positionItem-subTitle > span:nth-of-type(3)",
            display_id=".positionItem-subTitle > span:last-child",
            path_index=-2,
            next_page=".atsx-pagination-next",
        ),
    ),
    "alibaba": (
        "阿里巴巴",
        "淘天集团",
        "https://talent.alibaba.com/off-campus/position-list?lang=zh&urlData=%7B%22circleCodes%22%3A%5B%2260001%22%5D%2C%22regions%22%3A%5B%5D%2C%22urlSearch%22%3A%22%22%2C%22pageIndex%22%3A1%7D",
        Rules(
            cards=".lDOITgXtGWpYKcIGbvzvn > div",
            title="div:first-child > div",
            location='[role="gridcell"] > div:last-child',
            category='[role="gridcell"] > div:nth-child(2)',
            next_page=".next-pagination .next-next",
            id_query="positionId",
        ),
    ),
}
ASSETS = {
    "tencent": {
        "cdn.multilingualres.hr.tencent.com",
        "careers.tencent.com",
        "api-careers.tencent.com",
    },
    "bytedance": {"lf-package-cn.feishucdn.com", "jobs.bytedance.com"},
    "alibaba": {"g.alicdn.com", "o.alicdn.com", "lang.alicdn.com", "talent.alibaba.com"},
}


class Restricted(ValueError):
    """遇到访问限制时必须暂停当前来源。"""


def detail_url(url: str, host: str) -> str:
    public_url(url, host)
    parsed = urlsplit(url)
    query = parse_qs(parsed.query)
    if host != "talent.alibaba.com" or "positionDetailUrl" not in query:
        return url
    target = urljoin(url, query["positionDetailUrl"][0])
    public_url(target, host)
    dest = urlsplit(target)
    fields = parse_qs(dest.query)
    if dest.path != "/off-campus/position-detail" or not fields.get("positionId"):
        raise ValueError("详情跳转地址无效")
    fields.setdefault("lang", query.get("lang", ["zh"]))
    return urlunsplit(dest._replace(query=urlencode(fields, doseq=True), fragment=""))


def public_url(url: str, host: str | None = None) -> str:
    u = urlsplit(url)
    name = u.hostname
    if (
        u.scheme != "https"
        or not name
        or u.port not in (443, None)
        or u.username is not None
        or "\\" in url
        or (host and name != host)
        or not re.fullmatch(r"[a-z0-9.-]+\.[a-z]{2,}", name)
        or any(
            k.lower() in {"token", "key", "access_token", "password", "session", "auth", "api_key"}
            for k in parse_qs(u.query)
        )
    ):
        raise ValueError("仅支持同一公开招聘网站的 HTTPS 地址")
    return name


@lru_cache(maxsize=256)
def check_host(host: str, bucket: int) -> None:
    addresses = socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)
    if not addresses or any(not ipaddress.ip_address(a[4][0]).is_global for a in addresses):
        raise ValueError("仅支持公网招聘网站")


@contextmanager
def browser_page(site: dict, alive: Callable[[], bool]) -> Iterator[Page]:
    host = public_url(site["url"], site["host"])
    check_host(host, int(time.monotonic() // 30))
    allowed = {host} | ASSETS.get(site["site_key"], set())

    def access(route: Route) -> None:
        request = route.request
        try:
            name = public_url(request.url)
            if name not in allowed or request.resource_type in {"media", "font", "image"}:
                return route.abort()
            if request.is_navigation_request() and name != host:
                return route.abort()
            if request.method not in {"GET", "HEAD", "OPTIONS"} and (
                site["site_key"] not in BUILTINS or request.method != "POST"
            ):
                return route.abort()
            check_host(name, int(time.monotonic() // 30))
            if not alive():
                return route.abort()
        except (ValueError, OSError):
            return route.abort()
        return route.continue_()

    with sync_playwright() as pw:
        channel = os.getenv("CAREER_WATCHDOG_BROWSER") or None
        if (
            not channel
            and sys.platform == "win32"
            and Path(
                os.getenv("ProgramFiles(x86)", "") + "/Microsoft/Edge/Application/msedge.exe"
            ).is_file()
        ):
            channel = "msedge"
        browser = pw.chromium.launch(channel=channel, headless=True)
        try:
            context = browser.new_context(
                locale="zh-CN", accept_downloads=False, service_workers="block"
            )
            context.route("**/*", access)
            context.route_web_socket("**/*", lambda ws: ws.close())
            context.set_default_timeout(12000)
            page = context.new_page()
            if site["site_key"] == "bytedance":
                watch_job_dates(page)
                page.add_locator_handler(
                    page.locator(".hire-ai-assistant-guide-cn-close"), lambda close: close.click()
                )
            navigate(page, site["url"])
            yield page
        finally:
            browser.close()


def navigate(page: Page, url: str) -> None:
    r = page.goto(url, wait_until="domcontentloaded", timeout=25000)
    if not r or r.status in {401, 403, 429}:
        raise Restricted("来源访问受限，已暂停")
    if not r.ok:
        raise ValueError("招聘页面暂时不可用")


def page_info(page: Page, site: dict, rules: Rules) -> tuple[str, int | None, bool]:
    key = site["site_key"]
    if re.search(r"/(login|captcha)(/|\?|$)", page.url):
        raise Restricted("页面需要登录或验证")
    page.locator(rules.cards).first.wait_for(state="visible", timeout=20000)
    if key == "alibaba":
        page.locator('[role="treeitem"][aria-label="淘天集团"][aria-checked="true"]').wait_for()
        page.locator(".next-pagination-display").first.wait_for()
    text = page.locator("body").inner_text()
    if key == "tencent" and "社招" not in page.locator(".label-link").all_inner_texts():
        raise ValueError("社招筛选未生效")
    if key == "alibaba" and ("60001" not in page.url or "在招职位" not in text):
        raise ValueError("淘天范围未确认")
    if key == "bytedance" and "/experienced/" not in page.url:
        raise ValueError("社招入口已变化")
    total = None
    if key == "alibaba":
        m = re.search(
            r"\d+\s*/\s*(\d+)", page.locator(".next-pagination-display").first.inner_text()
        )
        total = int(m[1]) if m else None
    elif key in BUILTINS:
        m = re.search(r"共\s*([\d,]+)\s*职位|开启新的工作[（(]([\d,]+)", text)
        total = (int((m[1] or m[2]).replace(",", "")) + 9) // 10 if m else None
    if key in BUILTINS and not total:
        raise ValueError("列表总数待核实")
    nxt = page.locator(rules.next_page).first if rules.next_page else None
    more = bool(
        nxt
        and nxt.count()
        and nxt.is_visible()
        and nxt.is_enabled()
        and "disabled" not in (nxt.get_attribute("class") or "")
        and nxt.get_attribute("aria-disabled") != "true"
    )
    return page.locator(rules.cards).first.inner_text(), total, more


def advance(page: Page, rules: Rules, signature: str) -> None:
    button = page.locator(rules.next_page).first
    button.scroll_into_view_if_needed()
    button.click(timeout=6500)
    page.wait_for_function(
        """([selector,prev])=>{const first=document.querySelector(selector);
        return first && first.innerText.trim() && first.innerText!==prev}""",
        arg=[rules.cards, signature],
    )
    page.wait_for_timeout(450)


def byte_dates(payload: dict) -> dict[str, str]:
    """仅解析字节当前列表及主岗位的发布时间，不读取推荐列表或创建时间。"""
    data = payload.get("data") if isinstance(payload, dict) else None
    if not isinstance(data, dict) or payload.get("code", 0) not in (0, "0"):
        return {}
    rows = data.get("job_post_list")
    result = {}
    for row in rows if isinstance(rows, list) else [data.get("job_post_detail")]:
        if not isinstance(row, dict):
            continue
        identity = str(row.get("id", ""))
        stamp = str(row.get("publish_time", ""))
        if not identity.isdigit() or not re.fullmatch(r"\d{10}|\d{13}", stamp):
            continue
        seconds = int(stamp[:10])
        if not 946684800 <= seconds < 4102444800:
            continue
        result[identity] = (
            datetime.fromtimestamp(seconds, timezone(timedelta(hours=8)))
            .replace(tzinfo=None)
            .isoformat()
        )
    return result


def watch_job_dates(page: Page) -> None:
    """只暂存本页自动发起的公开岗位响应，在页面加载完成后读取。"""
    pending: list[Response] = []
    page.job_date_responses = pending

    def capture(response: Response) -> None:
        url = urlsplit(response.url)
        if (
            response.ok
            and url.hostname == "jobs.bytedance.com"
            and re.fullmatch(r"/api/v1/(?:search/job/posts|job/posts/\d+)/?", url.path)
        ):
            pending.append(response)

    page.on("response", capture)


def read_job_dates(page: Page) -> dict[str, str]:
    """单个响应缺失或解析失败不阻断岗位收录。"""
    pending = getattr(page, "job_date_responses", [])
    results = {}
    responses = pending.copy()
    pending.clear()
    for response in responses:
        try:
            results.update(byte_dates(response.json()))
        except (BrowserError, ValueError):
            continue
    return results


def jd_update(text: str) -> str | None:
    """只读取详情顶部的更新日期，避免误用正文或推荐岗位中的日期。"""
    header = re.split(
        r"(?:岗位|职位|工作)(?:职责|描述|要求)|相关职位|推荐职位|相关推荐|你可能有兴趣",
        text,
        maxsplit=1,
    )[0]
    match = re.search(r"更新于[\s：:]*(20\d{2}[-./年]\d{1,2}[-./月]\d{1,2})(?!\d)", header[:1500])
    return parse_date(match[1]) if match else None


def summaries(page: Page, rules: Rules) -> list[dict]:
    """先读取列表可见字段，不打开详情或弹窗。"""
    fields = {
        k: getattr(rules, k)
        for k in (
            "title",
            "location",
            "category",
            "department",
            "experience",
            "salary",
            "display_id",
            "published_at",
            "updated_at",
        )
    }
    cards = page.locator(rules.cards)
    raw = cards.evaluate_all(
        """(nodes,{fields,link})=>nodes.map(card=>{
        const obj={};
        for(const [key,sel] of Object.entries(fields)){
          if(sel) obj[key]=(sel===':scope'?card:card.querySelector(sel))?.innerText?.trim() || '';
        }
        obj.published_at ||= card.innerText.match(/(?:发布(?:时间|日期|于)?|上架时间)[：:\\s]*(20\\d{2}[-./年]\\d{1,2}[-./月]\\d{1,2})/)?.[1] || '';
        if(!obj.published_at) obj.updated_at ||= card.innerText.match(/20\\d{2}[-./年]\\d{1,2}[-./月]\\d{1,2}/)?.[0] || '';
        obj.url=(link?card.querySelector(link):card)?.getAttribute('href')||'';
        return obj
    })""",
        {"fields": fields, "link": rules.link},
    )
    dates = read_job_dates(page)
    for row in raw:
        for field in ("published_at", "updated_at"):
            row[field] = parse_date(row.get(field) or "")
        if dates and linked(row):
            try:
                identity = rules.identity(urljoin(page.url, row["url"]))
            except ValueError:
                continue
            row["published_at"] = dates.get(identity) or row["published_at"]
    return raw


def parse_date(value: str) -> str | None:
    """校验来源日期并转换为统一格式。"""
    date = re.search(r"(20\d{2})[-./年](\d{1,2})[-./月](\d{1,2})(?:[ T](\d{1,2}):(\d{2}))?", value)
    if date:
        try:
            return datetime(*(int(v or 0) for v in date.groups())).isoformat()
        except ValueError:
            pass
    return None


def linked(row: dict) -> bool:
    """判断当前摘要是否可以直接解析详情链接。"""
    return bool(row["url"] and not row["url"].startswith(("javascript:", "#")))


def listing(page: Page, site: dict, rules: Rules, i: int, row: dict) -> Listing:
    """仅为入选的条目解析同站链接，弹窗型网站需回到原页。"""
    row = row.copy()
    if linked(row):
        url = urljoin(page.url, row["url"])
    elif site["site_key"] in {"tencent", "alibaba"}:
        cards = page.locator(rules.cards)
        with page.expect_popup(timeout=9000) as info:
            cards.nth(i).locator(rules.title).first.click()
        detail = info.value
        try:
            detail.wait_for_url(
                lambda target: (
                    rules.id_query in parse_qs(urlsplit(target).query)
                    or "positionDetailUrl" in parse_qs(urlsplit(target).query)
                ),
                wait_until="commit",
            )
            url = detail_url(detail.url, site["host"])
        finally:
            detail.close()
    else:
        raise ValueError("岗位缺少公开详情链接")
    public_url(url, site["host"])
    row["url"] = url
    row["display_id"] = re.sub(r"^职位\s*ID[：:]\s*", "", row.get("display_id", ""))
    return Listing(**row)


def records(page: Page, site: dict, rules: Rules, limit: int = 0) -> Iterator[Listing]:
    """按页面顺序提供验证样本。"""
    for i, row in enumerate(summaries(page, rules)[: limit or None]):
        yield listing(page, site, rules, i, row)


def detail_record(page: Page, site: dict, rules: Rules, item: Listing) -> Listing:
    key = site["site_key"]
    tab = page.context.new_page()
    try:
        if key == "bytedance":
            watch_job_dates(tab)
            item.updated_at = None
        if key in {"tencent", "alibaba"}:
            item.published_at = None
        navigate(tab, item.url)
        public_url(tab.url, site["host"])
        if rules.identity(detail_url(tab.url, site["host"])) != rules.identity(item.url):
            raise ValueError("详情编号不一致")
        builtin_fields = key in BUILTINS and not (rules.requirements or rules.responsibilities)
        if builtin_fields:
            tab.get_by_text(re.compile(r"^(岗位|职位|工作)要求[：:]?$")).first.wait_for()
        text = tab.locator("body").inner_text()
        if key in {"tencent", "alibaba"}:
            item.published_at = jd_update(text)
            if item.published_at:
                item.updated_at = item.published_at
        elif key == "bytedance":
            item.published_at = (
                read_job_dates(tab).get(rules.identity(item.url)) or item.published_at
            )
        elif not item.published_at:
            stamp = re.search(
                r"发布(?:时间|日期|于)?[：:\s]*(20\d{2}[-./年]\d{1,2}[-./月]\d{1,2})", text[:1500]
            )
            if stamp:
                item.published_at = parse_date(stamp[1])
        if builtin_fields:
            main = re.split(r"相关职位|推荐职位|相关推荐|你可能有兴趣", text)[0]
            fields = re.split(r"(?:岗位|职位)(?:职责|描述|要求)[：:]?", main)
            if len(fields) < 3:
                raise ValueError("详情字段待核实")
            if site["site_key"] == "alibaba":
                match = re.search(r"(?<!\d)\d{1,2}\s*年", fields[0])
                if match:
                    item.experience = match[0]
            item.responsibilities = fields[1].strip()[:6000]
            item.requirements = re.split(
                r"立即申请|立即投递|申请职位|分享岗位|关注我们", fields[2]
            )[0].strip()[:6000]
        else:
            for k in ("responsibilities", "requirements"):
                selector = getattr(rules, k)
                if selector:
                    setattr(item, k, tab.locator(selector).first.inner_text().strip()[:6000])
        if not item.requirements and not item.responsibilities:
            raise ValueError("详情页无有效内容")
        return item
    finally:
        tab.close()


def collect(
    page: Page, site: dict, rules: Rules, known: Callable[[str], bool], limit: int = 0
) -> list[dict]:
    result = []
    for item in records(page, site, rules, limit):
        identity = rules.identity(item.url)
        if site["site_key"] not in BUILTINS and (not site["baseline"] or known(identity)):
            result.append(normalize(site, item, identity))
            continue
        try:
            detail_record(page, site, rules, item)
        except Restricted:
            raise
        except Exception:
            if limit:
                raise ValueError("详情验证失败，请检查字段和访问状态") from None
            result.append(normalize(site, item, identity, True))
            continue
        result.append(normalize(site, item, identity))
    return result

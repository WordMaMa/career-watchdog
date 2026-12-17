"""将各来源的公开信息转换为统一的岗位记录。"""

import re
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from .settings import Input

PROVINCES = {
    "广东": "广州 深圳 珠海 佛山 东莞 中山 惠州",
    "浙江": "杭州 宁波",
    "江苏": "南京 苏州 无锡",
    "四川": "成都",
    "湖北": "武汉",
    "陕西": "西安",
    "福建": "厦门 福州",
    "湖南": "长沙",
    "安徽": "合肥",
    "山东": "济南 青岛",
    "河南": "郑州",
}
NUMBER = {
    "一": 1,
    "两": 2,
    "二": 2,
    "三": 3,
    "四": 4,
    "五": 5,
    "六": 6,
    "七": 7,
    "八": 8,
    "九": 9,
    "十": 10,
}


class Listing(Input):
    title: str
    url: str
    location: str = ""
    department: str = ""
    category: str = ""
    experience: str = ""
    salary: str = ""
    display_id: str = ""
    responsibilities: str = ""
    requirements: str = ""
    published_at: str | None = None
    updated_at: str | None = None


def clean_url(url: str) -> str:
    u = urlsplit(url)
    pairs = [
        (k, v)
        for k, v in parse_qsl(u.query, keep_blank_values=True)
        if not k.startswith("utm_") and k not in {"from", "track_id", "ref"}
    ]
    return urlunsplit((u.scheme, u.netloc, u.path, urlencode(sorted(pairs)), ""))


def experience(rows: list[str]) -> dict:
    values = {}
    unlimited = False
    for text in rows:
        for m in re.finditer(
            r"(\d{1,2}|[一两二三四五六七八九十])(?:\s*[-~至–]\s*(\d+))?\s*年(?:及以上|以上|工作经验|经验|起)?",
            text,
        ):
            if m.start() and text[m.start() - 1].isdigit():
                continue
            tail = text[m.end() : m.end() + 15]
            if "优先" in tail or (
                text == rows[-1] and not re.search("经验|以上|工作|经历", m.group() + tail)
            ):
                continue
            low = 12 * int(NUMBER.get(m[1], m[1]))
            high = 12 * int(m[2]) if m[2] else None
            if high is not None and high < low:
                raise ValueError("经验区间无效")
            values.setdefault(low, (high, m.group()))
            break
        unlimited |= "经验不限" in text or text == "不限"
    conflict = len(values) > 1 or bool(values and unlimited)
    state = (
        "conflict" if conflict else "range" if values else "unlimited" if unlimited else "unknown"
    )
    low = next(iter(values)) if state == "range" else None
    return {
        "state": state,
        "min_months": low,
        "max_months": values[low][0] if low is not None else None,
        "raw": [x[1] for x in values.values()] + (["不限"] if unlimited else []),
    }


def salary(text: str) -> dict:
    result = dict(
        state="negotiable" if "面议" in text else "unknown",
        raw=text or None,
        currency=None,
        period=None,
        min_minor=None,
        max_minor=None,
        tax_basis=None,
        pay_months=None,
    )
    m = re.search(r"(\d+(?:\.\d+)?)\s*([kK万]?)\s*[-~至]\s*(\d+(?:\.\d+)?)\s*([kK万元])", text)
    if m and not re.search("美元|港币|USD|HKD", text):

        def amount(n: str, unit: str) -> int:
            return round(float(n) * {"k": 100000, "万": 1000000, "元": 100}[unit.lower()])

        low, high = amount(m[1], m[2] or m[4]), amount(m[3], m[4])
        if high < low:
            raise ValueError("薪资区间无效")
        period = next(
            (
                v
                for k, v in [("年", "year"), ("月", "month"), ("天", "day"), ("时", "hour")]
                if k in text
            ),
            None,
        )
        if period:
            extra = re.search(r"(\d+)薪", text)
            result.update(
                state="range",
                currency="CNY",
                period=period,
                min_minor=low,
                max_minor=high,
                tax_basis="gross" if "税前" in text else "net" if "税后" in text else None,
                pay_months=int(extra[1]) if extra else None,
            )
    return result


def normalize(site: dict, item: Listing, external_id: str, unavailable: bool = False) -> dict:
    if (
        not item.title
        or not external_id.strip()
        or urlsplit(item.url).hostname != site["host"]
        or urlsplit(item.url).scheme != "https"
    ):
        raise ValueError("缺少标题、稳定编号或有效岗位原链")
    locations = []
    for city in dict.fromkeys(filter(None, re.split(r"[,，、/|\s]+", item.location))):
        province = next((k for k, v in PROVINCES.items() if city.rstrip("市") in v.split()), None)
        locations.append(dict(raw=city, city=city, province=province))
    exp = experience([item.experience, item.requirements])
    if not exp["raw"] and item.experience:
        exp["raw"] = [item.experience]
    key = site["site_key"]
    industry = "互联网" if site.get("builtin") else None
    evidence = [
        dict(field="experience", source=origin, quote=value[:300])
        for origin, value in [("list", item.experience), ("detail", item.requirements)]
        if value
    ]
    if industry:
        evidence.append(dict(field="industry", source="mapping", quote="首批互联网公司 · v1"))
    state = (
        "complete"
        if item.requirements or item.responsibilities
        else "unavailable"
        if unavailable
        else "list_only"
    )
    return dict(
        schema_version=1,
        site_key=key,
        external_id=external_id,
        display_id=item.display_id or None,
        original_url=item.url,
        canonical_url=clean_url(item.url),
        title=item.title,
        company=site["company"],
        group="淘天集团" if key == "alibaba" and "60001" in site["url"] else None,
        department=item.department or None,
        team=item.title.rsplit("-", 1)[-1].strip()
        if key == "bytedance" and "-" in item.title
        else None,
        category=item.category or None,
        hiring_type="社招" if industry else None,
        industry=industry,
        locations=locations,
        experience=exp,
        salary=salary(item.salary),
        detail_state=state,
        responsibilities=item.responsibilities or None,
        requirements=item.requirements or None,
        published_at=item.published_at,
        updated_at=item.updated_at,
        evidence=evidence,
    )

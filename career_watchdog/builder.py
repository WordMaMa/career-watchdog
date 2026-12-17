"""生成版本化的定位规则和适配器，运行时只使用校验后的规则。"""

import difflib
import json
import re
from pathlib import Path

from bs4 import BeautifulSoup

from .ai import Models, ask, candidates, redact
from .settings import save_json
from .sources import (
    Restricted,
    Rules,
    advance,
    browser_page,
    collect,
    navigate,
    page_info,
    public_url,
    records,
)
from .storage import Store, digest, dump, now


def sample(page) -> str:
    page.wait_for_timeout(1500)
    return redact(
        page.evaluate("""()=>{let clone=document.body.cloneNode(true);
      clone.querySelectorAll('script,style,svg,form,input,iframe,img,noscript').forEach(n=>n.remove());
      clone.querySelectorAll('*').forEach(n=>[...n.attributes].forEach(a=>{
      if(!['class','role','href','aria-label'].includes(a.name)) n.removeAttribute(a.name)
      else if(a.name==='href') n.setAttribute('href',a.value.split('?')[0]);}));
      return clone.innerHTML.replace(/\\s+/g,' ').slice(0,15000)}""")
    )


def adapter_source(rules: dict) -> str:
    return (
        "from career_watchdog.sources import Rules, records, detail_record\n\nRULES = Rules.model_validate_json("
        + repr(dump(rules))
        + ")\n\ndef list_page(page, site):\n    return records(page, site, RULES)\n"
        + "\ndef read_detail(page, site, item):\n    return detail_record(page, site, RULES, item)\n"
    )


def bundle(root: Path, key: str, version: int, rules: dict, report: dict) -> None:
    folder = root / "adapters/generated" / key / f"v{version:03}"
    folder.mkdir(parents=True, exist_ok=True)
    source = adapter_source(rules)
    compile(source, "adapter.py", "exec")
    (folder / "adapter.py").write_text(source, encoding="utf8")
    save_json(folder / "manifest.json", dict(version=version, site_key=key, digest=digest(rules)))
    save_json(folder / "rules.json", rules)
    save_json(folder / "report.json", report)
    if report.get("samples"):
        save_json(
            folder / "fixtures" / "identities.json",
            {row["url"]: row["id"] for row in report["samples"]},
        )
        (folder / "test_adapter.py").write_text(
            "import json\nfrom pathlib import Path\nfrom career_watchdog.sources import Rules\n\n"
            "def test_identity():\n"
            "    root = Path(__file__).parent\n"
            "    rules = Rules.model_validate_json((root / 'rules.json').read_bytes())\n"
            "    for url, expected in json.loads((root / 'fixtures/identities.json').read_bytes()).items():\n"
            "        assert rules.identity(url) == expected\n",
            encoding="utf8",
        )


class Builder:
    def __init__(self, store: Store, root: Path):
        self.store = store
        self.root = root

    def versions(self, key: str) -> list[dict]:
        rows = self.store.read(
            "SELECT * FROM adapter_versions WHERE site_key=? ORDER BY version DESC", (key,)
        )
        for row in rows:
            row["report"] = json.loads(row["report"] or "{}")
            row["rules"] = json.loads(row["rules"])
        return rows

    def activate(self, key: str, version: int) -> None:
        with self.store.open(True) as db:
            row = db.execute(
                """SELECT * FROM adapter_versions JOIN sites USING(site_key)
                WHERE site_key=? AND version=? AND state='verified' AND NOT blocked""",
                (key, version),
            ).fetchone()
            if not row or row["digest"] != digest(json.loads(row["rules"])):
                raise ValueError("未通过验证或版本内容已变化")
            if db.execute(
                "SELECT 1 FROM runs JOIN scopes ON scopes.id=runs.scope WHERE site_key=? AND status='running'",
                (key,),
            ).fetchone():
                raise ValueError("该站仍有运行中的检查")
            if not row["builtin"] or version != 1:
                path = self.root / "adapters/generated" / key / f"v{version:03}" / "rules.json"
                if (
                    not path.exists()
                    or digest(json.loads(path.read_text(encoding="utf8"))) != row["digest"]
                    or not path.with_name("adapter.py").is_file()
                    or path.with_name("adapter.py").read_text(encoding="utf8")
                    != adapter_source(json.loads(row["rules"]))
                ):
                    raise ValueError("版本文件缺失或已变化")
            db.execute("UPDATE adapter_versions SET active=0 WHERE site_key=?", (key,))
            db.execute(
                "UPDATE adapter_versions SET active=1 WHERE site_key=? AND version=?",
                (key, version),
            )

    def add(self, company: str, url: str, focus: str) -> int:
        host = public_url(url)
        key = "site_" + digest(host)[:14]
        previous = next((s for s in self.store.sites() if s["host"] == host), None)
        if previous:
            if previous["blocked"]:
                raise ValueError("请先解除整站屏蔽")
            key = previous["site_key"]
            if previous["builtin"] and previous["url"] != url:
                raise ValueError("内置网站仅支持已核验的原始筛选地址")
        self.store.register(key, company, host, url, focus[:100])
        return next(s["id"] for s in self.store.sites() if s["url"] == url)

    def verify(self, site: dict, rules: Rules) -> dict:
        site = {**site, "baseline": 1}
        pages = 1
        with browser_page(site, lambda: self.store.enabled(site, True)) as page:
            signature, total, more = page_info(page, site, rules)
            html = page.locator("body").inner_html()
            cards = BeautifulSoup(html, "html.parser").select(rules.cards)
            if not cards or (rules.title != ":scope" and not cards[0].select_one(rules.title)):
                raise ValueError("离线回放无法确认列表标题")
            if (
                not more
                and total is None
                and page.get_by_text(re.compile(r"^(下一页|Next|Next page)$", re.I)).count()
            ):
                raise ValueError("页面存在分页提示，请核对下一页按钮")
            jobs = collect(page, site, rules, lambda _: False, 3)
            if more:
                advance(page, rules, signature)
                after, _, _ = page_info(page, site, rules)
                if after == signature:
                    raise ValueError("翻页未生效")
                second = next(records(page, site, rules, 1))
                if rules.identity(second.url) in {j["external_id"] for j in jobs}:
                    raise ValueError("相邻页面首条岗位重复，需核实分页")
                pages += 1
            elif total and total > 1:
                raise ValueError("下一页未找到")
            if not jobs or len({j["external_id"] for j in jobs}) != len(jobs):
                raise ValueError("岗位编号重复或样例不足")
        import sqlite3

        db = sqlite3.connect(":memory:")
        try:
            db.execute(
                "CREATE TABLE sample(id TEXT PRIMARY KEY,payload TEXT CHECK(json_valid(payload)))"
            )
            for _ in range(2):
                count = db.executemany(
                    "INSERT OR IGNORE INTO sample VALUES(?,?)",
                    [(j["external_id"], dump(j)) for j in jobs],
                ).rowcount
            if count:
                raise ValueError("样本重复入库")
        finally:
            db.close()
        return {
            "pages": pages,
            "total": total,
            "duplicates": count,
            "samples": [
                {
                    "title": j["title"],
                    "id": j["external_id"],
                    "url": j["canonical_url"],
                    "location": "、".join(x["raw"] for x in j["locations"]),
                }
                for j in jobs
            ],
        }

    def generate(self, scope: int, focus: str, model: Models) -> dict:
        site = self.store.scope(scope)
        if not self.store.enabled(site, True) or not candidates(model, "adapter"):
            raise ValueError("请检查站点状态和模型设置")
        key = site["site_key"]
        with browser_page(site, lambda: self.store.enabled(site, True)) as page:
            structure = sample(page)
        old = site["rules"]
        versions = self.versions(key)
        version = versions[0]["version"] + 1 if versions else 1
        prior = versions[0]["report"].get("error", "") if versions else ""
        rules = {}
        state = "failed"
        report = {}
        attempts = 0
        detail_structure = ""
        for _ in range(3):
            attempts += 1
            if not self.store.enabled(site, True):
                raise ValueError("任务已取消")
            data = ask(
                model,
                "adapter",
                "只生成 CSS 选择器 JSON，字段如下 "
                + ", ".join(Rules.model_fields)
                + "。cards 定位岗位卡片，title、link、location 等相对卡片，link 必须为详情 a 标签，卡片本身是 a 时留空。published_at 为发布时间，updated_at 为更新时间，无对应字段则留空。next_page 为下一页按钮。id_query 为详情编号查询参数名，否则 path_index 为整数路径下标。requirements 与 responsibilities 定位详情正文。禁止任何脚本。",
                dict(
                    url=site["url"],
                    focus=redact(focus),
                    html=structure,
                    detail_html=detail_structure,
                    previous=rules or old,
                    error=prior,
                ),
            )
            try:
                candidate = Rules.model_validate(data)
                rules = candidate.model_dump()
                if old and any(old[k] != rules[k] for k in ("path_index", "id_query")):
                    raise ValueError("编号规则改变，需人工核对")
                report = self.verify(site, candidate)
                state = "verified"
                break
            except Exception as error:
                if isinstance(error, Restricted):
                    raise
                prior = str(error)[:100] if type(error) is ValueError else "定位或格式校验失败"
                report = {"error": prior}
                if (
                    prior == "详情验证失败，请检查字段和访问状态"
                    and not detail_structure
                    and attempts < 3
                ):
                    with browser_page(site, lambda: self.store.enabled(site, True)) as page:
                        page_info(page, site, candidate)
                        item = next(records(page, site, candidate, 1))
                        navigate(page, item.url)
                        detail_structure = sample(page)
        if not self.store.enabled(site, True):
            raise ValueError("任务已取消")
        report["attempts"] = attempts
        report["diff"] = "\n".join(
            difflib.unified_diff(
                json.dumps(old, indent=2).splitlines(),
                json.dumps(rules, indent=2).splitlines(),
                lineterm="",
            )
        )
        if rules and not re.fullmatch(r"[a-z0-9_]+", key):
            raise ValueError("站点键无效")
        bundle(self.root, key, version, rules, report)
        self.store.write(
            "INSERT INTO adapter_versions VALUES(?,?,?,?,?,?,?,0)",
            (key, version, state, dump(rules), digest(rules), dump(report), now()),
        )
        if state == "failed":
            raise ValueError(prior)
        return dict(version=version, **report)

import json
from pathlib import Path
from runpy import run_path

import pytest

harness = run_path(str(Path(__file__).resolve().parents[1] / ".agents" / "harness.py"))
is_local = harness["is_local"]
validate = harness["validate"]
validate_designs = harness["validate_designs"]


@pytest.mark.parametrize(
    "name",
    [
        "docs/初步方案.md",
        "Docs/example/README.md",
        ".env",
        ".env.local",
        "config/local.json",
        "logs/service.log",
        ".idea/workspace.xml",
        "data/jobs.sqlite3",
    ],
)
def test_private_paths_are_rejected(name):
    assert is_local(name)


@pytest.mark.parametrize(
    "name", [".env.example", ".agents/rules.md", "config/default.example.json", "requirements.txt"]
)
def test_templates_and_rules_are_allowed(name):
    assert not is_local(name)


def make_index(designs=None, default="apple"):
    """构造包含默认风格的最小索引。"""
    entries = designs if designs is not None else {"apple": entry("apple")}
    return json.dumps({"default": default, "designs": entries}, ensure_ascii=False)


def entry(key, **overrides):
    """构造单个风格条目。"""
    data = {
        "name": key.title(),
        "aliases": [],
        "summary": "测试风格",
        "file": f".agents/designs/{key}/DESIGN.md",
    }
    data.update(overrides)
    return data


def make_design(extra=""):
    """构造带完整头部字段的设计文档。"""
    return f"---\nname: Test\ndescription: 测试文档\n{extra}---\n\n## Overview\n"


def test_designs_accept_default_and_attribution():
    docs = {
        ".agents/designs/apple/DESIGN.md": make_design(),
        ".agents/designs/deepseek/DESIGN.md": make_design(
            "analyzedBy: getdesign.md\nlicense: MIT\n"
        ),
    }
    index = make_index(
        {
            "apple": entry("apple", aliases=["苹果"]),
            "deepseek": entry("deepseek"),
        }
    )
    validate_designs(index, docs.get)


@pytest.mark.parametrize(
    ("index", "message"),
    [
        (make_index(designs={}), "缺少风格列表"),
        (make_index(default="missing"), "默认设计风格"),
        (
            make_index(
                {
                    "apple": entry("apple", aliases=["苹果"]),
                    "claude": entry("claude", aliases=["苹果"]),
                }
            ),
            "别名重复",
        ),
        (
            make_index({"apple": entry("apple", file=".agents/designs/其他/DESIGN.md")}),
            "路径与标识",
        ),
        (make_index({"apple": entry("apple", file="tools/designs/apple/DESIGN.md")}), "路径与标识"),
        (make_index({"apple": entry("apple", name="")}), "缺少字段"),
    ],
)
def test_design_index_rejects_invalid_entries(index, message):
    docs = {
        ".agents/designs/apple/DESIGN.md": make_design(),
        ".agents/designs/claude/DESIGN.md": make_design(),
    }
    with pytest.raises(SystemExit, match=message):
        validate_designs(index, docs.get)


def test_designs_reject_missing_file_and_broken_header():
    index = make_index({"apple": entry("apple"), "claude": entry("claude")})
    with pytest.raises(SystemExit, match="不存在"):
        validate_designs(index, {".agents/designs/apple/DESIGN.md": make_design()}.get)
    docs = {
        ".agents/designs/apple/DESIGN.md": "没有头部声明",
        ".agents/designs/claude/DESIGN.md": make_design("license: MIT\n"),
    }
    with pytest.raises(SystemExit, match="头部声明"):
        validate_designs(index, docs.get)
    docs[".agents/designs/apple/DESIGN.md"] = make_design()
    with pytest.raises(SystemExit, match="署名"):
        validate_designs(index, docs.get)


def test_validate_accepts_chinese_comment_and_log():
    validate(
        "career_watchdog/ai.py",
        '"""模块说明。"""\nimport logging\n\nlogging.getLogger(__name__).info("开始处理 %s", "任务")\n',
    )


@pytest.mark.parametrize(
    ("name", "text", "message"),
    [
        ("README.md", "涉及\u722c虫说明", "项目用语"),
        ("README.md", "<<<<<<< HEAD\n", "合并标记"),
        ("tests/helper.py", '"""中文说明。"""\n', "test_"),
        ("career_watchdog/ai.py", "# english\n", "注释"),
        ("career_watchdog/ai.py", '"""english"""\n', "文档字符串"),
        (
            "career_watchdog/ai.py",
            '"""中文说明。"""\nimport logging\nlogging.getLogger(__name__).info("english")\n',
            "日志模板",
        ),
        (
            "career_watchdog/ai.py",
            '"""中文说明。"""\nimport logging\nmessage = "中文"\n'
            "logging.getLogger(__name__).info(message)\n",
            "固定中文模板",
        ),
        (
            "career_watchdog/ai.py",
            '"""中文说明。"""\nfrom career_watchdog import storage\n',
            "依赖方向",
        ),
    ],
)
def test_validate_rejects_broken_rules(name, text, message):
    with pytest.raises(SystemExit, match=message):
        validate(name, text)


def test_validate_rejects_invalid_json():
    with pytest.raises(json.JSONDecodeError):
        validate("config.json", "{")

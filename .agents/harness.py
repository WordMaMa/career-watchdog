"""检查文件范围、项目用语和 Python 编码规范。"""

import argparse
import ast
import io
import json
import re
import subprocess
import sys
import tokenize
from pathlib import Path, PurePosixPath

FORBIDDEN = re.compile(
    r"\u722c|\u6293\u53d6|\u6252\u53d6|cr[a]wl|sp[i]der|scr[a]p(?:e|ing|y)", re.I
)
PRIVATE = {"logs", "data", "state", ".idea", ".venv", "qr.png", "local.json", "generated"}
HARNESS_DIR = Path(__file__).resolve().parent
ROOT = HARNESS_DIR.parent
DESIGN_INDEX = (HARNESS_DIR / "designs" / "index.json").relative_to(ROOT).as_posix()
DESIGN_PREFIX = PurePosixPath(DESIGN_INDEX).parent


def is_local(name: str) -> bool:
    path = PurePosixPath(name.casefold())
    return (
        path.parts[0] == "docs"
        or bool(PRIVATE.intersection(path.parts))
        or (path.name.startswith(".env") and path.name != ".env.example")
    )


CHINESE = re.compile(r"[\u3400-\u9fff]")
DIRECTIVE = re.compile(r"^#(?:!|.*?coding[:=]| *(?:noqa|type:|fmt:|ruff:|isort:|pragma:))")
LOG_METHODS = {"debug", "info", "warning", "error", "exception", "critical"}


def check_chinese(name: str, text: str, tree: ast.Module) -> None:
    """检查说明文字及应用日志，保留代码工具需要的指令。"""

    def require_chinese(line: int, value: str, kind: str) -> None:
        if not CHINESE.search(value):
            raise SystemExit(f"{name}:{line} {kind}请使用中文")

    for token in tokenize.generate_tokens(io.StringIO(text).readline):
        if token.type == tokenize.COMMENT and not DIRECTIVE.match(token.string):
            require_chinese(token.start[0], token.string, "注释")
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
            doc = ast.get_docstring(node)
            if doc is not None:
                require_chinese(node.body[0].lineno, doc, "文档字符串")
        if not isinstance(node, ast.Call) or not isinstance(node.func, ast.Attribute):
            continue
        if node.func.attr not in LOG_METHODS:
            continue
        target = ast.unparse(node.func.value)
        if target.lower().split(".")[-1] in {"log", "logger", "logging"} or target.startswith(
            "logging.getLogger("
        ):
            message = node.args[0] if node.args else None
            if not isinstance(message, ast.Constant) or not isinstance(message.value, str):
                raise SystemExit(f"{name}:{node.lineno} 日志请使用固定中文模板和独立参数")
            require_chinese(node.lineno, message.value, "日志模板")


def validate(name: str, text: str) -> None:
    if FORBIDDEN.search(name) or FORBIDDEN.search(text):
        raise SystemExit(f"请核对项目用语 {name}")
    if re.search(r"^(<{7} |>{7} |={7}$)", text, re.M):
        raise SystemExit(f"存在未解决的合并标记 {name}")
    if name.endswith(".json"):
        json.loads(text)
    if name.endswith(".py"):
        tree = ast.parse(text, filename=name)
        check_chinese(name, text, tree)
        if (
            name.startswith("tests/")
            and Path(name).name not in {"__init__.py", "conftest.py"}
            and not Path(name).name.startswith("test_")
        ):
            raise SystemExit(f"测试文件名应符合 test_*.py {name}")
        if name in {
            "career_watchdog/normalize.py",
            "career_watchdog/selection.py",
            "career_watchdog/ai.py",
            "career_watchdog/channel.py",
            "career_watchdog/sources.py",
        }:
            forbidden = {"sqlite3", "storage", "service", "web"}
            for node in ast.walk(tree):
                if isinstance(node, ast.ImportFrom):
                    names = [node.module or ""] + [n.name for n in node.names]
                elif isinstance(node, ast.Import):
                    names = [n.name for n in node.names]
                else:
                    continue
                if any(set(n.split(".")) & forbidden for n in names):
                    raise SystemExit(f"请检查模块依赖方向 {name}")


def read_text(name: str, worktree: bool) -> str | None:
    """读取工作区或暂存区中的文本，暂存区缺失时回退到工作区。"""
    if not worktree:
        result = subprocess.run(["git", "show", ":" + name], capture_output=True, check=False)
        if result.returncode == 0:
            return result.stdout.decode("utf-8")
    path = Path(name)
    return path.read_text(encoding="utf-8") if path.is_file() else None


def front_matter(text: str) -> str:
    """提取设计文档头部两行分隔符之间的声明区块。"""
    lines = text.lstrip("\ufeff").splitlines()
    if not lines or lines[0].strip() != "---":
        raise SystemExit("设计文档缺少头部声明")
    try:
        end = lines.index("---", 1)
    except ValueError as error:
        raise SystemExit("设计文档头部声明未闭合") from error
    return "\n".join(lines[1:end])


def validate_designs(index_text: str, load) -> None:
    """校验设计风格索引的默认项、别名唯一性和文档头部字段。"""
    try:
        data = json.loads(index_text)
    except json.JSONDecodeError as error:
        raise SystemExit("设计风格索引不是合法 JSON") from error
    designs = data.get("designs") if isinstance(data, dict) else None
    if not isinstance(designs, dict) or not designs:
        raise SystemExit("设计风格索引缺少风格列表")
    if data.get("default") not in designs:
        raise SystemExit("默认设计风格未在风格列表中声明")
    seen: dict[str, str] = {}
    for key, item in designs.items():
        if not isinstance(item, dict):
            raise SystemExit(f"设计风格条目格式错误 {key}")
        name = item.get("name")
        summary = item.get("summary")
        file = item.get("file")
        aliases = item.get("aliases")
        if (
            not isinstance(name, str)
            or not name
            or not isinstance(summary, str)
            or not summary
            or not isinstance(file, str)
            or not isinstance(aliases, list)
            or not all(isinstance(alias, str) and alias for alias in aliases)
        ):
            raise SystemExit(f"设计风格条目缺少字段 {key}")
        for alias in [key.casefold(), *(alias.casefold() for alias in aliases)]:
            if alias in seen:
                raise SystemExit(f"设计风格别名重复 {alias}")
            seen[alias] = key
        path = PurePosixPath(file)
        if (
            path.name != "DESIGN.md"
            or path.parent.name != key
            or path.parent.parent != DESIGN_PREFIX
        ):
            raise SystemExit(f"设计风格路径与标识不一致 {key}")
        text = load(file)
        if text is None:
            raise SystemExit(f"设计风格文件不存在 {file}")
        fields = set(re.findall(r"^([A-Za-z][\w-]*):", front_matter(text), re.M))
        if not {"name", "description"} <= fields:
            raise SystemExit(f"设计文档缺少头部字段 {file}")
        if ("license" in fields) != ("analyzedBy" in fields):
            raise SystemExit(f"设计文档署名与许可行不完整 {file}")


def check(worktree: bool = False) -> None:
    args = ["git", "ls-files", "-z"]
    if worktree:
        args.extend(["--cached", "--others", "--exclude-standard"])
    entries = subprocess.check_output(args).decode().split("\0")
    for name in filter(None, entries):
        if is_local(name):
            raise SystemExit(f"禁止提交本地文件 {name}")
        if worktree and not Path(name).is_file():
            continue
        content = (
            Path(name).read_bytes()
            if worktree
            else subprocess.check_output(["git", "show", ":" + name])
        )
        if b"\0" not in content:
            validate(name, content.decode("utf-8"))
    index = read_text(DESIGN_INDEX, worktree)
    if index is None:
        raise SystemExit(f"缺少设计风格索引 {DESIGN_INDEX}")
    validate_designs(index, lambda name: read_text(name, worktree))


if __name__ == "__main__":
    # IDE 触发钩子时不一定激活虚拟环境，显式使用项目解释器。
    if len(sys.argv) >= 3 and sys.argv[1] == "--tool":
        if sys.argv[2] not in {"ruff", "pytest"}:
            raise SystemExit("未知的工程检查工具")
        python = Path(".venv") / ("Scripts/python.exe" if sys.platform == "win32" else "bin/python")
        interpreter = str(python.absolute()) if python.is_file() else sys.executable
        raise SystemExit(subprocess.call([interpreter, "-m", *sys.argv[2:]]))
    parser = argparse.ArgumentParser()
    parser.add_argument("--worktree", action="store_true")
    check(parser.parse_args().worktree)

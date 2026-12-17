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

"""Validate staged paths and project terminology without reading private local state."""

import argparse
import ast
import json
import re
import subprocess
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


def validate(name: str, text: str) -> None:
    if FORBIDDEN.search(name) or FORBIDDEN.search(text):
        raise SystemExit(f"Review project terminology: {name}")
    if re.search(r"^(<{7} |>{7} |={7}$)", text, re.M):
        raise SystemExit(f"Unresolved merge: {name}")
    if name.endswith(".json"):
        json.loads(text)
    if name.endswith(".py"):
        tree = ast.parse(text, filename=name)
        if (
            name.startswith("tests/")
            and Path(name).name not in {"__init__.py", "conftest.py"}
            and not Path(name).name.startswith("test_")
        ):
            raise SystemExit(f"Use test_*.py: {name}")
        if name in {
            "career_watchdog/normalize.py",
            "career_watchdog/matching.py",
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
                    raise SystemExit(f"Check dependency direction: {name}")


def check(worktree: bool = False) -> None:
    args = ["git", "ls-files", "-z"]
    if worktree:
        args.extend(["--cached", "--others", "--exclude-standard"])
    entries = subprocess.check_output(args).decode().split("\0")
    for name in filter(None, entries):
        if is_local(name):
            raise SystemExit(f"Local file staged: {name}")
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
    parser = argparse.ArgumentParser()
    parser.add_argument("--worktree", action="store_true")
    check(parser.parse_args().worktree)

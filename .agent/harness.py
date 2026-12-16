"""Validate staged paths and project terminology without reading private local state."""

import re
import subprocess
from pathlib import PurePosixPath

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


def check() -> None:
    entries = subprocess.check_output(["git", "ls-files", "-z"]).decode().split("\0")
    for name in filter(None, entries):
        if is_local(name):
            raise SystemExit(f"Local file staged: {name}")
        content = subprocess.check_output(["git", "show", ":" + name])
        if FORBIDDEN.search(name) or (
            b"\0" not in content and FORBIDDEN.search(content.decode("utf-8"))
        ):
            raise SystemExit(f"Review project terminology: {name}")


if __name__ == "__main__":
    check()

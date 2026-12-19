"""从项目目录启动单实例求职雷达服务。"""

import argparse
import logging
import os
import socket
import threading
import webbrowser

import uvicorn
from dotenv import dotenv_values
from filelock import FileLock, Timeout

from career_watchdog.settings import ROOT, setup_logs
from career_watchdog.web import create_app


def main() -> None:
    runtime = dotenv_values(ROOT / ".env", interpolate=False)
    for key in (
        "CAREER_WATCHDOG_PORT",
        "CAREER_WATCHDOG_OPEN_BROWSER",
        "CAREER_WATCHDOG_PUBLIC_HOST",
        "CAREER_WATCHDOG_BROWSER",
        "CAREER_WATCHDOG_CONTAINER",
    ):
        if runtime.get(key):
            os.environ.setdefault(key, runtime[key])
    parser = argparse.ArgumentParser(description="Career Watchdog")
    parser.add_argument("--no-browser", action="store_true")
    parser.add_argument("--port", type=int, default=int(os.getenv("CAREER_WATCHDOG_PORT", "8765")))
    options = parser.parse_args()
    if not 1 <= options.port <= 65535:
        parser.error("端口必须介于 1 和 65535 之间")
    host = "0.0.0.0" if os.getenv("CAREER_WATCHDOG_CONTAINER") == "1" else "127.0.0.1"
    url = f"http://127.0.0.1:{options.port}/"
    launch = not options.no_browser and os.getenv(
        "CAREER_WATCHDOG_OPEN_BROWSER", "true"
    ).lower() in {
        "1",
        "true",
        "yes",
    }
    (ROOT / "data").mkdir(exist_ok=True)
    lock = FileLock(ROOT / "data/service.lock")
    try:
        with lock.acquire(timeout=0):
            with socket.socket() as sock:
                try:
                    sock.bind((host, options.port))
                except OSError as exc:
                    raise SystemExit("端口已占用，请使用 --port 指定其他端口") from exc
            setup_logs(ROOT)
            app = create_app()
            (ROOT / "data/service.url").write_text(url, encoding="ascii")
            print(f"求职雷达  {url}", flush=True)
            logging.getLogger("career_watchdog").info("本机服务启动，端口 %s", options.port)
            if launch:
                threading.Timer(1, webbrowser.open, args=(url,)).start()
            uvicorn.run(
                app,
                host=host,
                port=options.port,
                access_log=False,
                proxy_headers=False,
                log_level="warning",
            )
    except Timeout:
        saved = ROOT / "data/service.url"
        if saved.exists():
            url = saved.read_text(encoding="ascii")
        print(f"服务已在运行  {url}")
        if launch and url.startswith("http://127.0.0.1:"):
            webbrowser.open(url)


if __name__ == "__main__":
    main()

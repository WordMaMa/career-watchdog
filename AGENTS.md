# Career Watchdog

本地求职岗位探索与通知看板。Python 3.12 + FastAPI + SQLite，前端为原生 HTML/CSS/JS（`career_watchdog/static/`）。

## 规则入口

- 开发约定：`.agents/rules.md`
- Python 规范：`.agents/python.md`
- 前端设计规范：`.agents/design.md`（默认风格 `apple`，可在需求中点名切换已收录风格）
- 交付检查：`.agents/commands/verify.md`
- 前端设计流程：`.agents/commands/design.md`

## 常用命令（项目虚拟环境）

- `python .agents/harness.py --worktree`
- `python -m pre_commit run --all-files`
- `python -m ruff check .` 与 `python -m ruff format --check .`
- `python -m pytest`
- 前端脚本：`node --check career_watchdog/static/<文件>.js`

## 提交纪律

- 每次修改完成后不要执行 `git commit`，而是将当前需要提交的文件（代码、测试、配置和 `.agents/` 规则文档，包括新建文件）提前用 `git add` 加入暂存区；无需提交的新建文件不要 `git add`。
- `docs/`、临时脚本、草稿、日志、运行数据等不提交，也不加入暂存区。
- 暂存后用 `git diff --cached --stat` 核对范围，再由 `.agents/harness.py` 检查暂存区中的文件路径和项目用语；不要推送远程。

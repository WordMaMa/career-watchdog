# 交付前检查

在项目根目录的 Python 3.12 虚拟环境中执行。保持本地资料和真实微信状态不参与自动测试。

1. 运行 `python .agent/harness.py --worktree` 覆盖尚未跟踪的文件、合并标记、JSON、Python 语法、中文注释和日志、依赖方向。
2. 执行 `python -m ruff check .`、`python -m ruff format --check .` 和 `python -m pytest`。Web 变更额外检查 `node --check career_watchdog/static/app.js` 和桌面、窄屏交互。
3. 来源适配器变更先用固定样例验证身份、范围、空结果和重复导入。实站验证仅使用允许访问的公开入口，在管理页单独试运行，检查页数、编号、原链和重复新增数。
4. 从仓库根目录执行 `python -m pre_commit run --all-files`。钩子优先使用项目 .venv 中的 Ruff 和 pytest。仅在准备提交时核对暂存清单，禁止把本地资料加入 Git 或镜像。

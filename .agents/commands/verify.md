# 交付前检查

在项目根目录的 Python 3.12 虚拟环境中执行。保持本地资料和真实微信状态不参与自动测试。

1. 运行 `python .agents/harness.py --worktree` 覆盖尚未跟踪的文件、合并标记、JSON、Python 语法、中文注释和日志、依赖方向。
2. 执行 `python -m ruff check .`、`python -m ruff format --check .` 和 `python -m pytest`。Web 变更额外检查：对 `career_watchdog/static/` 下全部 `.js` 执行 `node --check`；按 [前端设计规范](../design.md) 选定的风格核对 `:root` 令牌与 `DESIGN.md` 一致；检查桌面、窄屏交互和焦点状态。
3. 来源适配器变更先用固定样例验证身份、范围、空结果和重复导入。实站验证仅使用允许访问的公开入口，在管理页单独试运行，检查页数、编号、原链和重复新增数。
4. 从仓库根目录执行 `python -m pre_commit run --all-files`。钩子优先使用项目 .venv 中的 Ruff 和 pytest。每轮改动完成后将需要提交的文件（包括新建文件）用 `git add` 暂存并核对暂存清单，无需提交的新建文件不要暂存，禁止把本地资料加入 Git 或镜像。

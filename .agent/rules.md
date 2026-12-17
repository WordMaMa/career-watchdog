# Career Watchdog 开发约定

编写和审查 Python 时遵循 [Python 编码规范](python.md)。日志、注释和文档字符串使用简体中文。

- Python 3.12，UTF-8，四空格。遵循 PEP 8，以 Ruff 为准。公共接口标注类型，模块按业务责任拆分。Web 层校验输入并调用服务，领域逻辑不读环境变量。网络调用放在事务外。
- 新站点使用来源适配器。模型仅提供受约束的结构化数据。禁止执行模型返回的任意脚本。网站、投递通道和存储应能独立替换。
- 使用“招聘来源、同步岗位、检查更新、适配器”等产品用语。错误转为可处理的中文提示。不得写入密钥、个人材料、完整响应或带参数的 URL 到日志。
- 运行文件只放在仓库内的 `config/local.json`、`.env`、`data/`、`logs/` 和受管适配器目录，均不提交。日志 UTF-8，按大小轮转，记录时间、级别、组件、事件和必要的非敏感标识。
- 测试使用临时目录、临时库和模拟服务。禁止测试操作真实微信账号。需求变更附带正例、失败和恢复测试。
- `docs/` 只放本地参考资料，不纳入版本控制。运行、打包、测试均不得依赖其中的文件。
- 统一在 `requirements.txt` 维护依赖。激活虚拟环境后执行 `python -m pip install -r requirements.txt`、`python -m pre_commit install` 和 `python -m pre_commit run --all-files`。
- 提交前用 `git diff --cached --stat` 核对文件范围。由 `.agent/harness.py` 检查暂存区中的文件路径和项目用语。

## 修改流程

1. 先确定入口、业务模块、存储和外部边界。修复问题先写能复现的用例。实现新功能时列出主流程和异常场景。
2. `web.py` 处理 HTTP 输入和响应，`service.py` 编排任务，`storage.py` 管理数据库。宣言聚合和标准化逻辑可脱离浏览器验证。来源、微信、模型各自封装，禁止相互调用。
3. 修改适配器时遵守 [.agent/commands/verify.md](commands/verify.md) 的样本验证流程。修改数据库结构时为原有数据提供迁移与恢复测试。
4. 每轮改动后在项目虚拟环境执行 `python .agent/harness.py --worktree`、`python -m pre_commit run --all-files`。自动修复后再跑检查。报告验证范围和未联调的外部服务。

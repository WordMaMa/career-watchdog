# Career Watchdog · 求职雷达

在本机建立求职画像，检查公开招聘列表，给新发现的岗位评分并通过微信通知本人。管理页默认位于 [127.0.0.1:8765](http://127.0.0.1:8765/)。关闭浏览器标签页后服务继续运行。

## Windows 直接启动

安装 Python 3.12，在项目目录的 PowerShell 执行以下命令。脚本创建虚拟环境、安装依赖、优先使用本机 Edge，并在启动后打开管理页。

```powershell
.\start.ps1
```

依赖已安装时可直接运行 `.\.venv\Scripts\python.exe main.py`。可选参数有 `--no-browser` 和 `--port 8766`。按 Ctrl+C 停止。浏览器缺失时用虚拟环境的 Python 执行 `python -m playwright install chromium --only-shell`，也可在本机 `.env` 设置 `CAREER_WATCHDOG_BROWSER=msedge`。

## Linux 和 Docker

Linux 本机安装 Python 3.12 和 venv 后运行 `sh start.sh --no-browser`。若系统缺少 Chromium 动态库，在虚拟环境中执行 `python -m playwright install-deps chromium`，此步骤可能需要管理员权限。

安装 Docker 和 Compose v2 后，在仓库根目录选一种启动方式。

| 环境 | 启动命令 |
| --- | --- |
| Linux | `sh start.sh --docker` |
| Windows Docker Desktop | `.\start.ps1 -Docker` |

脚本创建挂载目录并执行 `docker compose up -d --build`。用 `docker compose ps` 查看健康状态，`docker compose logs -f career-watchdog` 查看启动输出，`docker compose down` 停止。只向宿主机回环地址发布端口。远程 Linux 可用 SSH 本地端口转发访问。避免本地进程和容器同时使用一份数据库。

## 第一次使用

1. 打开「我的画像」，选择手动填写或「简历 / 对话」。**上传前请移除姓名、联系方式、证件号码、照片及保密内容。** 文件先在本机解析，自动遮盖可能遗漏信息。复核预览并确认目标服务后才向模型发送。支持 TXT、PDF、DOCX、DOC、PNG、JPEG 和 WebP，每份最多 10 MB，PDF 最多 50 页。图片和扫描页需要 Tesseract 及 chi_sim、eng 语言包，DOC 需要 antiword。容器包含这些程序，本机运行需自行安装并加入 PATH。
2. 核对草稿并选择「保存并生效」。可保留多个画像版本，每轮只固定一个。无画像时新增默认汇总。硬性排除优先，按已配置维度加权，未知项不加分。默认 80 分且详情完整、关键条件可核实才单发。可在岗位详情中切换画像试算。
3. 打开「招聘来源」。腾讯社招、字节跳动社招、阿里巴巴淘天集团默认未启用。先试运行，检查官网链接、范围和样例，再启用并点击「立即检查」。首次清点静默保存，默认每小时检查，单站预算 50 分钟。进度不完整时下轮从首页及断点附近继续。只有完整检查才累计缺席次数。稳定编号再次出现不重推。
4. 暂停只影响一个范围。屏蔽会停止整站检查并移除未发消息中的相关岗位。解除后重新静默清点。已交给外部服务的请求可能仍会完成。
5. 打开「通知与设置 → 微信 ClawBot」，选择「添加账号」，填写唯一备注。用对应的微信扫码、确认本人接收，再向 ClawBot 发一条消息建立会话。按需开启推送，点击「单独试发」核对接收。其他微信重复上述步骤即可。

## 微信通知

每条岗位通知入队时为所有开启推送的账号各建一条投递记录。会话暂不可用的账号独立等待，其他账号正常接收。全部关闭时只保存岗位，之后开启不会补发这段时间的岗位。

- 新账号默认关闭。升级时原来已确认的微信保持启用，旧通知仅归属原账号。重新扫码必须使用原微信，避免混用会话。
- 关闭推送会取消该账号尚未发出的通知。已提交给微信的请求可能仍会完成。停用后可移除本机凭证。
- 通知记录按账号展示。结果未知时，请先核对对应微信，再选择确认或手动重发。受理表示微信接口已接受请求，无法判断是否已读。

## 配置 Agent

使用 DeepSeek 时，把密钥放在本机 `.env` 的 `CAREER_WATCHDOG_API_KEY` 中，重启服务。点击「填入 DeepSeek 配置」，确认地址 `https://api.deepseek.com` 和模型 `deepseek-flash`，选择允许的用途并保存。「测试已保存的模型」只发送固定问候，可在授权具体用途前检查连接。

默认关闭模型，规则匹配和已启用来源可以独立运行。在「通知与设置」填写兼容 Chat Completions 的服务根地址及实际模型名称，例如本地 `http://127.0.0.1:11434/v1`，打开开关并保存，然后测试连接。程序自动拼接 `/chat/completions`。容器访问宿主机可填写 `http://host.docker.internal:11434/v1`，需要宿主服务允许来自容器的访问。

密钥只填入本机 `.env` 中的 `CAREER_WATCHDOG_API_KEY`，变更后重启。请确认目标服务可信，切换服务时同步更换或清空密钥。远程地址要求 HTTPS，分别授权画像、来源、分析用途。不会自动更换厂商。远程画像须另行确认。分析失败时降级为规则摘要。

在「招聘来源 → 添加网站」提供公开列表 HTTPS 地址及关注点。模型生成受限的 CSS 定位和编号规则，服务生成 Python 模板、规则、报告和成功样例的回归用例。运行时只消费校验后的规则，不导入生成脚本。通过验证后，在版本历史中检查结果并启用版本，再启用范围。网站变化时选择「AI 修复」，可回退至已验证版本。

仅用于允许自动读取的公开招聘信息。通用模板适合有同站详情链接、稳定编号和常规分页的网站。跨域资源、复杂交互、无限滚动或访问限制可能导致验证失败，需要扩展模板。内置站点按原筛选入口验证。样例验证无法保证全量覆盖，预算不足和短暂上架都可能造成遗漏。

## 本地文件与维护

| 路径 | 内容 |
| --- | --- |
| `.env` | 端口、自动打开浏览器选项和模型密钥，参考 `.env.example` |
| `config/local.json` | 首次启动从默认模板创建，管理页保存时更新 |
| `data/jobs.sqlite3` | 画像、岗位、版本、轮次、匹配、账号备注、推送开关和通知历史 |
| `data/wechat/` | 新账号凭证和会话按内部编号保存在 `accounts/`，原账号沿用 `state.json`。切勿提交或分享 |
| `logs/service.log` | UTF-8 事件日志，单文件 5 MB，保留 5 份轮转文件 |
| `adapters/generated/` | 按站点和版本保存生成结果 |

以上内容均留在工作目录并排除出 Git。个人画像和会话状态以本地文件保存，限制目录访问权限。备份前停止服务，同时保存数据、配置、密钥和适配器目录。不要单独删除数据库或初始化标记。

## 工程检查

参见 [项目规则](.agent/rules.md)、[Python 编码规范](.agent/python.md) 和 [验证流程](.agent/commands/verify.md)。Web 入口在 `career_watchdog/web.py`，任务编排在 `service.py`，数据结构在 `schema.sql`。来源、标准化、匹配、投递和通道分别实现，测试不依赖本地参考材料或真实账号。

使用 Python 3.12。激活虚拟环境后，执行以下命令安装依赖并检查工程。

```shell
python -m pip install -r requirements.txt
python -m pre_commit install
python .agent/harness.py --worktree
python -m pytest
python -m pre_commit run --all-files
```

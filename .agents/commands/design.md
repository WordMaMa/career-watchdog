# 前端设计流程

界面改动前按以下顺序执行，风格规则见 [../design.md](../design.md)。

1. 确定风格：从需求中识别风格名称或别名，未指定时使用 `index.json` 中的 `default`。读取 `.agents/designs/index.json` 找到对应文件，并完整阅读该 `DESIGN.md`。
2. 提取令牌：把 `colors`、`typography`、`rounded`、`spacing` 和 `components` 映射为 `career_watchdog/static/style.css` 的 `:root` 变量与组件规则。后台页面优先保留色彩、字体层级、圆角、边框和控件状态，不照搬营销页的大幅摄影和页脚版块。
3. 处理字体：按文档的字体替代说明选择可用的公共字体或系统字体，并追加中文回退字体；不使用需要授权的品牌字体和外部 CDN 资源。
4. 实现界面：只修改 `career_watchdog/static/` 下的模板、样式和脚本，保持现有交互逻辑与数据接口不变。界面文案、代码注释使用中文。
5. 验证：执行 `python .agents/harness.py --worktree`、`python -m pytest`，对 `career_watchdog/static/` 下全部脚本执行 `node --check`，检查桌面与窄屏布局以及表单、按钮的焦点和禁用状态。
6. 报告：说明本次使用的风格标识、主要令牌来源和与 `DESIGN.md` 的有意差异。

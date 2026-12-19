# 前端设计规范

前端界面开发遵循本索引收录的 `DESIGN.md` 设计系统。同一项任务只使用一种风格，默认风格为 `apple`。

## 风格选择

- 需求中明确指定风格时使用指定风格，例如“按 apple 风格改管理页”“用 linear 风格重做登录页”“参考 Claude 的设计”。名称或别名与下表匹配后，先读取对应 `DESIGN.md` 全文再动代码。
- 需求未指定风格时使用默认风格 `apple`。
- 一次任务中需要改换风格时，同时更新 `:root` 令牌和全部受影响组件，不要混用两套令牌。
- 风格选择只对当前任务生效，不修改索引；需要长期更换默认风格时修改 `.agents/designs/index.json` 的 `default` 字段。

| 标识 | 别名 | 文件 | 风格要点 |
|---|---|---|---|
| `apple` | 苹果 | `.agents/designs/apple/DESIGN.md` | 摄影优先的画廊式界面，亮暗画布交替，SF Pro 标题，单一 Action Blue 交互色。 |
| `anthropic` | 无 | `.agents/designs/anthropic/DESIGN.md` | 暖象牙纸张的编辑式研究站，粗体无衬线导语接衬线句子，燕麦色胶囊控件。 |
| `claude` | 无 | `.agents/designs/claude/DESIGN.md` | 暖奶油画布配珊瑚色主按钮，衬线标题，深海军蓝产品面板。 |
| `linear` | `linear.app` | `.agents/designs/linear/DESIGN.md` | 近黑产品画布、浅灰文字与淡紫蓝单一强调色，技术文档质感。 |
| `deepseek` | 无 | `.agents/designs/deepseek/DESIGN.md` | 淡蓝天空中的玻璃输入框，细几何标题，单一钴蓝保留给提交动作。 |
| `stripe` | `stripi` | `.agents/designs/stripe/DESIGN.md` | 深海军蓝墨色、电光靛蓝主色与大气渐变网格，紧凑圆角胶囊按钮。 |

索引的机器可读版本在 `.agents/designs/index.json`，由 `.agents/harness.py` 校验默认项、文件路径、别名唯一性和文档头部字段。新增风格时：

1. 将 `DESIGN.md` 复制到 `.agents/designs/<标识>/DESIGN.md`，保留原文的 `analyzedBy` 和 `license` 署名行。
2. 在 `index.json` 的 `designs` 中补充条目，并同时更新上表。
3. 执行 `python .agents/harness.py --worktree` 与测试确认结构有效。

## 使用要求

- 以 `DESIGN.md` 头部 YAML 中的设计令牌（`colors`、`typography`、`rounded`、`spacing`、`components`）为准，并将用到的令牌落到 `career_watchdog/static/style.css` 的 `:root` CSS 变量，组件规则引用变量而不是散落硬编码色值。
- 同时阅读正文的 `Do's and Don'ts`、响应式策略、字体替代说明和已知缺口。文档描述的是品牌官网，移植到管理后台时保留其色彩、字体层级和控件语言，忽略与后台无关的营销版块。
- 专有字体按各文档的 `Note on Font Substitutes` 替代，并补充 `"Microsoft YaHei UI"`、`"PingFang SC"` 等中文回退字体；不依赖外部 CDN 字体请求。
- 不复制品牌 Logo、商标、图片和专有字体文件，界面文案使用中文。
- 具体设计与验证流程见 [commands/design.md](commands/design.md)。

## 适配环境

`AGENTS.md` 是各开发环境的统一入口，指向本仓库的 `.agents/rules.md`，规则链再指向本文件。支持自动读取 `AGENTS.md` 的编码工具（Claude Code、Codex、Cursor 等）无需额外配置即可在 prompt 中点名切换风格；不读取该文件的环境只需在 prompt 中附带 `.agents/design.md` 路径即可获得同样的效果。

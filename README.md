# github-ranking-poster

[![CI](https://github.com/jxtaliu/github-ranking-poster/actions/workflows/ci.yml/badge.svg)](https://github.com/jxtaliu/github-ranking-poster/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

> 一句话 → 实时抓 GitHub 数据 → 一张精美的榜单海报。
> 不用自己写抓取逻辑，不用手动排版，产出 PNG 高清图 + SVG 矢量版。

`github-ranking-poster` 是一个面向 **GitHub 榜单可视化** 的 Agent Skill：
用自然语言说清「要什么榜单、多少条、什么风格」，它就实时拉取 GitHub 仓库数据、
自动分类领域、渲染设计模板，直接交付可发布的图片。

本仓库同时是一个 **WorkBuddy / Claude Code 风格的 Agent Skill**：
`SKILL.md` 定义完整工作流与交互规范，`scripts/` 是可直接命令行调用的实现。

---

## 能力一览

| 环节 | 方案 | 说明 |
|---|---|---|
| 理解需求 | 自然语言解析 | 从一句话抽出主题、数量、风格、画幅，解析不准可显式覆盖 |
| 抓数据 | GitHub **GraphQL API** | 一次请求取回 star/fork/描述/license/topics/**根目录全部条目** |
| 判口径 | 目录结构分析 | `skills/` 子目录 ≥ 4 个即判为技能合集并排除 |
| 分类 | 关键词规则 | 自动打上「设计/架构/安全/研究/写作/工程规范」等标签 |
| 渲染 | HTML/CSS + Chrome headless | 3 套视觉风格 × 3 种画幅，2 倍高清输出 |
| 品牌 | 内置「大象AI Lab」标识 | 单色自适应各模板主色，位于左上角 |
| 交付 | PNG + SVG + JSON + md | 图片、矢量版、原始数据快照、榜单说明一次齐活 |

**3 套风格**

| key | 名称 | 主色 | 适合场景 |
|---|---|---|---|
| `a` | 暗色终端风 | 荧光绿 `#38bd94` | 开发者社区、掘金/CSDN、技术公众号 |
| `b` | 纸面编辑部风 | 朱红 `#b0342a` | 公众号深度长文、需要留白与阅读质感 |
| `c` | 现代卡片数据风 | 靛蓝 `#a5b4fc` | 小红书/朋友圈、信息流场景 |

**画幅**：竖版 3:4（1080×1440）· 横版 16:9（1920×1080）· 方形 1:1（1080×1080）

---

## 快速开始

### 在 Skill 里用

直接说人话即可：

> 做一张 GitHub 上最火的十个 Skill 的图

> 抓取 claude 相关的热门仓库，做张竖版海报，用纸质风格

> 来 15 个最火的 AI 工具榜单，卡片风格，横版的

### 命令行用

```bash
git clone git@github.com:jxtaliu/github-ranking-poster.git
cd github-ranking-poster

# 一键出图（三套模板 + SVG）
python scripts/make_poster.py "做一张 GitHub 上最火的十个 Skill 的图" \
    --outdir ./output --all-templates --svg
```

输出结构：

```
output/20261225-Skill-10/
├── 20261225-Skill-10-模板A-暗色终端.png      2160×2880
├── 20261225-Skill-10-模板A-暗色终端.svg      矢量版
├── 20261225-Skill-10-模板B-纸面编辑部.png
├── 20261225-Skill-10-模板B-纸面编辑部.svg
├── 20261225-Skill-10-模板C-卡片数据.png
├── 20261225-Skill-10-模板C-卡片数据.svg
├── 20261225-Skill-10-数据快照.json            原始数据 + 快照时刻
└── 20261225-Skill-10-说明.md                  榜单表格 + 来源说明
```

### 分步执行

```bash
# 1. 看解析结果
python scripts/parse_intent.py "做一张 GitHub 上最火的十个 Skill 的图"

# 2. 抓数据
python scripts/fetch_github_data.py --query "agent skill" --limit 10 --scope skill --out data.json

# 3. 渲染
python scripts/render_poster.py --data data.json --template a --out out.png
python scripts/render_poster.py --data data.json --template a --out out.svg
```

**并发参数**：目录信息补齐是逐仓库查询，可用 `--workers` 调并发（默认 8）。
实测 60 个仓库从 90 秒降到 20 秒。

---

## 前置条件

**1. GitHub 凭据（可选但强烈建议）**

```bash
gh auth login                 # 推荐，5000 次/小时
# 或
export GITHUB_TOKEN=ghp_xxx
```

没登录也能跑：脚本会自动退回**匿名 REST 搜索**（search 10 次/分钟、core 60 次/小时），
只是额度紧、字段少。GraphQL 匿名调用会直接 401，所以登录后走 GraphQL 更稳。

**2. Chrome / Chromium（必需）**

用于 HTML → PNG 渲染。脚本会自动按序查找：
playwright 的 `chrome-headless-shell` → playwright 的 `chrome` → 系统 Chrome → Edge。

```bash
npx playwright install chromium    # 若已有 Chrome/Edge 则无需
```

**3. Python 3.9+** — 无第三方依赖，纯标准库。

---

## 分类标签

榜单上的「领域」标签由打标引擎自动推断。引擎做的是**分词 + 词边界**匹配，
而不是朴素的子串匹配——否则 `cve` 会命中 `archive`、`doc` 会命中 `docker`、
`ui` 会命中 `build`，一堆 PPT 技能会被标成「安全」「写作」「设计」。

规则顺序即优先级，具体领域排在泛化词之前：

```
安全 · 架构 · 聊天界面 · 推理部署 · 模型训练 · 深度学习 · 爬虫/抓取 ·
幻灯片 · 知识图谱 · 研究 · 写作 · 数据与文档 · 设计 · 工程规范 · 工具
```

自动标签只到「领域」粒度；要更细的分类，在数据快照里改 `tag` 字段后重渲染。

## 统计口径

GitHub 上「最火」有两类仓库，量级差 3 倍以上，必须区分：

| 类别 | 示例 | Star | 是否收录 |
|---|---|---|---|
| **单一技能** | `multica-ai/andrej-karpathy-skills` | 243k | ✅ |
| 技能**合集** | `anthropics/skills`（19 个技能） | 212k | ❌ |
| 技能**合集** | `obra/superpowers`（15 个技能） | 344k | ❌ |
| 技能**合集** | `affaan-m/ECC`（329 个技能） | 328k | ❌ |

- `--scope skill`（严格）：排除合集/框架库、精选列表（awesome-*）、教程书籍型仓库。
  用于「最火的 Skill 榜单」。
- `--scope repo`（通用）：只排除精选列表与 fork/归档，合集与普通项目都保留。
  用于「最火的 AI Agent 框架」。
- `--scope library`（语言库）：主体语言须在 `--lang` 白名单内，且**有打包文件**
  （`pyproject.toml` / `setup.py`），并排除教程/清单/应用型项目。
  用于「最火的 Python 库」「最火的 Go 库」。
- `--scope auto`（默认）：按搜索词自动判断（库/框架类 → library，skill 类 → skill）。

**大模型工具口径（`--llm-tools`）**

严格口径，三层过滤：
1. 必须沾大模型核心（llm / agent / mcp / 推理 / prompt / 模型服务…）
2. 排除邻域（图像生成、视频、音频、3D、游戏、笔记、办公套件、精选列表…）
3. 仅靠协议词（mcp / tool use）命中的不算数

适合「本月最值得关注的大模型工具」这类选题。
配合 `--query "llm created:>2026-12-01"` 可按时间窗口筛选。

**制作类主题（两种口径）**

| 口径 | 何时用 | 要求 |
|---|---|---|
| `--domain-skill` | 话里提到「Skill / 技能」 | 既是该领域，又是 Skill 形态 |
| `--domain-only` | 话里说「项目 / 工具 / 库 / 应用」 | 只要求沾该领域 |

支持 8 个领域：ppt / poster / video / image / website / document / chart / audio。
自动分流，说「最火的10大制作音频项目」会走 domain-only，
说「10 个最火的 PPT 制作 Skill」会走 domain-skill。

**制作类主题（domain-skill 口径）**

「10 个最火的 PPT 制作 Skill」这类需求自动识别，支持 7 个领域：
ppt / poster / video / image / website / document / chart。

判定要求「既是该领域的、又是 Skill 形态」——用两级关键词区分强信号
（ppt / pptx / slide deck）与泛用词（slides / presentation），
并排除「仅支持该格式」的项目（如 genoffice 只是 Office 套件里列举了 Slides）。

**主题榜自动识别**

说「X 相关的仓库」「X 生态的项目」即可，内置 32 个主题登记表：

| 类别 | 主题 |
|---|---|
| AI 生态 | claude、anthropic、openai、chatgpt、langchain、llm、rag、agents、mcp、prompt |
| 语言 | rust、python、golang、typescript |
| 前端 | react、vue、svelte、remix、nextjs、tailwind |
| 基础设施 | docker、kubernetes、postgres、vercel、supabase、electron、neovim、playwright、fastapi、flask、pytorch、tensorflow |

支持中文别名：「提示词工程」→ prompt、「大模型」→ llm、「智能体」→ agents、
「容器」→ docker、「云原生」→ kubernetes、「前端框架」→ react。

**主题筛选 `--must-mention`**

用于「claude 相关的仓库」这类需求：仓库名或描述必须包含指定关键词。

```bash
python scripts/fetch_github_data.py --query "topic:claude" --limit 10 \
    --scope repo --must-mention "claude,anthropic" --out data.json
```

关键设计：**只看名称与描述，不看 topics**。GitHub 的 topic 很宽泛——
AutoGPT、dify 都打了 `claude` 标签但描述里根本没提 Claude，用 topics 判定会误收。

**合集判定靠目录结构，不靠仓库名**——`skills/` 子目录数 ≥ 4 即判为合集。
`andrej-karpathy-skills` 名字是复数但 `skills/` 只有 1 个，实为单一技能。

**library 口径的实战要点**

1. **搜索要用库语义，不能用语言语义**。
   `topic:python` 前十里全是 AutoGPT、ComfyUI 这类**应用**，不是库。
   正确写法：`(library OR framework OR toolkit OR package) language:Python stars:>8000`。
2. **主体语言用 `--lang` 指定**，会排除多语言项目（`tensorflow` 是 C++、`uv` 是 Rust）。
3. **打包文件是主判据**，比关键词可靠。
4. **排除教程/清单只看仓库名与描述的模式，不看 topics** ——
   pytorch、fastapi 这类正经库的 topics 里也带 `tutorial`、`learning`，
   用 topics 判定会大量误伤。

---

## 关键实现

**为什么用 GraphQL 而不是 REST**

REST 判「是否技能合集」需要每个仓库 2 次请求（仓库信息 + 目录列表），
10 个仓库就是 20+ 次，且大目录列表响应会 `IncompleteRead` 中断。
GraphQL 的 `search` + `object(expression:"HEAD:")` 一次请求就返回全部字段，
30 个仓库约 10 秒。

**踩过的坑**（都已在脚本里规避）

- `gh api graphql --raw-field` 会把 `$n: Int!` 传成字符串导致类型校验失败 → 直接走 HTTP + JSON body
- `gh api graphql` 不能用 `-f query=`（会被当成变量名）
- `object(expression:)` 属于 Repository 类型，不能写在 `defaultBranchRef` 内
- **GraphQL 查询必须拆两步**：主查询不带 `object(expression:)` 字段。
  把 4 个 object 字段 + 30 个仓库塞进同一个搜索查询，会稳定触发 GitHub 侧 **502**（负载过重）。
  目录信息改由 `enrich_dirs()` 逐仓库补齐。
- GraphQL 偶发 502 → 内置指数退避重试
- chromium headless 少了 `--no-sandbox --disable-gpu --in-process-gpu` 会 GPU 进程崩溃
- SVG 用 `foreignObject` 内嵌 HTML 时，必须把 `<head>` 的 `<style>` 一并搬进去，
  并把 CSS 的 `html,body` 选择器改写为 `.svgroot`，否则样式全丢

---

## 品牌标识

左上角默认使用「大象AI Lab」标识：几何抽象象头（对称大耳 + 象鼻 + 象牙 + 镂空双眼）+ 字标。
采用 `currentColor`，自动跟随各模板主色。

素材在 `assets/logo.svg`，配色版本（白 / 墨黑 / 品牌绿 / 品牌红）在素材库 `图片素材/品牌与Logo/大象AI Lab/`。

```bash
--brand "XX"        # 改品牌名
--no-brand          # 关闭标识
--logo-size 30      # 图形标尺寸
```

---

## 已知限制

- SVG 采用 `foreignObject` 内嵌 HTML，文字是真矢量可编辑，但 **Inkscape 等部分设计软件支持有限**。
  跨软件编辑请用 PNG；浏览器 / Figma / 现代 Markdown 渲染器中完全正常。
- 抓回来的描述是英文，海报上直接显示英文会很难看 —— 建议回填中文说明
  （`SKILL.md` 第 3 步给了回填脚本）。
- Star 数实时变动，正式发布前建议当天重跑。
- 分类标签基于关键词规则，个别项目归类可能不够精确，可手动改 `tag` 字段。

---

## 目录结构

```
github-ranking-poster/
├── SKILL.md                          Skill 定义（工作流 + 铁律 + 技术要点）
├── 20261225-使用文档.md               中文使用说明
├── CHANGELOG.md                      变更记录
├── assets/
│   └── logo.svg                      品牌标识（currentColor 单色）
├── scripts/
│   ├── parse_intent.py               自然语言 → 结构化参数
│   ├── fetch_github_data.py          GraphQL 抓取 + 口径过滤 + 自动分类
│   ├── render_poster.py              数据 + 模板 → HTML → PNG/SVG
│   └── make_poster.py                一键串联全流程 + 生成说明文档
├── tests/
│   └── test_e2e.py                   端到端测试（60 项断言）
└── .github/workflows/ci.yml          CI：离线测试 + 联网测试 + 静态检查
```

---

## 测试

```bash
python tests/test_e2e.py --offline    # 离线：解析/口径/分类/渲染（含打标回归）
python tests/test_e2e.py              # 完整：含实时抓取
python tests/test_tagging.py          # 分类标签回归（29 项，不联网）
```

CI 在每次 push / PR 时自动跑两个 job：
`test`（离线测试 + 联网抓取 + 浏览器渲染）与 `lint`（语法、frontmatter、品牌标识、工作区干净）。

联网测试需要 `GITHUB_TOKEN`（CI 里用内置的 `secrets.GITHUB_TOKEN` 即可）。

---

## License

MIT

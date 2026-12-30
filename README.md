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
| 品牌 | 内置「刘大象Lab」标识 | 单色自适应各模板主色，位于左上角 |
| 交付 | PNG + SVG + JSON + md | 图片、矢量版、原始数据快照、榜单说明一次齐活 |
| 三种口径 | 热门 / 热度 / 活跃度 | 累计 Star、Star 增速、本月独立贡献者数，三种视角互不混淆 |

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

# 2. 抓数据（三选一，按口径）
python scripts/fetch_github_data.py --query "agent skill" --limit 10 --scope skill --out data.json   # 热门榜
python scripts/fetch_hot_data.py --limit 10 --out data.json                                        # 热度榜
python scripts/fetch_activity_data.py --limit 10 --out data.json                                   # 活跃度榜

# 3. 渲染
python scripts/render_poster.py --data data.json --template a --out out.png
python scripts/render_poster.py --data data.json --template a --out out.svg

# 4. 换主指标重渲染（不用重新抓数据）
python scripts/render_poster.py --data data.json --template a --out out.png --metric velocity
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

## 三种榜单口径

「最火」「最热」「最活跃」是三件不同的事，选错口径结论会完全相反。
本项目提供三个独立入口，各自动用对应的取数脚本。

| 口径 | 问的问题 | 主指标 | 命令 |
|---|---|---|---|
| **热门榜** | 谁最受欢迎 | 累计 Star | `make_poster.py "最火的 10 个 Skill"` |
| **热度榜** | 谁在起量 | Star 增速（累计 Star ÷ 项目年龄） | `make_poster.py "..." --hot` |
| **活跃度榜** | 谁正在被真实开发 | 本月独立贡献者数 | `make_poster.py "..." --activity` |

```bash
# 热门榜（默认）
python scripts/make_poster.py "做一张 GitHub 上最火的十个 Skill 的图" \
    --outdir ./output --all-templates --svg

# 热度榜：按 Star 增速
python scripts/make_poster.py "本月最热的10个 AI Agent工具" \
    --hot --outdir ./output --all-templates --svg

# 活跃度榜：按本月独立贡献者数
python scripts/make_poster.py "本月最活跃的10个 AI Agent工具" \
    --activity --outdir ./output --all-templates --svg
```

### 热度榜：Star 增速

**为什么不用累计 Star**：累计 Star 会被老项目碾压
（`morluto/rea` 51 万 Star / 256 天、`affaan-m/ECC` 33 万 / 342 天），
完全反映不出「谁在起量」。

**副指标为什么是「本月合并 PR」+「本月提交」两个**：
有些项目不走 PR 流程。实测 `deepseek-ai/deepseek-harness` 本月合并 PR = 0，
但提交 2279 次（直接 push 主分支）—— 只看 PR 会误判它不活跃。

**增速的已知局限**（GitHub 不提供 Star 增长历史，只能近似）：

| 项目 | 累计 Star | 年龄 | 增速 | 本月合并 PR |
|---|---|---|---|---|
| `NousResearch/hermes-agent` | 276,275 | 522 天 | 529/天 | 3,814 |
| `saadkamal/opensky` | 8,563 | 12 天 | 714/天 | 277 |

opensky 实际增速是 hermes-agent 的 3 倍，却排在它后面。
**这个算法对老项目系统性有利**，所以榜上会同时出现「老牌高星」与「本月新爆」两类——
副指标正是用来区分二者真实参与度的。

### 活跃度榜：本月独立贡献者数

**为什么不用提交数**：提交数会被自动化提交刷高。

| 仓库 | 本月提交数 | 本月独立贡献者 | 说明 |
|---|---|---|---|
| `okou-ai/okou` | 4042 | 8 | 单人 + 自动化刷量 |
| `loopx-project/loopx` | 7029 | 15 | 845 次是 bot 提交 |
| `crewAIInc/crewAI` | 181 | 44 | 真实社区协作 |
| `microsoft/autogen` | 0 | 0 | 本月完全停更（但 62k Star） |

bot 按登录名过滤（`dependabot`、`github-actions`、`claude`、`cursor` 等），
匿名提交单独计数。反例也要记住：**autogen 有 62k Star 但本月 0 提交，
它不该出现在活跃榜**。

### 「围观」与「真实参与」的差距

这是本项目实测最反直觉的一点，单独列出来：

| 项目 | 累计 Star | 本月合并 PR | 本月提交 |
|---|---|---|---|
| `walidboulanouar/freefall` | 43,784 | 16 | 84 |
| `NousResearch/hermes-agent` | 276,275 | 12,841 | 12,526 |

**Star 衡量的是围观，PR 与提交数才反映真实参与。**
freefall 被围观得极多，但真正在改它的人很少。

### 各榜可调参数

| 参数 | 适用 | 说明 |
|---|---|---|
| `--limit N` | 全部 | 条数，默认 10 |
| `--all-templates` | 全部 | 三套模板全出（默认只出解析出的那套） |
| `--template a\|b\|c` | 全部 | 只出指定模板 |
| `--svg` | 全部 | 同时输出 SVG 矢量版 |
| `--outdir DIR` | 全部 | 输出根目录，默认当前目录 |
| `--desc-file FILE` | 全部 | 每行一条中文说明，与仓库顺序对应 |
| `--no-brand` | 全部 | 关闭品牌标识 |
| `--brand "XX"` | 全部 | 改品牌名 |
| `--metric` | 热度/活跃度 | 主指标预设，见下节 |
| `--since YYYY-MM-DD` | 热度/活跃度 | 统计起始日期，默认当月 1 日 |
| `--topics "a,b,c"` | 热度/活跃度 | 候选主题，逗号分隔 |
| `--max-age-days N` | 热度 | 只保留创建于 N 天内的项目（0 = 不限） |
| `--max-pages N` | 活跃度 | 每个仓库最多翻多少页提交，默认 25 |
| `--workers N` | 热度/活跃度 | 并发数，默认 6~8 |
| `--min-stars N` | 热度 | Star 下限，滤掉体量过小的项目（仅 `fetch_hot_data.py` 支持） |

例子：只做「本月新建、且增速够快」的 Agent 工具：

```bash
python scripts/make_poster.py "本月最热的10个 AI Agent工具" \
    --hot --max-age-days 30 --topics "ai-agents,mcp" --all-templates --svg
```

### Agent 候选池怎么圈

热度榜与活跃度榜都从 AI Agent 生态主题抓候选（默认 19 个主题：
`ai-agents`、`agentic-ai`、`agent-framework`、`multi-agent`、`agent-harness`、
`agent-orchestration`、`agentic-workflow`、`ai-agent`、`autonomous-agents`、
`llm-agent`、`agent-runtime`、`agent-platform`、`agent-memory`、`mcp`、
`claude-code`、`coding-agent`、`computer-use`、`agent-skills`）。

**判定一个仓库是否属于 Agent 生态：名称 + 描述必须命中 Agent 核心词，
只靠 topics 蹭标签不算。** 这条很关键 —— topic 泛化会让大量无关项目混进来：

> 实测 `Gathin23/cleanyourtv`（Android TV 去广告工具）只因打了 `claude-code`
> topic 就被判成 Agent 工具，还冲到了增速榜第 9 名。加了名称+描述判据后剔除。

同时排除：教程/清单/合集类（`awesome-*`、`*-tutorial`、`roadmap`）、
非 Agent 领域的通用软件（数据库客户端、通用工作流平台等）。

---

## 主指标可切换

榜单按什么排序，图上就显示什么指标。切换后，
**条形长度 / 右侧数字 / 表头标签 / KPI 汇总卡**全部跟着主指标走。

`--metric` 是便捷预设，一键设定字段与标签：

| `--metric` | 主字段 | 主标签 | 辅助字段 | 辅助标签 |
|---|---|---|---|---|
| `stars` | `stars` | STAR | `forks` | FORKS |
| `velocity` | `velocity` | STAR/DAY | `merged_prs` | 本月合并PR |
| `contributors` | `contributors_dec` | CONTRIBUTORS | `commits_dec` | COMMITS |
| `commits` | `commits_dec` | COMMITS | `contributors_dec` | CONTRIBUTORS |
| `merged_prs` | `merged_prs` | MERGED PRs | `contributors_dec` | CONTRIBUTORS |

需要更精细的控制时，用底层参数逐项覆盖预设：

```bash
python scripts/render_poster.py --data data.json --template a --out out.png \
    --value-field month_commits --value-label "本月提交" \
    --value-sub-field month_releases --value-sub-label "本月发版" --value-full
```

配套参数：`--value-field` / `--value-label` / `--value-sub-field` /
`--value-sub-label` / `--value-full`（千分位精确显示）。

---

## 接口选型基准（新增取数能力时先跑这个）

`scripts/bench_api.py` 用 3 个代表性仓库实测各接口的耗时 / 响应体积 / 配额消耗，
并**交叉验证两方案的统计结果是否一致**：

```bash
python scripts/bench_api.py
```

真实对比（2026-12-26 实测）：

| 接口 | 3 仓库 2 页耗时 | 响应体积 | 配额 |
|---|---|---|---|
| REST `/commits?since=` | 53.4 s | 2319 KB | 100 次请求 = 1 点 |
| GraphQL `history(first:100)` | 9.1 s | 26 KB | **1 页 = 1 点** |

GraphQL 快 5.9 倍、轻 91 倍。交叉验证还揪出更严重的问题：
**orca 的作者数 REST 算成 26、GraphQL 算成 35** —— REST 响应被截断
（`IncompleteRead`）捞不全作者，统计结果本身就不可靠。

> 别跳过这 60 秒。实测教训：同一批 750 个候选，
> REST 路线跑了 47 分钟且差点打爆配额，换 GraphQL 只需 13 分钟。

---

## 单项目介绍卡

除了榜单长图，还能给每个项目单独出一张介绍卡：

```bash
python scripts/render_card.py --data cards.json --outdir output/cards
```

- **三套配色与三个主模板一一对应**（dark→A / cream→B / indigo→C），
  色值、字阶、装饰件都取自主模板 CSS，不是另起一套配色
- **画布同为 1080x1440**（输出 2160x2880），可与榜单长图无缝拼接
- 卡片按用户决策路径分三层：3 秒看懂（是什么）→ 5 分钟能用（怎么装）→ 敢不敢用（数据/许可证）

批量出卡时先用 `make_cards_data.py` 从榜单数据快照生成骨架，
自动填好编号 / 形态 / 关键词 / 数据条 / 许可证 / 安装命令，
需要人工补的字段统一打上 `【待补】` 前缀：

```bash
python scripts/make_cards_data.py --snapshot output/<日期>-<主题>-数据快照.json --out cards.json
python scripts/make_cards_data.py --snapshot ... --out cards.json --probe --fetch-install
```

字段说明与示例见 SKILL.md「单项目介绍卡」一节，
骨架里待补的中文文案可以批量生成初稿（`llm` / `prompts` / `merge` 三种模式，
不绑定具体模型服务）：

```bash
python scripts/fill_card_text.py --cards cards.json --out prompts.md --backend prompts --readme
python scripts/fill_card_text.py --cards cards.json --responses responses.json \
    --out cards_filled.json --backend merge
```

测试：`python tests/test_card.py`、`python tests/test_cards_data.py`、`python tests/test_fill_card_text.py`。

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

左上角默认使用「刘大象Lab」标识：几何抽象象头（对称大耳 + 象鼻 + 象牙 + 镂空双眼）+ 字标。
采用 `currentColor`，自动跟随各模板主色。

素材在 `assets/logo.svg`，配色版本（白 / 墨黑 / 品牌绿 / 品牌红）在素材库 `图片素材/品牌与Logo/`。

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
- **热度榜的增速是近似值**：GitHub 不提供 Star 增长历史，
  `累计 Star ÷ 存续天数` 对老项目系统性有利（详见「三种榜单口径」一节）。
- **活跃度榜的贡献者数会低估超大仓库**：提交数有翻页上限，
  本月上万次提交的项目只能统计到前 N 页（`--max-pages` 可调，默认 2500 条）。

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
│   ├── fetch_github_data.py          热门榜取数（GraphQL + 口径过滤 + 自动分类）
│   ├── fetch_hot_data.py             热度榜取数（Star 增速）
│   ├── fetch_activity_data.py        活跃度榜取数（本月独立贡献者数）
│   ├── bench_api.py                  接口选型基准（开跑前先跑）
│   ├── render_poster.py              数据 + 模板 → HTML → PNG/SVG
│   ├── make_poster.py                一键串联全流程 + 生成说明文档
│   └── check_skill.py                仓库自检
├── tests/
│   ├── test_e2e.py                   端到端测试（121 项断言）
│   ├── test_activity.py              活跃度榜离线测试（39 项）
│   ├── test_hot.py                   热度榜离线测试（31 项）
│   └── test_tagging.py               分类标签回归（29 项）
└── .github/workflows/ci.yml          CI：离线测试 + 联网测试 + 静态检查
```

---

## 测试

```bash
python tests/test_e2e.py --offline    # 离线：解析/口径/分类/渲染（含打标回归）
python tests/test_e2e.py              # 完整：含实时抓取（121 项）
python tests/test_tagging.py          # 分类标签回归（29 项，不联网）
python tests/test_activity.py         # 活跃度榜测试（39 项，不联网）
python tests/test_hot.py              # 热度榜测试（31 项，不联网）
python scripts/check_skill.py         # 仓库自检（结构 + frontmatter + 品牌标识）
```

全部离线测试不依赖网络，几秒跑完。

CI 在每次 push / PR 时自动跑两个 job：
`test`（离线测试 + 联网抓取 + 浏览器渲染）与 `lint`（语法、frontmatter、品牌标识、工作区干净）。

联网测试需要 `GITHUB_TOKEN`（CI 里用内置的 `secrets.GITHUB_TOKEN` 即可）。

---

## License

MIT

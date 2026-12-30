---
name: github-ranking-poster
display_name: GitHub 榜单海报
description: "把一句话变成一张精美的 GitHub 榜单海报。自动解析自然语言（主题/数量/风格/画幅）→ 通过 GitHub GraphQL API 实时抓取仓库 Star 数据 → 自动分类领域 → 渲染三套设计模板（暗色终端风/纸面编辑部风/现代卡片数据风）→ 交付 PNG 高清图 + SVG 矢量版 + 数据快照 + 说明文档。当用户说「做一张最火的 X 榜单」「GitHub 上最火的 N 个 Y」「抓取 X 仓库做个排名海报」「来个排行榜图」时使用。"
agent_created: true
---

# GitHub 榜单海报（github-ranking-poster）

## 概述

输入：一句话（如「做一张 GitHub 上最火的十个 Skill 的图」）。
输出：`output/YYYYMMDD-<主题>-<数量>/` 目录下的 PNG 海报（默认三套模板）+ SVG 矢量版 + 数据快照 JSON + 说明 md。

数据来自 GitHub GraphQL API **实时抓取**，每次运行都是当下真实 Star 数。

## 铁律（每次执行前先读）

1. **不要自己写抓取逻辑**——直接调用本 Skill 的脚本。GraphQL 查询已调优，一次请求即可取回全部字段。
2. **先跑 `parse_intent.py` 看解析结果**，确认 query / limit / template / 画幅都对了再往下走。解析不准时用 `--query` / `--limit` / `--template` 显式覆盖，不要自己重新发明解析规则。
3. **描述文字要人工审一遍**。抓回来的是英文 description，海报上直接显示英文会很难看。默认应给每个仓库配一句中文说明。
4. **交付前必须亲眼看渲染结果**（ViewImage 看 PNG）。重点检查：条目有没有被裁切、标题有没有溢出、描述是不是英文。
5. **对用户说人话**：不说 GraphQL / REST / 端点 / 令牌。只讲「我去 GitHub 抓了实时数据」「图做好了，你看看」。
6. **如实标注数据时点**。Star 数每天在涨，图上必须带快照时刻。
7. **改动既有文件前先讨论方案**，不要直接动手。

## 标准执行流程

### 第 1 步：解析需求

```bash
cd ~/.workbuddy/skills/github-ranking-poster/scripts
python parse_intent.py "做一张 GitHub 上最火的十个 Skill 的图"
```

输出示例：
```
query       : Skill
limit       : 10
template    : None
width       : 1080
height      : 1440
title_hint  :
```

解析不准时，**显式覆盖**而不是改解析器：
- `--query "agent skill"` 覆盖搜索词
- `--limit 15` 覆盖数量
- `--template a|b|c` 覆盖模板
- `--width 1920 --height 1080` 覆盖画幅

### 第 2 步：一键出图（推荐）

```bash
python make_poster.py "做一张 GitHub 上最火的十个 Skill 的图" \
    --outdir <workspace>/output --all-templates --svg
```

常用参数：

| 参数 | 说明 |
|---|---|
| `--all-templates` | 三套模板全出（默认只出解析出的那套；没指定风格时也出三套） |
| `--template a\|b\|c` | 只出指定模板 |
| `--svg` | 同时输出 SVG 矢量版 |
| `--desc-file desc.txt` | 提供中文说明，每行一条，与仓库顺序对应 |
| `--scope skill\|repo\|auto` | 统计口径，默认 auto（按搜索词判断） |
| `--keep-all` | 不过滤任何仓库 |

### 第 3 步：审阅数据，补中文说明

抓取完成后先看数据：

```bash
cat <输出目录>/<日期>-<主题>-数据快照.json
```

**关键要求**：`desc` 字段为空时，图上会直接显示英文原始描述。要么用 `--desc-file` 传中文说明，
要么用下面这段脚本基于英文描述自动生成中文说明，再回填：

```python
# 为每个仓库写一句中文说明，直接改 data.json 的 desc 字段
import json
M = {
  "andrej-karpathy-skills": "一份 CLAUDE.md，沉淀 Karpathy 对 LLM 编程陷阱的判断",
  "humanizer": "抹去 AI 写作痕迹，让文字重新具备人味儿",
}
p = "<数据快照.json>"
d = json.load(open(p, encoding="utf-8"))
for it in d["items"]:
    it["desc"] = M.get(it["name"], it.get("desc") or it.get("desc_en", ""))
json.dump(d, open(p, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
```

改完数据后重新渲染（跳过抓取）：

```bash
python render_poster.py --data <数据快照.json> --template c \
    --out <输出目录>/<文件名>.png \
    --title1 "GitHub 上最火的" --title2 "10 个 Skill" \
    --subtitle "10 个独立技能 · 按仓库 Star 实时降序" \
    --kicker "独立 Skill 精选" --scope "仅单一技能独立仓库"
```

### 第 4 步：验收

用 ViewImage 打开每张 PNG，确认：
- 10 条（或指定数量）全部可见，没有被裁切
- 标题两行没有溢出
- 描述是中文、没有明显乱码
- 环形进度 / 条形图长度合理

## 三套模板

| 模板 | 代号 | 气质 | 适用场景 |
|---|---|---|---|
| 暗色终端风 | `a` | 深墨绿底 + 荧光绿，代码编辑器质感，条形图 | 开发者社区、掘金/CSDN、技术公众号 |
| 纸面编辑部风 | `b` | 米白纸纹 + 衬线标题 + 朱红点缀，杂志目录页 | 公众号深度长文、需要留白与阅读质感 |
| 现代卡片数据风 | `c` | 深靛蓝渐变 + 玻璃拟态卡片 + 环形进度 + 领域分布条 | 小红书/朋友圈、信息流场景 |

**画幅**：竖版 3:4（1080×1440，2 倍输出 2160×2880）默认；横版 1920×1080；方形 1080×1080。

## 品牌标识

**默认显示「刘大象Lab」标识**，位于左上角，形状为几何抽象象头（对称大耳 + 象鼻 + 象牙 + 镂空双眼）
+ 字标。标识采用 `currentColor`，自动跟随各模板主色适配。

- 素材：`assets/logo.svg`（含 path 源码，可直接内联）
- 渲染器自动注入，无需手动传参
- 改品牌名：`--brand "XX"`
- 关闭标识：`--no-brand`
- 图形标尺寸：`--logo-size 30`（默认）
- 素材库副本：`E:/wkdir/Knowledge/SmartBrain/01-素材库/图片素材/品牌与Logo/大象AI Lab/`
  （SVG + 白/墨黑/品牌绿/品牌红 四种 PNG）

**Logo 位置各模板不同**（已固化，不要改）：
- 模板 A：右上角，与终端窗口控件同行
- 模板 B：左上角刊头，与「GITHUB ·」并置
- 模板 C：左上角品牌行，「刘大象Lab」与「GITHUB ·」之间有竖线分隔

## 技术要点（这些是踩过坑的，别改回去）

- **用 GraphQL 不用 REST**。REST 判 10 个仓库要 20+ 次请求（每个仓库 2 次：仓库信息 + 目录列表），
  且大目录列表读取会 `IncompleteRead` 中断。
- **GraphQL 查询必须拆两步**（重要，实测踩坑）：主查询**不要带 `object(expression:)` 字段**。
  把 4 个 object 字段 + 30 个仓库塞进同一个搜索查询，会稳定触发 GitHub 侧 **502**（负载过重）。
  正确做法：主查询只取基础字段（star/描述/topics/语言等），
  目录信息（`skills/` 计数、根目录条目、`SKILL.md`、打包文件）由 `enrich_dirs()` 逐仓库补齐。
  补齐 60 个仓库约需 1 分钟，但稳定不报错。
- **GraphQL 变量类型要显式**。`gh api graphql --raw-field` 会把 `$n: Int!` 传成字符串导致类型校验失败，
  所以本脚本直接走 HTTP + JSON body，不经过 gh CLI 的参数解析。
- **`gh api graphql` 不能用 `-f query=`**（会被当成变量名），要用 `--raw-field`。
- **GraphQL 偶发 502**，脚本已内置指数退避重试（3 次），别删。
- **`object(expression:)` 字段在 Repository 层，不在 `defaultBranchRef` 里**。写错会报
  `Field 'object' doesn't exist on type 'Ref'`。
- **判定「技能合集」靠 `skills/` 子目录数量**，不是靠仓库名：
  `skills/` ≥ 4 个子项 => 合集（anthropics/skills=19、superpowers=15、ECC=329）；
  1~3 个 => 单一技能包（taste-skill=2、security-audit-skill=1）。
  仓库名带 `-skills` 是**辅助**信号，权重最低——`andrej-karpathy-skills` 名字带复数但实际是单一技能。
- **两套配额要分清**（活跃度榜尤其重要）：
  - GraphQL：5000 点/小时，**`history(first:100)` 一页只消耗 1 点**（实测 cost=1）。
  - REST core：5000 次/小时，100 次请求 = 1 点。
  - REST search：**每分钟仅 10 次**，单次最多 100 条。
  活跃度脚本的分工：候选池用 REST search（配额独立）、
  贡献者统计用 GraphQL `history` 翻页（1 点/页）。
  实测：750 个候选用 GraphQL 路线 13 分钟完成零失败；
  同批数据用 REST `/commits` 路线要 47 分钟还差点打爆配额。
- **GraphQL 查询里不要带 `rateLimit` 字段**，它会重复计费。
- **REST 的 `contributors?since=` 参数不可信**：GitHub 会忽略它，
  autogen 本月 0 提交却返回 100 位"贡献者"。
- **CSS Grid 溢出**：文本列写 `1fr` 会被长描述撑破最小宽度，把右侧数值挤出画布。
  必须写 `minmax(0,1fr)`。这是模板 A 数值被裁切的根因。
- **认证**：脚本依次尝试 `GITHUB_TOKEN` 环境变量 → `gh auth token` → 匿名 REST。
  没有 token 时**不再直接失败**，而是自动退回匿名 REST 搜索（search 10 次/分钟、
  core 60 次/小时，字段比 GraphQL 少）。登录后可用 `gh auth login` 拿到 5000 次/小时的额度。

## 主题榜自动识别

内置 32 个主题的登记表（`parse_intent.py` 的 `THEME_REGISTRY`）。
用户说「X 相关的仓库」「X 生态的项目」时，自动改用 topic 搜索 + 关键词过滤：

```bash
python make_poster.py "最火的 rust 项目 top 10" --outdir ./output
```

**支持中文别名**：「提示词工程」→ prompt、「大模型」→ llm、「智能体」→ agents、
「容器」→ docker、「云原生」→ kubernetes、「前端框架」→ react。

**每个主题标注搜索策略**，因为不同主题在 GitHub 上的标签质量差别很大：
- `topic` 策略（多数主题）：`topic:xxx` + `must-mention` 过滤
- 泛化严重的 topic 已从表里移除（如 `topic:cursor` 被当成「AI 编辑器」）

**故意不收录的主题**：cursor、vscode —— 两者本体都是闭源商业产品，
GitHub 上没有有意义的官方仓库，搜出来的只会是第三方集成与噪音。

**库类需求不走主题榜**：「最火的 Python 库」应走 library 口径。
判定规则是「query 以库/框架类词结尾」，这样「react 生态的库」（说的是生态）
仍走主题榜。

---

## 统计口径

- **`skill` 严格口径**：排除技能合集/框架库、精选列表（awesome-*）、教程书籍型、无技能特征的仓库。
  用于「最火的 Skill 榜单」这类需求。
- **`repo` 通用口径**：只排除精选列表与 fork/归档仓库，合集与普通项目都保留。
  用于「最火的 AI Agent 框架」这类需求。
- **`library` 语言库口径**（新增）：在语言白名单基础上，要求**有打包文件**
  （`pyproject.toml` / `setup.py`），并排除教程/清单/应用型项目。
  用于「最火的 Python 库」「最火的 Go 库」这类需求。

`auto` 会按搜索词判断：含 skill / agent skill / 插件 => skill 口径；
含 库/library/框架/framework => library 口径；否则 repo 口径。

**为什么必须区分**：`morluto/rea`(510k)、`mattpocock/skills`(357k)、`obra/superpowers`(344k)、
`anthropics/skills`(212k) 这类是技能**合集**，与「十大 Skill」的语义不符。

### library 口径的实战要点

1. **搜索要用库语义，不能用语言语义**。
   `topic:python` 前十里全是 AutoGPT、ComfyUI 这类**应用**，不是库。
   正确写法：`--query "(library OR framework OR toolkit OR package) language:Python stars:>8000"`。
2. **主体语言用 `--lang` 指定**：`--lang "Python,Jupyter Notebook,IPython"`。
   会排除 `tensorflow`(C++)、`astral-sh/uv`(Rust) 这类多语言项目。
3. **打包文件是主判据**，比关键词可靠。
4. **排除教程/清单只看仓库名与描述的模式**（`awesome-`、`-tutorial`、`-from-scratch` 等），
   **不要看 topics** —— pytorch、fastapi 这类正经库的 topics 里也带 `tutorial`、`learning`，
   用 topics 判定会大量误伤（实测 fastapi 曾因此被排除）。

## 分类标签引擎

分类标签由 `fetch_github_data.py` 的 `guess_tag()` / `guess_lib_tag()` /
`guess_agent_tag()` / `guess_tech_tag()` 给出，四套规则都走同一套匹配引擎。

匹配引擎做的是**分词 + 词边界**，而不是朴素的 `key in blob` 子串匹配。
早期用子串匹配时会大量误判：

| 关键词 | 误伤 | 旧标签 | 现在 |
|---|---|---|---|
| `cve` | archive | 安全 | 不再命中 |
| `doc` | docker | 写作 | 不再命中 |
| `ui` | build / guide | 设计 | 不再命中 |
| `api` | rapid | 工具 | 不再命中 |
| `bot` | robot | 工具 | 不再命中 |
| `cli` | client | 工具 | 不再命中 |
| `book` | notebook | 写作 | 不再命中 |

规则：

1. 文本先切成单词（`[a-z0-9]+`），中文关键词走子串匹配。
2. 短词走「整词匹配白名单」保护：`cve ui ux rag api doc book news bot cli`。
3. 长词允许前缀 / 包含匹配（`writ`→writing、`vulnerab`→vulnerabilities）。
4. 多词关键词（`web framework`、`design-doc`）要求各部分都命中。
5. **顺序即优先级**：具体领域排在泛化词之前，规则表见 `TAG_RULES`。

通用分类清单：安全 / 架构 / 聊天界面 / 推理部署 / 模型训练 / 深度学习 /
爬虫 / 抓取 / 幻灯片 / 知识图谱 / 研究 / 写作 / 数据与文档 / 设计 / 工程规范 / 工具。

> 自动标签只到「领域」粒度。要更细的分类（如「网页幻灯片」vs「模板库」vs「格式转换」），
> 在数据快照里直接覆盖 `tag` 字段后重渲染即可。

回归测试：`python tests/test_tagging.py`（29 项，纯标准库）；同一批用例也已并入 `tests/test_e2e.py` 的离线套件，CI 会一并执行。

## 主指标可切换（活跃度类榜单必用）

榜单按什么排序，图上就该显示什么指标。默认主指标是 Star；
做「本周 / 本月最活跃」这类榜单时，要把主指标换成活跃度数值，
否则条形长度按 Star 画，看着就不像按活跃度排序。

`render_poster.py` 支持切换主指标：

| 参数 | 说明 | 默认 |
|---|---|---|
| `--metric` | 指标预设，一键设定字段与标签 | `stars` |
| `--value-field` | 主指标字段（items 里的键） | 见预设 |
| `--value-label` | 主指标标签（表头、右侧数字下方） | 见预设 |
| `--value-sub-field` | 次要指标字段 | 见预设 |
| `--value-sub-label` | 次要指标标签 | 见预设 |
| `--value-full` | 主指标用千分位精确显示（默认紧凑写法 12.3k） | 关 |

切换后，**条形长度 / 右侧数字 / 表头标签 / KPI 汇总卡**全部跟着主指标走。

`--metric` 预设表（`--value-*` 可再逐项覆盖预设）：

| `--metric` | 主字段 | 主标签 | 辅助字段 | 辅助标签 |
|---|---|---|---|---|
| `stars` | `stars` | STAR | `forks` | FORKS |
| `contributors` | `contributors_dec` | CONTRIBUTORS | `commits_dec` | COMMITS |
| `commits` | `commits_dec` | COMMITS | `contributors_dec` | CONTRIBUTORS |
| `merged_prs` | `merged_prs` | MERGED PRs | `contributors_dec` | CONTRIBUTORS |

例：自定义字段（数据里每项带 `month_commits` / `month_releases`）

```bash
python render_poster.py --data data.json --template a --out out.png \
    --value-field month_commits --value-label "本月提交" \
    --value-sub-field month_releases --value-sub-label "本月发版" --value-full
```

## 活跃度榜（按本月社区贡献排序）

「最火」按 Star 排序；「最活跃」按**本月有多少真人开发者真正在参与贡献**排序。
两者是不同的榜单，不可混用。

```bash
python make_poster.py "本月最活跃的10个 AI Agent工具" --activity --all-templates --svg
```

**主指标**：本月独立人类贡献者数（`--metric contributors`，默认）。
辅助指标：本月提交数（`commits`）、本月合并 PR 数（`merged_prs`）。

### 为什么主指标是「独立贡献者数」

实测对比（同一批仓库）：

| 仓库 | 本月提交数 | 本月独立贡献者 | 说明 |
|---|---|---|---|
| okou-ai/okou | 4042 | 8 | 单人 + 自动化刷量 |
| loopx-project/loopx | 7029 | 15 | 845 次是 bot 提交 |
| crewAIInc/crewAI | 181 | 44 | 真实社区协作 |
| microsoft/autogen | 0 | 0 | 本月完全停更（但 62k Star） |

**提交数会被自动化提交刷高**，独立贡献者数才是社区真实规模。
反例也要记住：autogen 有 62k Star 但本月 0 提交 —— 它不该出现在活跃榜。

### 开跑前先做基准（别跳过这 60 秒）

**新增取数能力时，先跑 `scripts/bench_api.py` 选定接口，再开全量。**

```bash
python scripts/bench_api.py
```

它用 3 个代表性仓库（中速 / 超大 / 极活跃）实测各方案，
输出耗时、响应体积、配额消耗，并**交叉验证两方案的作者数是否一致**。

真实对比（2026-12-26 实测）：

| 接口 | 3 仓库 2 页耗时 | 响应体积 | 配额 |
|---|---|---|---|
| REST `/commits?since=` | 53.4 s | 2319 KB | 100 次请求 = 1 点 |
| GraphQL `history(first:100)` | 9.1 s | 26 KB | **1 页 = 1 点** |

GraphQL 快 5.9 倍、轻 91 倍。而且交叉验证暴露了更严重的问题：
**orca 的作者数 REST 算成 26、GraphQL 算成 35** —— REST 响应被截断
（IncompleteRead），捞不全作者，统计结果本身就不可靠。

> 实战教训：上一轮做活跃度榜时，没先测性能就直接开跑，
> REST 路线跑了 47 分钟且差点打爆配额，换 GraphQL 后同样 750 个候选
> 只需 13 分钟。**早测 5 分钟，省下 47 分钟。**

### 抓取实现（踩过的坑，改动前必读）

1. **统计提交数必须用按时间过滤的接口**，
   **不能用 `REST /contributors?since=`** ——
   实测 GitHub 会忽略 `/contributors` 的 since 参数：
   autogen 本月 0 提交，`/contributors` 却返回 100 位"贡献者"（全是历史数据）。
   GraphQL `history(since:)` 与 REST `/commits?since=` 都准确
   （已交叉验证：deer-flow 164 人、crewAI 44 人、autogen 0 人，两条链路吻合）。

2. **贡献者统计优先用 GraphQL，不要用 REST `/commits`**。实测对比
   （同一仓库、同一页）：

   | 接口 | 单页耗时 | 单页响应 | 配额 |
   |---|---|---|---|
   | REST `/commits?per_page=100` | 11.15 s | 535.7 KB | 100 次请求 = 1 点 |
   | GraphQL `history(first:100)` | 1.61 s | 4.4 KB | **1 页 = 1 点** |

   GraphQL 快 7 倍、轻 120 倍，且大仓库不会 `IncompleteRead`。
   REST 只保留为 GraphQL 配额耗尽时的降级路径。

3. **GraphQL 查询里不要带 `rateLimit` 字段** —— 它会重复计费，
   实测加上后 1400 个候选各翻 12 页瞬间打爆 5000 点配额。
   要看配额就用独立的 `query { rateLimit { ... } }` 单独查。

4. **候选池用 REST `/search/repositories`**（配额独立，每分钟 10 次），
   不要用 GraphQL 大搜索。REST search 单次最多 100 条，主题多时需节流。

5. **先用 `pushedAt` 零成本预筛**，滤掉「本月没推过」的仓库，再做重量级统计。

6. **贡献者统计必须翻页**。只扫前 600 条会严重低估：
   orca 本月 12446 提交，扫 600 得 98 人，扫 2500 得 187 人。
   `--max-pages` 默认 25（2500 条）。

7. **bot 要按登录名过滤**（`dependabot`、`github-actions`、`claude`、
   `cursor`、`copilot` 等）。匿名提交（未绑定 GitHub 账号）单独计数。

8. **REST 翻页大仓库会 `IncompleteRead`**，脚本已内置退避重试。

### 候选过滤（避免 topic 泛化误收）

Agent 类 topic 质量参差，混进不少非 Agent 项目。已实测排除：

- **通用软件**：数据库客户端（t8y2/dbx）、通用工作流平台（n8n-io/n8n）——
  它们只是打了 agent 类 topic，本职不是 Agent 工具
- **教程/清单/合集**：awesome-*、*-tutorial、roadmap 等
- **非 Agent 领域**：游戏、区块链、办公套件等

`EXCLUDE_REPO_PAT` / `EXCLUDE_NAME_PAT` / `AGENT_NEGATIVE_PAT` 三张表 + 正向
`AGENT_CORE_PAT` 判定（名称/描述/topics 任一命中才算 Agent 生态项目）。

### 性能实测

| 方案 | 750 候选耗时 | 结果 |
|---|---|---|
| REST `/commits` 路线 | 47 分钟 | 差点打爆配额 |
| GraphQL `history` 路线 | 13 分钟 | 零失败 |

## 热度榜（按 Star 增速排序）

「最火」按累计 Star 排，「最热」按 **Star 增速**（stars ÷ 项目年龄）排，
「最活跃」按本月独立贡献者数排。三个榜单语义不同，不可混用。

```bash
python make_poster.py "本月最热的10个 AI Agent工具" --hot --all-templates --svg
```

**主指标**：Star 增速（`--metric velocity`）。
**副指标**：本月合并 PR 数 + 本月提交数。

### 为什么不用累计 Star

累计 Star 会被老项目碾压（rea 51 万 Star / 256 天、hermes-agent 27.6 万 / 522 天），
完全反映不出「谁在起量」。

### 增速的已知局限（务必知道）

GitHub 不提供 Star 增长历史，增速只能用 `累计 Star ÷ 存续天数` 近似。
**这个算法对老项目系统性有利**：

| 项目 | 累计 Star | 年龄 | 增速 | 本月合并 PR |
|---|---|---|---|---|
| hermes-agent | 276,275 | 522 天 | 529/天 | 3,814 |
| opensky | 8,561 | 12 天 | 713/天 | 277 |

opensky 实际增速是 hermes-agent 的 3 倍，却排在它后面。
所以榜上会同时出现「老牌高星项目」与「本月新爆项目」两类 ——
**这正是想要的对比**，副指标「本月合并 PR / 提交数」用来区分二者的真实参与度。

### 「围观」与「真实参与」的实测差距

freefall：43,782 Star，但本月只有 16 个合并 PR、84 次提交。
hermes-agent：276,275 Star，本月 3814 个合并 PR、12526 次提交。

**Star 衡量的是围观，PR 与提交数才反映真实参与。**
本榜主指标是围观热度，副指标给出真实参与，两者并列呈现。

### 副指标为什么是 PR + 提交两个

有些项目不走 PR 流程。实测 deepseek-harness 本月合并 PR = 0，
但提交 2279 次 —— 直接 push 主分支。只看 PR 会误判它不活跃。

### 候选过滤：只靠 topic 蹭标签的不算

topic 泛化会让大量无关项目混进来。实测 cleanyourtv（Android TV 去广告工具）
只因打了 `claude-code` topic 就被判成 Agent 工具，还冲到增速榜第 9。

**判定规则**：名称 + 描述必须命中 Agent 核心词（不看 topics），
才算属于 Agent 生态 —— `AGENT_NAME_DESC_PAT`。

## 单项目介绍卡

榜单给的是"谁最热"，介绍卡给的是"这东西我该不该用"。两者配套使用。

`scripts/render_card.py` 生成单项目介绍卡，**三套配色与三个主模板一一对应**
（dark→模板 A、cream→模板 B、indigo→模板 C），画布同为 **1080x1440**（输出 2160x2880），
因此可以与榜单长图无缝拼接。

### 卡片的三个层次（按用户决策路径）

| 层 | 回答 | 字段 |
|---|---|---|
| ① 3 秒看懂 | 这是啥？跟我有关吗？ | 编号徽标、形态徽标、一句话定位、3 个能力关键词、它替你做什么 |
| ② 5 分钟能用 | 我装得上吗？要多折腾？ | 一行安装命令、上手第一手（+ 输出说明）、适合谁 / 不适合谁 |
| ③ 敢不敢用 | 它还活着吗？能商用吗？ | 数据条（★ / 合并 PR / 许可证 / 最后更新）、仓库链接 |

### 从榜单快照一键生成骨架

批量出卡时不用手工整理数据：`scripts/make_cards_data.py` 读榜单的数据快照，
自动填好能自动填的字段，留待人工（或 LLM）补的字段统一打上 `【待补】` 前缀。

```bash
# 只用快照里的数据（离线也能跑）
python scripts/make_cards_data.py --snapshot output/<日期>-<主题>-数据快照.json --out cards.json

# 顺带探测目录结构、读 README 抽安装命令与用法（需要 token）
python scripts/make_cards_data.py --snapshot ... --out cards.json --probe --fetch-install
```

| 自动填 | 留待人工补 |
|---|---|
| 编号 / 项目名 / owner / 仓库链接 | 一句话定位（≤24 字，带用户角色） |
| 形态徽标（按目录与 topics 推断） | 它替你做什么（3 条） |
| 适配平台（Claude Code / Codex / Cursor…） | 适合谁 / 不适合谁 |
| 关键词（topics 去噪后，不足用描述补齐） | 上手第一手 + 输出说明 |
| 数据条：★ / 合并 PR / 许可证 / 最后更新 | |
| 安装命令与用法（`--fetch-install` 时从 README 抽取） | |

抽取安装命令会跳过 `npm ci` / `npm run build` 这类开发脚本，抽取用例会跳过
输出/测试结果块（`expected {...}`、`PASS` 等），避免抽到无关内容。

### 批量补写中文文案

骨架里 `【待补】` 的字段可以批量生成初稿。`scripts/fill_card_text.py` 提供三种模式，
不绑定任何一家模型服务：

```bash
# ① 直接调 OpenAI 兼容接口（凭据取 OPENAI_API_KEY）
python scripts/fill_card_text.py --cards cards.json --out cards_filled.json --backend llm \
    --base-url https://api.example.com/v1 --model your-model --readme

# ② 导出待填提示词，拿去任意 LLM / 对话里跑
python scripts/fill_card_text.py --cards cards.json --out prompts.md --backend prompts --readme
#    把 LLM 返回的 JSON 存成 responses.json，然后：
python scripts/fill_card_text.py --cards cards.json --responses responses.json \
    --out cards_filled.json --backend merge
```

提示词里会带上项目自述、README 摘要、形态、适配平台、关键词与安装命令，
并要求模型只输出 JSON（定位句 / 能力 3 条 / 适合谁 / 不适合谁 / 上手示例 / 输出说明）。
合并时会**校验字段、只覆盖仍是 `【待补】` 的位置**，不碰已经写好的文案。

回归测试：`python tests/test_cards_data.py`（40 项，不联网）、`python tests/test_fill_card_text.py`（22 项，不联网）。

### 用法

```bash
python scripts/render_card.py --data cards.json --outdir output/cards
python scripts/render_card.py --data cards.json --outdir output/cards --themes dark
```

`cards.json` 是一个列表，每项：

```json
{
  "rank": 1, "name": "demo-skill", "owner": "someone", "title": "demo-skill",
  "form": "SKILL", "hosts": ["Claude Code", "Codex"],
  "positioning": "一句话说明它替用户做什么",
  "keywords": ["关键词一", "关键词二"],
  "capabilities": [{"t": "能力一", "d": "说明一"}],
  "install": "npx skills add someone/demo-skill",
  "usage": "/demo   # 触发",
  "usage_note": "输出：一份结果。",
  "fit_for": ["适合的人"], "not_for": ["不适合的人"],
  "stats": [{"v": "1.2k", "k": "STAR"}, {"v": "MIT", "k": "许可证"}],
  "foot_left": "github.com/someone/demo-skill",
  "foot_right": "数据快照 2026-12-30"
}
```

> 文案建议：定位句 ≤ 24 字并带上用户角色；"不适合谁"写得越具体越有用；
> 安装命令直接抄 README 原文，不要自己编。

回归测试：`python tests/test_card.py`（27 项，不联网；有浏览器时额外校验 PNG 尺寸）。

## 输出目录结构

```
output/20261225-Skill-10/
├── 20261225-Skill-10-模板A-暗色终端.png      2160×2880
├── 20261225-Skill-10-模板A-暗色终端.svg      矢量版（foreignObject，文字可编辑）
├── 20261225-Skill-10-模板B-纸面编辑部.png
├── 20261225-Skill-10-模板B-纸面编辑部.svg
├── 20261225-Skill-10-模板C-卡片数据.png
├── 20261225-Skill-10-模板C-卡片数据.svg
├── 20261225-Skill-10-数据快照.json            原始数据 + 快照时刻
└── 20261225-Skill-10-说明.md                  榜单表格 + 来源说明
```

**SVG 说明**：采用 `foreignObject` 内嵌 HTML，文字是真矢量可改。但 Inkscape 等部分设计软件对
foreignObject 支持有限——跨软件编辑请用 PNG；浏览器/Figma/现代 Markdown 渲染器中完全正常。

## 渲染环境

脚本自动按顺序查找渲染器：playwright 的 `chrome-headless-shell` → playwright 的 `chrome` →
系统 Chrome → Edge → macOS Chrome。
找不到时报错并提示安装（`npx playwright install chromium` 或装 Chrome/Edge）。

**必须带的 chromium 参数**（少了会 GPU 进程崩溃）：
`--no-sandbox --disable-gpu --disable-gpu-compositing --disable-software-rasterizer --in-process-gpu`

## 脚本清单

| 脚本 | 作用 |
|---|---|
| `parse_intent.py` | 自然语言 → 结构化参数（query/limit/template/画幅） |
| `fetch_github_data.py` | GraphQL 抓取 + 口径过滤 + 自动分类（按 Star 排序） |
| `fetch_activity_data.py` | 活跃度抓取：按本月社区贡献排序（独立贡献者/提交/PR） |
| `bench_api.py` | 方案选型基准：开跑前实测各接口的耗时/体积/配额并交叉验证 |
| `render_poster.py` | 数据 + 模板 → HTML → PNG/SVG（`--metric` 切换主指标） |
| `make_poster.py` | 一键串联全流程 + 生成说明文档（`--activity` 走活跃度口径） |

单独调用各阶段：

```bash
python fetch_github_data.py --query "agent skill" --limit 10 --scope skill --out data.json
python render_poster.py --data data.json --template a --out out.png
python render_poster.py --data data.json --template a --out out.svg
```

## 常见问题

| 现象 | 原因 | 处理 |
|---|---|---|
| `HTTP 502` | GitHub GraphQL 抖动 | 脚本已自动重试 3 次，仍失败则稍后重试 |
| `GraphQL 请求失败` + 401/403 | token 无效 | `gh auth login` 重新登录 |
| 只抓到 2-3 个仓库 | 口径过严 | 加 `--scope repo` 或 `--keep-all` |
| 图上显示英文描述 | 未提供中文说明 | 用 `--desc-file` 或回填 `desc` 字段后重渲染 |
| 条目被裁切 | 条数过多或描述过长 | 减少 `--limit`，或缩短中文描述 |
| 渲染器找不到 | 未装 Chrome/Edge | `npx playwright install chromium` |
| `API rate limit already exceeded` | GraphQL 5000 点/小时被打爆 | 活跃度脚本已改用 GraphQL 轻量翻页路线；等配额重置或降低 `--workers` |
| 贡献者数明显偏小 | `--max-pages` 太小，只扫了前 N 页提交 | 调大 `--max-pages`（默认 25，即 2500 条） |

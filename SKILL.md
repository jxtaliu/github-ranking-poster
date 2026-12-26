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

**默认显示「大象AI Lab」标识**，位于左上角，形状为几何抽象象头（对称大耳 + 象鼻 + 象牙 + 镂空双眼）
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
- 模板 C：左上角品牌行，「大象AI Lab」与「GITHUB ·」之间有竖线分隔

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
否则条形长度按 Star 画，看着就不像按活跃度排序的。

`render_poster.py` 支持切换主指标：

| 参数 | 说明 | 默认 |
|---|---|---|
| `--value-field` | 主指标字段（items 里的键） | `stars` |
| `--value-label` | 主指标标签（表头、右侧数字下方） | `STAR` |
| `--value-sub-field` | 次要指标字段 | `forks` |
| `--value-sub-label` | 次要指标标签 | `FORKS` |
| `--value-full` | 主指标用千分位精确显示（默认紧凑写法 12.3k） | 关 |

切换后，**条形长度 / 右侧数字 / 表头标签 / KPI 汇总卡**全部跟着主指标走。

例：做「本月提交数」活跃榜（数据里每项带 `month_commits` / `month_releases`）

```bash
python render_poster.py --data data.json --template a --out out.png \
    --value-field month_commits --value-label "本月提交" \
    --value-sub-field month_releases --value-sub-label "本月发版" --value-full
```

配套取数（一次请求拿到区间内的**精确提交总数**，用 Link 头的 last 页码）：

```python
import re, urllib.request
def commits_since(repo, since):
    url = f"https://api.github.com/repos/{repo}/commits?since={since}&per_page=1"
    req = urllib.request.Request(url, headers={"User-Agent": "x"})
    with urllib.request.urlopen(req) as r:
        link = r.headers.get("Link") or ""
    m = re.search(r'page=(\d+)>; rel="last"', link)
    return int(m.group(1)) if m else 0
```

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
| `fetch_github_data.py` | GraphQL 抓取 + 口径过滤 + 自动分类 |
| `render_poster.py` | 数据 + 模板 → HTML → PNG/SVG（`--source` 控制页脚数据来源标注） |
| `make_poster.py` | 一键串联全流程 + 生成说明文档 |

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

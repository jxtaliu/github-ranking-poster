# Changelog

本文件记录 `github-ranking-poster` 的重要变更。
格式参考 [Keep a Changelog](https://keepachangelog.com/zh-CN/1.1.0/)，
版本号遵循 [语义化版本](https://semver.org/lang/zh-CN/)。

---

## [Unreleased]

### 修复
- **分类标签误判**：打标引擎从朴素子串匹配（`key in blob`）改为分词 + 词边界匹配。
  `cve`→archive、`doc`→docker、`ui`→build、`api`→rapid、`bot`→robot、
  `cli`→client、`book`→notebook 造成的误判全部消失。
  新增回归测试 `tests/test_tagging.py`（29 项），并把打标回归用例并入 `tests/test_e2e.py` 的离线套件，CI 会一并执行。
- **页脚数据来源**：模板页脚原先硬编码「GitHub GraphQL API」，
  现支持 `render_poster.py --source` 显式标注实际来源。

### 增强
- **无 token 也能跑**：`fetch_github_data.py` 在找不到 GitHub 凭据时不再直接退出，
  自动退回匿名 REST 搜索（`rest_search` + `rest_dir_entries` 补目录信息），
  并在日志中提示限流更低、建议登录。
- **新增分类**：幻灯片 / 深度学习 / 模型训练 / 推理部署 / 数据与文档 / 爬虫 / 抓取 / 聊天界面，
  并按「具体领域优先」重排 `TAG_RULES` 顺序。


## [Unreleased]

### 计划中
- 支持自定义品牌标识（目前仅内置「大象AI Lab」）
- 增加横向 16:9 与方形 1:1 的模板适配（渲染器已支持参数，模板尚未逐一定制排版）

---

## [0.2.0] — 2026-12-25

### 新增
- **`--llm-tools` 严格大模型工具口径**：三层过滤 ——
  ① 必须沾大模型核心（llm/agent/mcp/推理/prompt/模型服务…）
  ② 排除邻域（图像/视频/音频/3D/游戏/笔记/办公套件/精选列表…）
  ③ 仅靠协议词（mcp/tool use）命中的不算数 ——
  MRNote 这类 AI 办公套件也支持 MCP，但它不是大模型工具。
  配套 10 类大模型工具专用分类，含「桌面 / 电脑操作 Agent」等新品类。
- **`--domain-only` 口径**：只要求沾该领域，不要求 Skill 形态。
  用于「最火的10大制作音频项目」这类需求 —— 音频项目形态差异很大
  （有的是 Skill，有的是完整应用），不能一律按 Skill 口径筛。
- **audio 领域**：新增到制作类领域表（现共 8 个领域），
  并配了 8 类音频专用分类（语音克隆 / TTS 语音合成 / 语音识别 /
  音乐生成 / 有声内容 / 音频处理 / 语音 Agent / 音频工具）。
- **制作类主题识别与筛选**（domain-skill 口径）：「10 个最火的 PPT 制作 Skill」
  「最好的海报 Skill」这类需求自动识别，支持 7 个领域
  （ppt / poster / video / image / website / document / chart）。
  判定要求「既是该领域的、又是 Skill 形态」，用两级关键词区分强信号与泛用词。
- **`--extra-queries` 多查询合并**：用 `|` 分隔（**不能用逗号** ——
  GitHub 搜索语法里的 `in:name,description` 本身含逗号，会把查询切碎）。
- **主题榜自动识别**：内置 32 个主题的登记表（claude / openai / rust / react /
  mcp / tailwind / fastapi / remix / electron / docker / kubernetes …），
  说「X 相关的仓库」「X 生态的项目」即可自动走 topic 搜索 + 关键词过滤。
  支持中文别名（「提示词工程」→ prompt、「大模型」→ llm、「智能体」→ agents）。
- **编程语言 / 生态主题分类规则**（12 类）：编辑器 IDE / 前端框架 / 后端服务端 /
  数据库 / 容器云原生 / 桌面应用 / AI-LLM / 终端 CLI / 编程语言 / 安全 /
  学习资源 / 开发工具，含对应配色。
- **`--must-mention` 主题关键词过滤**：仓库名或描述必须包含指定关键词
  （逗号分隔，忽略大小写）。用于「claude 相关的仓库」这类主题筛选。
  关键设计：**只看名称与描述，不看 topics** —— 否则 AutoGPT、dify 这类
  仅因打了 claude topic 的项目会被误收进来。
- **Agent 生态专用分类规则**（8 类）：Agent 框架 / 编码 Agent / 上下文记忆 /
  模型网关代理 / 提示词逆向 / 技能包 / 聊天客户端 / 开发实践，
  含对应配色。规则按「越具体越靠前」排序，避免被泛化关键词抢走。
- **`--workers` 并发参数**：目录信息补齐改为并发查询，默认 8、上限 16。
- **端到端测试** `tests/test_e2e.py`：115 项断言，覆盖解析、口径判定、分类、
  主题识别、品牌标识素材、三套模板渲染、SVG 内容完整性、实时抓取正确性。
  品牌标识素材、三套模板渲染、SVG 内容完整性、实时抓取正确性。
  不依赖 pytest，纯标准库，`--offline` 可跳过联网部分。
- **GitHub Actions CI**：`.github/workflows/ci.yml` 两个 job
  —— `test`（离线测试 + 联网抓取 + 浏览器渲染）与
  `lint`（语法检查、SKILL.md frontmatter 校验、品牌标识校验、工作区干净检查）。
- **CHANGELOG.md**：按 Keep a Changelog 格式维护变更记录。
- **`--scope library` 语言库口径**：主体语言须在 `--lang` 白名单内，
  且**有打包文件**（`pyproject.toml` / `setup.py`），并排除教程/清单/应用型项目。
  用于「最火的 Python 库」这类需求。
- **`--lang` 参数**：默认 `Python,Jupyter Notebook,IPython`。
  会排除多语言项目（`tensorflow` 是 C++、`astral-sh/uv` 是 Rust）。
- **库榜单专用分类规则**（11 类）：Web 框架 / AI-LLM / 数据处理 / 爬虫 /
  网络 API / CLI 工具 / 测试质量 / 安全加密 / 文档写作 / 并发性能 / 开发工具，
  并为每类补齐了模板 C 的配色。
- **`auto_scope` 自动识别**：话里含「库 / 框架 / framework / package」时
  自动走 library 口径；含 skill 类关键词时走 skill 口径；否则 repo 口径。
- **`--workers` 并发参数**：目录信息补齐改为并发查询，默认 8。

### 性能
- **目录信息补齐提速约 4.5 倍**：实测 60 个仓库的补齐耗时从 90 秒降到 20 秒
  （并发 1 → 8）。并发 8 是当前甜点，并发 10 无额外收益（瓶颈转移）。
  并发结果与串行结果严格一致（唯一差异是两次运行之间真实上涨的 Star 数）。
- 并发安全性：502 是「单个查询负载过重」导致，不是「请求太频繁」，
  因此并发不会加剧 502；仍限制并发上限 16 以避免 secondary rate limit。

### 修复
- **「项目」类需求被误判为 Skill 需求**：「最火的10大制作音频项目」说的是
  开源项目而非 Skill。现按话里的语义分流：提到 skill/技能 => 要求 Skill 形态；
  提到 项目/工具/库/应用 => 只要求领域。
- **跨领域描述误命中**：
  - diffusers 描述里写了 "audio generation"，但 topics 全是图像相关
    （image-generation / text2image），它是通用扩散模型库
  - video-shotcraft 描述里提了 "sound design"，但它是 AI 视频 skill
  → 加规则：topics 属于其它领域则排除；仅 weak 词命中时要求名称/topics 同向。
- **`--extra-queries` 用逗号分隔导致查询被切碎**：这是本次最隐蔽的 bug ——
  `slides skill in:name,description` 被切成 `slides skill in:name` + `description`，
  导致高星项目（frontend-slides 35k）根本搜不到。已改用 `|` 分隔。
- **PPT Skill 榜单混入非 PPT 项目**：genoffice（Office 套件，只因描述列举了
  Slides）、drawio-skill（画架构图）都会命中。已用强弱关键词分级 +
  「格式列举语境」排除解决。
- **主题榜会误收无关项目**：`topic:cursor` 在 GitHub 上被泛化成「AI 编辑器」，
  真正的 Cursor 项目（闭源商业产品，GitHub 无官方仓库）排不进前 20，
  而一堆 AI agent 项目挂着该标签。已把 cursor / vscode 从主题表移除，
  并为每个主题标注搜索策略（topic / keyword）。
- **topic 名错误**：`topic:next.js` 实际命中 0，已改为 `topic:nextjs`。
- **库类需求被误判为主题榜**：「最火的 Python 库」应走 library 口径。
  判定规则收紧为「query 以库/框架类词结尾」，
  这样「react 生态的库」（说的是生态）仍走主题榜。
- **GraphQL 组合查询触发 502**：主查询原本携带 4 个 `object(expression:)` 字段
  与 30 个仓库，会稳定触发 GitHub 侧 502（负载过重）。
  已拆为「主查询不带 object + `enrich_dirs()` 逐仓库补齐」两步。
- **目录名被搜索词污染**：搜索词含 GraphQL 语法时，
  目录名会变成 `20261225-libraryORframeworkORtool` 这类噪音。
  `slugify` 已重构为从标题/搜索词提取主题词。
- **库榜单分类全部落到灰色**：新增分类未配���，领域分布条失去可读性。
- **模板 A 长标题折成三行**：标题字号下调并加 `word-break: keep-all`。
- **排除教程误伤正常库**：判定改看仓库名与描述的模式，不看 topics
  （`pytorch`、`fastapi` 的 topics 里也带 `tutorial`，曾被误排除）。

### 文档
- 补充 library 口径的实战要点：搜索要用库语义而非语言语义；
  打包文件是判断「是否为库」最可靠的判据。
- 记录 GraphQL 查询拆分的原因与踩坑清单。

---

## [0.1.0] — 2026-12-25

首个版本。

### 新增
- **三套视觉模板**：`a` 暗色终端风 / `b` 纸面编辑部风 / `c` 现代卡片数据风。
- **三种画幅**：竖版 3:4（1080×1440）、横版 16:9、方形 1:1；
  PNG 以 2 倍分辨率输出。
- **自然语言解析**：`parse_intent.py` 从一句话抽出主题、数量、风格、画幅，
  支持「十个」「10 个」「top 10」「前 5」等表述。
- **GitHub GraphQL 抓取**：一次请求取回 star / fork / 描述 / license /
  topics / 语言 / 根目录条目。
- **三套统计口径**：`skill` 严格 / `repo` 通用 / `auto` 自动判断。
  「技能合集」判定基于 `skills/` 子目录数量（≥4 即为合集），不依赖仓库名。
- **SVG 矢量输出**：`foreignObject` 内嵌 HTML，文字真矢量可编辑。
- **「大象AI Lab」品牌标识**：几何抽象象头图形标 + 字标，
  `currentColor` 随模板主色自适应，位于左上角。
- **一键流水线** `make_poster.py`：解析 → 抓取 → 渲染 → 生成说明文档。
- **GitHub Actions 端到端测试**、README 与 MIT License。

[Unreleased]: https://github.com/jxtaliu/github-ranking-poster/compare/v0.2.0...HEAD
[0.2.0]: https://github.com/jxtaliu/github-ranking-poster/compare/v0.1.0...v0.2.0
[0.1.0]: https://github.com/jxtaliu/github-ranking-poster/releases/tag/v0.1.0

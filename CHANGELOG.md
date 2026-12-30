# Changelog

本文件记录 `github-ranking-poster` 的重要变更。
格式参考 [Keep a Changelog](https://keepachangelog.com/zh-CN/1.1.0/)，
版本号遵循 [语义化版本](https://semver.org/lang/zh-CN/)。

---

## [Unreleased]

### 新增
- **文案补写脚本** `scripts/fill_card_text.py`：把骨架里 `【待补】` 的字段批量生成初稿。
  三种模式且不绑定模型服务：`llm`（OpenAI 兼容接口）/ `prompts`（导出提示词给任意 LLM 跑）/
  `merge`（校验并回填，只覆盖待补字段）。新增回归测试 `tests/test_fill_card_text.py`（22 项）。
- **卡片骨架生成器** `scripts/make_cards_data.py`（本轮增强：形态识别复合形态如
  `SKILL + CLI`、适配平台读 README、安装命令剔除行尾散文、API 调用加强重试、附带 `_desc_en` 上下文）：从榜单数据快照一键生成
  单项目介绍卡的数据骨架——自动填编号 / 形态 / 适配平台 / 关键词 /
  数据条（★、合并 PR、许可证、最后更新）/ 仓库链接，
  `--probe --fetch-install` 时还会探测目录结构、从 README 抽取安装命令与用法；
  需要人工补写的字段统一打上 `【待补】` 前缀。
  新增回归测试 `tests/test_cards_data.py`（32 项，不联网）。
- **活跃度榜单**：「本月最活跃的 N 个 AI Agent 工具」这类需求不再按 Star 排序，
  改按**本月社区贡献规模**排序。
  - 新增 `scripts/fetch_activity_data.py`：按 14 个 Agent 生态主题抓候选池
    （ai-agents / agentic-ai / agent-framework / multi-agent / agent-harness /
    agent-orchestration / agentic-workflow / ai-agent / autonomous-agents /
    llm-agent / agent-runtime / agent-platform / agent-memory / mcp），
    过滤教程/清单/合集与非 Agent 通用软件，再统计本月活跃度。
  - 主指标：**本月独立人类贡献者数**（按登录名过滤 bot 与自动化提交）。
    提交数会被自动提交刷高（okou 本月 4042 次提交只有 8 位真人），
    独立贡献者数才是社区真实规模。
  - 辅助指标：本月提交总数、本月合并 PR 数。
  - 新增 `make_poster.py --activity` 与 `--metric contributors|commits|merged_prs`。
- **`--metric` 指标预设**：`render_poster.py` 在 `--value-*` 之上加了便捷预设，
  一键切换主指标字段与标签（`--value-*` 仍可逐项覆盖预设）。
- **`bench_api.py` 方案选型基准**：新增取数能力时先跑它选定接口，
  再开全量。实测各接口的耗时 / 响应体积 / 配额消耗，
  并**交叉验证两方案的作者数是否一致**（REST 因 IncompleteRead 截断，
  orca 作者数会少算 9 个 —— 统计结果本身不可靠）。
  上一轮没先测就开跑，REST 路线耗时 47 分钟，换 GraphQL 后同批 750 候选
  只需 13 分钟。
- **`tests/test_activity.py`**：39 项离线测试，覆盖指标预设、bot 过滤、
  模板结构完整性、环形进度缩放、Grid 溢出防护与向后兼容。

### 新增
- **使用文档同步更新**：`20261225-使用文档.md` 补入「三种榜单口径」
  一节（热门/热度/活跃度的区别与各自实测依据）、三个取数脚本的分步调用示例、
  准确的凭据要求（热门榜可匿名跑，热度/活跃度榜必须登录），
  以及 GraphQL vs REST 的接口选型结论。
- **README 补齐用户向使用说明**：新增「三种榜单口径」（热门/热度/活跃度
  三者的区别、各自实测数据与选型建议）、「各榜可调参数」表、
  「Agent 候选池怎么圈」（含只靠 topic 蹭标签的误收案例）、
  「接口选型基准」用法，并同步更新目录结构与测试说明。
- **`make_poster.py --metric` 支持 `velocity` / `stars`**：
  此前 choices 里没有这两个，取数脚本却已经支持，属接口不一致。
- **热度榜**：「本月最热的 N 个 AI Agent 工具」这类需求，按 **Star 增速**
  （累计 Star ÷ 项目年龄）排序，与「热门榜」（累计 Star）和「活跃度榜」
  （本月独立贡献者数）构成三个语义互补的榜单。
  - 新增 `scripts/fetch_hot_data.py`：19 个 Agent 生态主题、1130 个候选，
    主指标 Star 增速，副指标为本月合并 PR 与本月提交数。
  - 新增 `make_poster.py --hot` 与 `--metric velocity`。
  - 副指标为何是 PR + 提交两个：deepseek-harness 本月合并 PR = 0，
    但提交 2279 次（直接 push 主分支），只看 PR 会误判它不活跃。
- **`tests/test_hot.py`**：31 项离线测试，覆盖 velocity 预设、增速格式化、
  KPI 标签、Agent 归属判定与向后兼容。

### 修复
- **Agent 归属判定过宽**：原先「名称/描述/topics 任一命中」即可，
  导致只靠 topic 蹭标签的无关项目混入。实测 cleanyourtv（Android TV
  去广告工具）因打了 claude-code topic 被判成 Agent 工具，还冲到增速榜第 9。
  现要求**名称 + 描述必须命中 Agent 核心词**（新增 `AGENT_NAME_DESC_PAT`），
  只看 topics 不算数。
- **增速数值格式割裂**：3980/天 显示成 `4.0k` 而 962/天 显示成 `962.2`。
  新增 `fmt_velocity`，统一为「一位小数 + /天」。
- **KPI 标签语义错误**：比率型指标（增速）不该写「累计」，
  现按指标类型自适应。
- **模板 meta 缺字段会崩**：模板函数被外部直接调用时若 meta 未带
  `kpi_prefix_*` 会 KeyError。新增 `ensure_meta` 统一补全。


- **CSS Grid 溢出**：三套模板的文本列用 `1fr` 会被长描述撑破最小宽度，
  把右侧数值挤出画布（模板 A 的贡献者数被裁切）。改为 `minmax(0,1fr)`，
  并把模板 A 数值列从 96px 加宽到 112px、辅助行加 `white-space:nowrap`。
- **Agent 分类标签优先级**：`deer-flow` 因 topics 带 `ai-gateway` 被标成
  「模型网关/代理」，`adk-python` 被标成「聊天客户端」，
  `claude-mem` 被标成「Agent 框架」。调整 `AGENT_TAG_RULES` 顺序：
  「上下文/记忆」提前、强框架信号早于「模型网关」，并把泛用词 `harness`
  降级到「多 Agent 协作」。
- **数值小数尾巴**：主指标是整数时（如贡献者数 273）不应显示成 `273.0`。
- **分类标签误判**：打标引擎从朴素子串匹配（`key in blob`）改为分词 + 词边界匹配。
  `cve`→archive、`doc`→docker、`ui`→build、`api`→rapid、`bot`→robot、
  `cli`→client、`book`→notebook 造成的误判全部消失。
  新增回归测试 `tests/test_tagging.py`（29 项），并把打标回归用例并入 `tests/test_e2e.py` 的离线套件，CI 会一并执行。
- **页脚数据来源**：模板页脚原先硬编码「GitHub GraphQL API」，
  现支持 `render_poster.py --source` 显式标注实际来源。

### 新增
- **单项目介绍卡渲染器** `scripts/render_card.py`：给榜单里的每个项目出一张介绍卡。
  三套配色与三个主模板一一对应（dark→A / cream→B / indigo→C），
  色值、字阶、装饰件均取自主模板 CSS；画布同为 1080x1440（输出 2160x2880），
  可与榜单长图无缝拼接。卡片按用户决策路径分三层：3 秒看懂 / 5 分钟能用 / 敢不敢用。
  新增回归测试 `tests/test_card.py`（27 项）。

### 增强
- **品牌字标重设计**：字标强调段改为**实心主色**（`.hi`），不再靠降低不透明度区分层级——
  中文字符降透明度会发灰、几乎看不清；中文品牌名另配更大的字号与字距。
- **品牌名通用化**：`--brand` 不再只认 `AI` 拆分，优先按「大象」拆分
  （如「刘大象Lab」→ `刘` + 实心主色`大象` + `Lab`），没有「大象」时再退回 `AI`。
- **默认品牌**改为「刘大象Lab」。
- **主指标可切换**：`render_poster.py` 新增 `--value-field` / `--value-label` /
  `--value-sub-field` / `--value-sub-label` / `--value-full`。
  切换主指标后，条形长度、右侧数字、表头标签与 KPI 汇总卡全部跟随主指标；
  活跃度类榜单（本周 / 本月最活跃）终于能用「本月提交数」而不是 Star 当主指标。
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
- **端到端测试** `tests/test_e2e.py`：82 项断言，覆盖解析、口径判定、分类、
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

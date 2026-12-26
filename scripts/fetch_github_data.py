# -*- coding: utf-8 -*-
"""GitHub 榜单数据抓取器 —— 基于 GraphQL API，一次请求取全部字段。

为什么用 GraphQL 而不是 REST：
  REST 逐个 GET /repos/{owner}/{repo} + GET /repos/{owner}/{repo}/contents/
  每仓库 2+ 次请求，判 10 个仓库就是 20+ 次，慢且极易触发限流。
  GraphQL 的 search + Tree.entries 一次请求就能拿到：
    star / fork / description / license / topics / 语言 / 创建时间
    + 根目录全部条目（用于判定是否为技能合集）
  10 个仓库 = 1 次请求。

认证：
  1. 环境变量 GITHUB_TOKEN / GH_TOKEN
  2. 已登录的 gh CLI（gh auth token）—— 推荐，5000 次/小时
  3. 匿名 REST（60 次/小时，很容易限流，不推荐）

用法：
  python fetch_github_data.py --query "agent skill" --limit 10 --out data.json
  python fetch_github_data.py --repos "anthropics/skills,pbakaus/impeccable" --out data.json
  python fetch_github_data.py --topic claude-skills --limit 10 --out data.json
  python fetch_github_data.py --query "AI Agent" --scope repo --limit 10 --out data.json
"""
import argparse
import json
import os
import re
import subprocess
import sys
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime

GQL_ENDPOINT = "https://api.github.com/graphql"
REST_SEARCH = "https://api.github.com/search/repositories"

# ---------------- 认证 ----------------
def get_token():
    for k in ("GITHUB_TOKEN", "GH_TOKEN"):
        v = os.environ.get(k)
        if v and v.strip():
            return v.strip()
    try:
        r = subprocess.run(["gh", "auth", "token"], capture_output=True, text=True, timeout=20)
        if r.returncode == 0 and r.stdout.strip():
            return r.stdout.strip()
    except Exception:
        pass
    return None


def graphql(query, variables, token, retries=3):
    """执行 GraphQL 查询，带指数退避重试。

    直接走 HTTP 更可控（gh CLI 的 --raw-field 会把所有变量当字符串传，
    导致 $n: Int! 类型校验失败）。
    GitHub GraphQL 偶发 502/503，重试即可恢复。
    """
    headers = {
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json",
        "Accept": "application/vnd.github+json",
        "User-Agent": "github-ranking-poster",
    }
    body = json.dumps({"query": query, "variables": variables}).encode("utf-8")
    last = ""
    for attempt in range(retries):
        try:
            req = urllib.request.Request(GQL_ENDPOINT, data=body, headers=headers)
            with urllib.request.urlopen(req, timeout=180) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            if data.get("errors"):
                msg = data["errors"][0].get("message", "GQL error")
                # 查询本身有问题（不是网络抖动）=> 不重试
                raise RuntimeError(msg)
            return data["data"]
        except RuntimeError:
            raise
        except urllib.error.HTTPError as e:
            last = f"HTTP {e.code}"
            if e.code in (401, 403, 422):
                raise RuntimeError(f"{last}（认证或查询被拒，token 可能无效）")
            if e.code not in (500, 502, 503, 504):
                raise
        except Exception as e:
            last = str(e)[:120]
        if attempt < retries - 1:
            time.sleep(2 ** attempt)
    raise RuntimeError(f"GraphQL 请求失败（重试 {retries} 次）：{last}")


_GH = {}


def _gh_ok():
    if "ok" not in _GH:
        try:
            r = subprocess.run(["gh", "auth", "status"], capture_output=True, text=True, timeout=20)
            _GH["ok"] = r.returncode == 0
        except Exception:
            _GH["ok"] = False
    return _GH["ok"]


def rest_search(query, token, per_page=30):
    """REST 搜索（仅用于 GraphQL 不可用时的兜底）。"""
    import urllib.parse
    headers = {
        "Accept": "application/vnd.github+json",
        "User-Agent": "github-ranking-poster",
    }
    if token:
        headers["Authorization"] = "Bearer " + token
    qs = urllib.parse.urlencode({
        "q": query, "sort": "stars", "order": "desc", "per_page": per_page,
    })
    req = urllib.request.Request(f"{REST_SEARCH}?{qs}", headers=headers)
    with urllib.request.urlopen(req, timeout=120) as resp:
        return json.loads(resp.read().decode()).get("items", [])


# ---------------- GraphQL 查询 ----------------
# 主查询：只取基础字段。实测把 4 个 object(expression) 字段与 30 个仓库放在
# 同一个查询里会触发 GitHub 侧 502（负载过重），拆开后就稳定。
# 目录信息（skills/ 计数等）由 enrich_dirs() 按需分批补。
QUERY = """
query($q: String!, $n: Int!) {
  search(query: $q, type: REPOSITORY, first: $n) {
    repositoryCount
    nodes {
      ... on Repository {
        nameWithOwner
        name
        owner { login }
        stargazerCount
        forkCount
        description
        createdAt
        homepageUrl
        isArchived
        isFork
        licenseInfo { spdxId }
        primaryLanguage { name }
        repositoryTopics(first: 10) { nodes { topic { name } } }
      }
    }
  }
}
"""

# 补充查询：按仓库逐个查（GraphQL 不支持批量传 repo）
# 注意：object(expression) 放进大搜索查询会触发 GitHub 侧 502，
# 必须拆成「主查询不带 object + 逐仓库补齐」两步。
QUERY_TREE = """
query($owner: String!, $name: String!) {
  repository(owner: $owner, name: $name) {
    skillMd: object(expression: "HEAD:SKILL.md") { __typename ... on Blob { byteSize } }
    skillsTree: object(expression: "HEAD:skills/") {
      __typename
      ... on Tree { entries { name type } }
    }
    tree: object(expression: "HEAD:") {
      __typename
      ... on Tree { entries { name type path } }
    }
    pkgFile: object(expression: "HEAD:pyproject.toml") { __typename }
    setupFile: object(expression: "HEAD:setup.py") { __typename }
  }
}
"""


def _fetch_one_dir(r, token):
    """取单个仓库的目录信息，失败时填默认值。"""
    try:
        data = graphql(QUERY_TREE, {"owner": r["owner"], "name": r["name"]}, token)
        node = (data.get("repository") or {})
        r["_has_skill_md"] = bool(node.get("skillMd"))
        r["_skills_count"] = len((node.get("skillsTree") or {}).get("entries") or [])
        r["_root_entries"] = [e["name"] for e in
                              ((node.get("tree") or {}).get("entries") or [])]
        r["_has_pkg"] = bool(node.get("pkgFile") or node.get("setupFile"))
    except Exception:
        r["_has_skill_md"] = False
        r["_skills_count"] = 0
        r["_root_entries"] = []
        r["_has_pkg"] = False
    return r



def rest_dir_entries(full_name, path="", token=None):
    """用 REST /contents 取某目录下的条目名列表，失败返回空列表。"""
    import urllib.parse
    headers = {
        "Accept": "application/vnd.github+json",
        "User-Agent": "github-ranking-poster",
    }
    if token:
        headers["Authorization"] = "Bearer " + token
    url = "https://api.github.com/repos/%s/contents/%s" % (
        full_name, urllib.parse.quote(path))
    try:
        req = urllib.request.Request(url, headers=headers)
        with urllib.request.urlopen(req, timeout=40) as resp:
            data = json.loads(resp.read().decode())
        if isinstance(data, list):
            return [x.get("name", "") for x in data if isinstance(x, dict)]
    except Exception:
        pass
    return []


def enrich_dirs_rest(repos, workers=4):
    """匿名模式补齐目录信息：根目录条目 / SKILL.md / skills/ 计数 / 打包文件。

    GraphQL 需要认证，匿名只能用 REST /contents：
      https://api.github.com/repos/<owner>/<repo>/contents/
    限流 60 次/小时，只查必要的数量。
    """
    import concurrent.futures

    def one(r):
        names = rest_dir_entries(r["full_name"])
        r["_root_entries"] = names
        r["_has_skill_md"] = "SKILL.md" in names
        if "skills" in names:
            r["_skills_count"] = len(rest_dir_entries(r["full_name"], "skills"))
        if ".agents" in names:
            r["_agents_count"] = len(rest_dir_entries(r["full_name"], ".agents"))
        if "pyproject.toml" in names or "setup.py" in names:
            r["_has_pkg"] = True
        return r

    with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as ex:
        list(ex.map(one, repos))
    return repos


def enrich_dirs(repos, token, workers=6):
    """并发补齐目录信息（skills/ 计数、根目录条目、SKILL.md、打包文件）。

    为什么必须拆开查：把 object(expression) 塞进大搜索查询会触发 502，
    拆成单仓库查询后稳定。

    为什么可以并发：502 是「单个查询负载过重」导致的，不是「请求太频繁」，
    所以并发不会加剧 502。GitHub GraphQL 配额 5000/小时，这里几十个请求可忽略。
    但仍限制并发数（默认 6），避免触发 secondary rate limit。
    """
    if not repos:
        return repos
    total = len(repos)
    done = [0]

    def task(r):
        out = _fetch_one_dir(r, token)
        done[0] += 1
        if done[0] % 10 == 0 or done[0] == total:
            print(f"  · 目录信息 {done[0]}/{total}", flush=True)
        return out

    workers = max(1, min(workers, 16, total))
    with ThreadPoolExecutor(max_workers=workers) as ex:
        list(ex.map(task, repos))
    return repos


def search_graphql(search_query, limit, token):
    """GraphQL 搜索，返回带根目录条目的仓库列表。"""
    # 多取一些，用于过滤后补足数量
    n = min(max(limit * 6, 30), 100)
    data = graphql(QUERY, {"q": search_query, "n": n}, token)
    nodes = data["search"]["nodes"]
    out = []
    for n_ in nodes:
        if not n_ or "nameWithOwner" not in n_:
            continue
        out.append({
            "full_name": n_["nameWithOwner"],
            "name": n_["name"],
            "owner": (n_.get("owner") or {}).get("login", ""),
            "stargazers_count": n_["stargazerCount"],
            "forks_count": n_["forkCount"],
            "description": n_["description"] or "",
            "created_at": (n_["createdAt"] or "")[:10],
            "homepage": n_["homepageUrl"] or "",
            "is_archived": n_["isArchived"],
            "is_fork": n_["isFork"],
            "license": ((n_.get("licenseInfo") or {}).get("spdxId")) or "-",
            "language": ((n_.get("primaryLanguage") or {}).get("name")) or "-",
            "topics": [t["topic"]["name"] for t in
                       ((n_.get("repositoryTopics") or {}).get("nodes") or [])],
            "_has_skill_md": False,
            "_root_entries": [],
            "_skills_count": 0,
            "_agents_count": 0,
        })
    return out, data["search"]["repositoryCount"]


def fetch_by_names(names, token):
    """按仓库名精确取数（走 GraphQL search 的 repo: 语法，一次搞定）。"""
    q = " ".join(f"repo:{n}" for n in names)
    repos, _ = search_graphql(q, len(names), token)
    # 保持调用方给定的顺序
    order = {n.lower(): i for i, n in enumerate(names)}
    repos.sort(key=lambda r: order.get(r["full_name"].lower(), 999))
    return repos


# ---------------- 判定 ----------------
# 根目录里这些名字 => 明确是「技能合集 / 框架包」
BUNDLE_DIRS = {
    "skills", "plugins", "agents", "commands", "catalog", "marketplace",
    "examples", "samples", "templates",
}
# 根目录里这些名字 => 教程/书籍/名单型仓库，不是技能
DOC_DIRS = {
    "docs", "book", "books", "tutorial", "tutorials", "guide", "guides",
    "awesome", "interview", "questions", "cheatsheet", "roadmap", "notes",
    "course", "curriculum",
}

# 语言库榜单的「主体语言」白名单（Python 生态）
PY_LIKE_LANGS = {"Python", "Jupyter Notebook", "IPython"}

# 判断「是库/框架」的正向特征（描述里出现即加分）
LIBRARY_MARKERS = (
    "library", "framework", "package", "toolkit", "sdk", "api-client",
    "python-library", "python-framework", "pip",
)
# 判断「不是库」的反向特征。
# 只看仓库名与描述的前缀/强模式，不看 topics ——
# 因为 pytorch、fastapi 这类正经库的 topics 里也会带 tutorial、learning 等词，
# 用 topics 判定会大量误伤（实测 fastapi 因 topics 含 tutorial 被排除）。
NON_LIBRARY_PATTERNS = (
    "awesome-", "awesome_", "best-of-", "list-of-", "collection-of-",
    "-tutorial", "-tutorials", "_tutorial", "-course", "-curriculum",
    "-roadmap", "-interview", "-cheatsheet", "-books", "-book",
    "-from-scratch", "from-scratch", "-for-beginners", "-beginners",
    "-examples", "example-", "-notes", "-learning", "-learn-",
    "-guide", "guide-to-", "-tutorials", "-projects", "-practice",
    "system-design-primer", "hello-github", "free-programming-books",
)
# 明确的「应用/服务」特征（主语言 Python 但它是产品而非库）
APP_MARKERS = (
    "self-hosted", "selfhosted", "web-ui", "webui", "server",
    "docker-compose", "browser-extension", "desktop app", "gui app",
    "runs on your machine", "one-click", "all-in-one", "no-code",
    "drag and drop", "end-to-end platform", "turnkey",
)


def classify(repo, scope, langs=None, must_mention=None):
    """返回 (是否保留, 原因)。scope: skill | repo | library

    核心判据（GraphQL 一次取回，不额外发请求）：
      skills_count  = skills/ 目录下的子项数
      agents_count  = .agents/ 目录下的子项数

      - skills_count >= 4  => 技能合集（如 anthropics/skills=19、superpowers=15）
      - skills_count 在 1~3 => 单一技能包（如 taste-skill=2、security-audit=1）
      - 根目录有 SKILL.md      => 单一技能
      - 仓库名带 -skills/-collection => 合集
    """
    if repo["is_fork"]:
        return False, "fork 仓库"
    if repo["is_archived"]:
        return False, "已归档"

    # 主题关键词过滤：只看名称与描述，不看 topics
    if must_mention:
        ident = (repo.get("name", "") + " " + (repo.get("description") or "")).lower()
        if not any(k.lower() in ident for k in must_mention):
            return False, "未提及主题关键词"

    entries = set(repo["_root_entries"])
    topics = set(repo["topics"])
    name = repo["name"].lower()
    sc = repo.get("_skills_count", 0)
    ac = repo.get("_agents_count", 0)

    # 精选列表：任何 scope 都排除
    if topics & {"awesome-list", "awesome", "curated-list"}:
        return False, "精选列表"
    if entries & {"awesome", "awesome-list"} or name.startswith("awesome-"):
        return False, "精选列表"

    if scope == "library":
        # 语言库榜单：主体语言必须是指定语言系
        allowed = set(langs) if langs else PY_LIKE_LANGS
        if repo.get("language") not in allowed:
            return False, f"主体语言是 {repo.get('language') or '未知'}"
        # 教程 / 清单 / 课程 —— 只看仓库名与描述，不看 topics
        ident = (name + " " + (repo.get("description") or "")).lower()
        if any(p in ident for p in NON_LIBRARY_PATTERNS):
            return False, "教程/清单类"
        # 应用 / 服务（自托管、Web UI 等）—— 是产品不是库
        if any(m in ident for m in APP_MARKERS):
            return False, "应用/服务型"
        blob = ident + " " + " ".join(repo["topics"]).lower()
        # 主判据：有打包文件（pyproject.toml / setup.py）=> 是可安装的库
        if repo.get("_has_pkg"):
            return True, "含打包文件"
        # 兜底：描述或 topics 里有 library/framework/package 特征
        if any(m in blob for m in LIBRARY_MARKERS):
            return True, "库/框架"
        # 最后一档：有 python topic 且名字不像应用
        if "python" in topics and not any(
            w in name for w in ("-ui", "-web", "-app", "-server", "-bot")
        ):
            return True, "Python 生态项目"
        return False, "无库特征"

    if scope == "repo":
        # 通用仓库榜：要的就是热门项目，合集也保留
        return True, ""

    # skill 严格口径
    # 顺序很重要：先看实际目录结构，仓库名只是辅助信号
    # （andrej-karpathy-skills 名字带 -skills，但 skills/ 只有 1 个 => 单一技能）
    if sc >= 4 or ac >= 4:
        return False, f"技能合集（{sc or ac} 个子技能）"
    if repo["_has_skill_md"]:
        return True, "含 SKILL.md"
    if sc >= 1:
        return True, f"单一技能包（{sc} 个）"
    # skills/ 为空时，用插件目录作为补充信号（archify：无 skills/ 但有 .claude-plugin）
    plugin_dirs = {e for e in entries if e.startswith(".") and "plugin" in e}
    plugin_dirs |= {e for e in entries if e.endswith("-plugin")}
    if plugin_dirs:
        return True, "含插件目录"
    # 名称规则放最后兜底
    if name.endswith("-skills") or name.endswith("-collection") or name.endswith("-pack"):
        return False, "技能合集（仓库名）"
    markers = {"plugin.json", "agents", "agent", "skill.md", "skills"}
    if entries & markers:
        return True, "含技能配置"
    return False, "无技能特征"



# ---------------- 打标匹配引擎 ----------------
# 历史实现直接用 `key in blob` 做子串匹配，会把无关仓库误分类：
#   "cve"   命中 archive      -> PPT 技能被标成「安全」
#   "paper" 命中 paperX       -> PPT 技能被标成「研究」
#   "doc"   命中 docker       -> 被标成「写作」
#   "ui"    命中 build/guide  -> 被标成「设计」
#   "api"   命中 rapid        -> 被标成「工具」
#   "bot"   命中 robot        -> 被标成「工具」
#   "cli"   命中 client       -> 被标成「工具」
#   "book"  命中 notebook     -> 被标成「写作」
# 现在改为「分词 + 词边界」匹配：短词只认整词，长词才允许前缀/包含。
import re as _re

_TOKEN_RE = _re.compile(r"[a-z0-9]+")
# 这些短词只能整词匹配，否则会误伤相邻词
_EXACT_ONLY = {"cve", "ui", "ux", "rag", "api", "doc", "book", "news", "bot", "cli"}


def _tokens(text):
    """把文本切成单词序列（英文/数字），中文关键词另行处理。"""
    return _TOKEN_RE.findall((text or "").lower())


def _key_score(key, tokens):
    """关键词在词序列中的匹配强度：0=不匹配, 2=包含, 3=前缀, 4=整词。"""
    if not key:
        return 0
    k = key.lower()
    if _re.search(r"[\u4e00-\u9fff]", k):
        return 0                      # 中文关键词走 _cn_match
    best = 0
    for t in tokens:
        if t == k:
            best = max(best, 4)
        elif k in _EXACT_ONLY:
            continue
        elif len(k) >= 4 and t.startswith(k):
            best = max(best, 3)
        elif len(k) >= 5 and k in t:
            best = max(best, 2)
    return best


def _match_key(key, tokens, blob):
    """单个关键词是否命中。多词关键词（web framework / design-doc）要求各部分都命中。"""
    if not key:
        return False
    k = key.lower()
    if _re.search(r"[\u4e00-\u9fff]", k):
        return k in blob
    parts = [p for p in _re.split(r"[\s\-_]+", k) if p]
    if len(parts) > 1:
        return all(_match_key(p, tokens, blob) for p in parts)
    return _key_score(k, tokens) > 0


def _first_tag(repo, rules):
    """按规则顺序返回第一个命中的分类（顺序即优先级）。"""
    blob = " ".join([
        repo.get("name", ""),
        repo.get("description") or "",
        " ".join(repo.get("topics") or []),
    ]).lower()
    tokens = _tokens(blob)
    for tag, keys in rules:
        for k in keys:
            if _match_key(k, tokens, blob):
                return tag
    return "其他"

# ---------------- 自动分类标签 ----------------
TAG_RULES = [
    # —— 顺序即优先级：具体领域在前，泛化词（工具/写作/设计）在后 ——
    ("安全", ["security", "audit", "pentest", "vulnerab", "cve", "threat",
              "redteam", "soc2", "osv", "encryption", "cryptograph"]),
    ("架构", ["architect", "archify", "schema", "infra", "topolog",
              "design-doc", "orchestrat", "middleware"]),
    ("聊天界面", ["webui", "chat ui", "chatbot", "chat assistant",
                  "conversation ui", "chat interface"]),
    ("推理部署", ["vllm", "sglang", "gguf", "ggml", "ollama", "onnx", "triton",
                  "tensorrt", "quantiz", "inference", "serving", "llamacpp"]),
    ("模型训练", ["finetun", "finetuning", "fine-tune", "fine-tuning", "lora",
                  "peft", "rlhf", "pretrain", "distill", "trainer", "training",
                  "sft", "accelerate", "deepspeed", "megatron", "unsloth"]),
    ("深度学习", ["pytorch", "tensorflow", "keras", "jax", "deep-learning",
                  "deep learning", "neural", "diffusers", "cnn", "transformer",
                  "gradient", "backprop"]),
    ("爬虫 / 抓取", ["crawl", "scrap", "spider", "crawler", "harvest"]),
    ("幻灯片", ["ppt", "pptx", "powerpoint", "slides", "slide", "deck",
                "presentation", "slideshow"]),
    ("知识图谱", ["knowledge", "knowledge-graph", "rag", "wiki", "graphify",
                  "graph", "vector", "embedding", "retrieval", "memory", "context"]),
    ("研究", ["research", "search", "survey", "paper", "academic",
              "arxiv", "news", "dataset", "benchmark"]),
    ("写作", ["writ", "copy", "blog", "humaniz", "ghostwrit", "seo", "markdown",
              "book", "document", "translat", "proofread"]),
    ("数据与文档", ["dataframe", "pandas", "numpy", "polars",
                    "ocr", "docling", "mineru", "pdf", "parser", "layout",
                    "data-analysis", "data processing", "etl"]),
    ("设计", ["design", "ui", "ux", "frontend", "css", "taste", "impeccable",
              "style", "pixel", "svg", "figma", "theme", "template"]),
    ("工程规范", ["guideline", "karpathy", "ponytail", "review", "refactor",
                  "lint", "test", "perf", "commit", "best-practice"]),
    ("工具", ["tool", "cli", "api", "mcp", "plugin", "extension", "bridge",
              "bot", "agent", "automation", "workflow"]),
]


# Claude / Agent 生态专用分类
# 顺序即优先级：越具体的规则越靠前，避免被泛化关键词抢走
AGENT_TAG_RULES = [
    ("提示词 / 逆向", ["system prompt", "system_prompts", "prompt leak",
                        "reverse engineer", "jailbreak", "prompt injection"]),
    # 「上下文 / 记忆」要早于「Agent 框架」：claude-mem 的 topics 带 multi-agent，
    # 但它本体是记忆层。
    ("上下文 / 记忆", ["claude-mem", "persistent context", "cross-session",
                       "across sessions", "context memory", "memory layer",
                       "session memory", "context engineering", "knowledge graph",
                       "recall system"]),
    # 强框架信号早于「模型网关」：deer-flow 的 topics 带 ai-gateway，
    # 但它本体是 SuperAgent harness。
    ("Agent 框架", ["agent harness", "agent framework", "superagent",
                    "agent orchestration", "agent platform", "agent runtime",
                    "agent swarm", "agent team"]),
    ("聊天客户端", ["chat assistant", "zero-config", "webui", "nextchat",
                    "chatbot", "chat ui"]),
    ("编码 Agent", ["claude code", "claude-code", "codex", "coding agent",
                    "vibe coding", "code agent", "tmux", "ide"]),
    ("技能包", ["agent skills", "marketingskills", "slash command", "skills",
                "skill", "plugin"]),
    ("模型网关 / 代理", ["gateway", "router", "proxy", "multi-provider",
                         "llm router", "api proxy", "free tier", "free access",
                         "providers", "omniroute", "omniroute"]),
    ("多 Agent 协作", ["multi-agent", "multi agent", "autonomous agent",
                       "agent memory", "harness"]),
    ("开发实践", ["best practice", "best practices", "guide", "tutorial",
                  "learning", "learn", "from scratch", "playbook", "cheatsheet"]),
]


# 编程语言 / 生态主题专用分类（主题榜用）
TECH_TAG_RULES = [
    ("编辑器 / IDE", ["ide", "editor", "vscode", "neovim", "vim", "emacs",
                      "jetbrains", "intellij", "cursor", "zed editor"]),
    ("前端框架", ["react", "vue", "angular", "svelte", "solid", "preact",
                  "next.js", "nuxt", "remix", "astro", "tailwind", "component library"]),
    ("后端 / 服务端", ["api", "server", "backend", "microservice", "rest",
                       "graphql", "grpc", "fastapi", "flask", "django", "express",
                       "spring", "rails", "framework for building"]),
    ("数据库", ["database", "postgres", "mysql", "sqlite", "mongodb", "redis",
                "clickhouse", "duckdb", "orm", "sql", "vector database"]),
    ("容器 / 云原生", ["docker", "kubernetes", "k8s", "container", "helm",
                       "serverless", "cloud native", "terraform", "ansible"]),
    ("桌面应用", ["desktop", "electron", "tauri", "gui", "cross-platform desktop"]),
    ("AI / LLM", ["llm", "gpt", "claude", "gemini", "agent", "model",
                  "inference", "prompt", "rag", "fine-tune", "embedding"]),
    ("终端 / CLI", ["cli", "command line", "terminal", "shell", "tui", "prompt tool"]),
    ("编程语言", ["rust", "golang", "go programming", "typescript", "python",
                  "compiler", "language server", "wasm", "zig"]),
    ("安全", ["security", "encryption", "vault", "secret", "auth", "authentication",
              "firewall", "penetration", "2fa"]),
    ("学习资源", ["tutorial", "guide", "learn", "course", "book", "roadmap",
                  "cheatsheet", "best practice", "playbook"]),
    ("开发工具", ["tool", "devtool", "scaffold", "generator", "template",
                  "lint", "formatter", "bundler", "build tool"]),
]


# 「XX 制作类 Skill」主题：既要沾 XX，又要是 Skill 形态
# 形如「PPT 制作 Skill」「海报 Skill」这类需求。
#
# 每个领域分两级关键词：
#   strong —— 出现即说明「就是做这个的」（ppt / pptx / slide deck / 演示文稿）
#   weak   —— 只是泛泛提到（如 "slides"、"文档"），需要配合生成语义才收
# 分级的意义：genoffice 描述里列举了 "Slides" 但它是 Office 套件不是 PPT Skill；
# drawio-skill 描述里提了 slides 但它是画架构图的。
DOMAIN_SKILL_MARKERS = {
    "ppt": {
        # strong 必须是 PPT 专属词。slides / presentation / slides 是泛用词，
        # genoffice（Office 套件里列举 Slides）、drawio-skill（画架构图）都会命中，
        # 所以放 weak。
        "strong": ("ppt", "pptx", "slide deck", "slide-deck", "slides skill",
                   "ppt skill", "ppt-skill", "pptx skill", "powerpoint",
                   "keynote", "幻灯片", "演示文稿", "演示稿"),
        "weak": ("slide", "slides", "presentation", "presentations", "deck"),
    },
    "poster": {
        "strong": ("poster", "flyer", "banner", "海报"),
        "weak": ("image", "picture"),
    },
    "video": {
        "strong": ("video", "clip", "短视频", "视频"),
        "weak": ("motion", "animation"),
    },
    "image": {
        "strong": ("image", "picture", "photo", "图像", "图片"),
        "weak": ("visual", "art"),
    },
    "website": {
        "strong": ("website", "webpage", "landing page", "网页", "网站"),
        "weak": ("frontend", "web"),
    },
    "document": {
        "strong": ("docx", "document", "文档"),
        "weak": ("pdf", "report"),
    },
    "chart": {
        "strong": ("dataviz", "chart", "图表", "可视化"),
        "weak": ("graph", "plot"),
    },
    "audio": {
        # 音频制作：TTS / 语音克隆 / 声音设计 / 音乐生成 / 音频处理
        "strong": ("tts", "text to speech", "text-to-speech", "speech synthesis",
                   "voice cloning", "voice clone", "speech-to-text",
                   "audio generation", "audiobook", "podcast", "sound effect",
                   "speech to text", "语音合成", "音频", "声音", "配音",
                   "语音克隆", "有声", "音频编辑", "音乐生成"),
        "weak": ("audio", "voice", "speech", "music", "sound", "voiceover",
                 "narration", "asr", "talking", "singing", "vocoder"),
    },
}

# 描述里表示「从零生成/制作」的动词。
# 注意不含 export / convert / render —— 「支持导出 PPTX」「可转换成 PPT」
# 只说明它支持这个格式，不代表它专门做 PPT。
# genoffice（create ... PPT）与 drawio-skill（export ... PPTX）就栽在这里。
MAKE_VERBS = ("generate", "create", "build", "make", "produces",
              "生成", "制作", "创建", "一键", "做")


def _domain_hits(repo, domain):
    """返回 (strong_hit, weak_hit)。

    strong 只认**名称**里的领域词，或描述里「生成 + 领域词」的组合；
    描述里单纯提到 pptx/slides（如 genoffice 把 PPTX 列为支持的导出格式）
    不算 strong —— 那说明它「支持这个格式」，不是「专门做这个」。
    """
    spec = DOMAIN_SKILL_MARKERS.get(domain)
    if not spec:
        return False, False
    nm = (repo.get("name") or "").lower()
    ds = (repo.get("description") or "").lower()
    blob = nm + " " + ds
    make_word = any(v in blob for v in MAKE_VERBS)

    # 名称命中 = 强信号
    name_strong = any(k in nm for k in spec["strong"])
    # 描述里「生成 + 领域词」= 强信号，但要求领域词紧跟生成动词
    # （"create ... PPT" 中间隔太远就说明 PPT 只是它支持的一种输出）
    desc_strong = False
    for v in MAKE_VERBS:
        for m in re.finditer(re.escape(v), ds):
            window = ds[m.end():m.end() + 40]
            if any(k in window for k in spec["strong"]):
                desc_strong = True
                break
        if desc_strong:
            break
    strong = name_strong or desc_strong

    weak = any(k in blob for k in spec["weak"]) or \
        (any(k in ds for k in spec["strong"]) and not desc_strong)
    return strong, weak


def domain_skill_prefilter(repo, domain):
    """轻量预筛：只看名称与描述，不查目录。

    目的：把明显不相关的仓库在零 API 成本内排除掉，
    剩下少量候选才去查目录结构确认 Skill 形态。

    规则：
      - 强领域词命中 => 直接保留
      - 弱领域词命中 => 还要带 skill 语义或生成语义才保留
    """
    spec = DOMAIN_SKILL_MARKERS.get(domain)
    if not spec:
        return False
    nm = (repo.get("name") or "").lower()
    ds = (repo.get("description") or "").lower()
    blob = nm + " " + ds
    strong, weak = _domain_hits(repo, domain)
    if strong:
        return True
    if not weak:
        return False
    skill_word = any(k in blob for k in ("skill", "agentskill", "agent skill",
                                        "claude skill", "codex skill"))
    make_word = any(v in blob for v in MAKE_VERBS)
    return skill_word or make_word


def is_domain_skill(repo, domain):
    """判定「是否是做 <domain> 的 Skill」（需要目录信息）。

    两个条件都要满足：
      1. 确实是做这个领域的 —— 强领域词命中，或弱领域词 + 生成语义
      2. 是 Skill 形态 —— 有 SKILL.md / skills 目录 / 插件目录，或名称/描述带 skill 语义
    """
    spec = DOMAIN_SKILL_MARKERS.get(domain)
    if not spec:
        return False, ""
    nm = (repo.get("name") or "").lower()
    ds = (repo.get("description") or "").lower()
    blob = nm + " " + ds
    strong, weak = _domain_hits(repo, domain)

    # —— 1. 领域判定 ——
    make_word = any(v in blob for v in MAKE_VERBS)
    skill_word = any(k in blob for k in ("skill", "agent skill", "claude skill",
                                        "codex skill", "agentskill"))
    if not strong and not (weak and make_word):
        return False, "与该领域无关"

    # —— 2. Skill 形态判定 ——
    entries = set(e.lower() for e in repo.get("_root_entries") or [])
    has_skill_md = repo.get("_has_skill_md")
    plugin_dirs = {e for e in entries if e.startswith(".") and "plugin" in e}
    has_skills_dir = "skills" in entries

    # 有 SKILL.md 的仓库，且强领域词命中 => 收。
    # 弱领域词 + SKILL.md 不够：genoffice（有 SKILL.md，但只是 Office 套件里
    # 列举了 Slides）、drawio-skill（画架构图，描述里提了 slides）都会误入。
    # 名称不含领域词时，描述里的领域词若处于「格式列举」语境（前后有其他格式），
    # 说明它只是支持该格式，不是专门做这个 —— 如 genoffice 的
    # "Docs, Sheets, Slides, PDF, Markdown and HTML editors"。
    name_has_domain = any(k in nm for k in spec["strong"]) or \
                      any(k in nm for k in spec["weak"])
    if strong and not name_has_domain:
        for k in spec["strong"] + spec["weak"]:
            for m in re.finditer(re.escape(k), ds):
                left = ds[max(0, m.start() - 30):m.start()]
                right = ds[m.end():m.end() + 30]
                # 列举语境：附近还有别的格式/类型词
                # 只认真正的「文档格式」兄弟词。html/pages 这类不能算 ——
                # visual-explainer 的 "HTML pages or slide decks" 也会命中。
                siblings = ("pdf", "markdown", "docx", "excel", "word",
                            "csv", "spreadsheet", "epub", "mobi", "rtf",
                            "文档", "表格", "电子书")
                if any(s in left or s in right for s in siblings):
                    return False, "仅支持该格式，非专门制作"
    if strong and (has_skill_md or plugin_dirs):
        return True, "含 SKILL.md 且命中强领域词"
    if strong and skill_word:
        return True, "强领域词 + skill 语义"
    if weak and make_word and skill_word:
        return True, "弱领域词 + 生成语义 + skill 语义"
    if has_skills_dir and skill_word and strong:
        return True, "skills 目录 + skill 语义"
    return False, "非该领域的 Skill"


# 「大模型工具」严格判定：既要沾大模型，又不能是邻域项目
# 邻域排除（图像/视频/音频/3D/游戏/笔记/工作流自动化…）是重点 ——
# ComfyUI、MoneyPrinterTurbo、JavaGuide 都会命中「ai」但不是大模型工具。
LLM_CORE_MARKERS = (
    "llm", "large language model", "agent", "agentic", "mcp", "model context protocol",
    "inference", "openai", "anthropic", "claude", "gpt", "llama", "qwen", "deepseek",
    "transformers", "vllm", "ollama", "rag", "prompt", "token", "embedding",
    "copilot", "chatbot", "function calling", "tool use", "context window",
    "reasoning model", "fine-tun", "distill", "quantiz", "langchain", "llamaindex",
    "大模型", "智能体", "推理", "微调", "提示词", "模型服务", "工具调用",
    "agent skills", "agent-skills", "skills for real engineers", "claude code", "skills for",
    "codex", "copilot", "computer use", "computer-use", "vibe coding",
)
# 明确的邻域：这些即使含 ai/agent 也不算「大模型工具」
LLM_ADJACENT_MARKERS = (
    "image generation", "diffusion model", "comfyui", "stable diffusion", "midjourney",
    "video generation", "text-to-video", "image-to-video", "sora", "runway",
    "video editing", "short video", "短视频", "tiktok video", "auto video",
    "audio generation", "text-to-speech", "voice clon", "music generation",
    "image editing", "photo", "anime", "manga", "comic",
    "text to whole songs", "whole songs", "viral youtube", "youtube video",
    "notion alternative", "miro alternative", "knowledge base tool",
    "eleven labs alternative", "excel formula", "spreadsheet",
    "3d model", "3d engine", "blender", "modeling engine", "rendering engine",
    "game", "gaming", "minecraft", "unreal", "unity",
    "notion alternative", "miro alternative", "note-taking", "wiki",
    "workflow automation", "zapier alternative", "spreadsheet",
    "java interview", "interview questions", "cheatsheet", "roadmap",
    "awesome list", "curated list", "resources list",
    "game studio", "pixel art", "minecraft clone",
)
# 工具形态判定：必须真的能「用」，而不是资料集合
LLM_TOOL_MARKERS = (
    "framework", "sdk", "api", "library", "toolkit", "runtime", "server",
    "client", "engine", "platform", "harness", "gateway", "proxy", "cli",
    "orchestration", "workflow", "editor", "playground", "sandbox",
)


def is_llm_tool(repo):
    """判定「是否是大模型工具」。

    三层过滤：
      1. 必须沾大模型核心（llm / agent / mcp / 推理 / prompt…）
      2. 必须排除邻域（图像、视频、音频、3D、游戏、笔记、自动化…）
      3. 明确是「资料集合 / 教程 / 清单」的排除 ——
         但不强制要求出现 framework/sdk 等工具词，
         否则 opencode、ollama 这类描述极简的正经工具会被误杀。
    """
    nm = (repo.get("name") or "").lower()
    ds = (repo.get("description") or "").lower()
    topics = [t.lower() for t in (repo.get("topics") or [])]
    blob = nm + " " + ds + " " + " ".join(topics)

    if not any(k in blob for k in LLM_CORE_MARKERS):
        return False, "不沾大模型核心"
    if any(k in blob for k in LLM_ADJACENT_MARKERS):
        return False, "邻域项目（图像/视频/音频/3D/游戏/清单等）"
    # 只靠协议词（mcp / tool use）命中的不算大模型工具 ——
    # MRNote 这类 AI 办公套件也支持 MCP，但它不是大模型工具。
    # 要求名称或描述里有实质的大模型信号。
    strong_core = ("llm", "large language model", "agent", "agentic", "inference",
                   "openai", "anthropic", "claude", "gpt", "transformers",
                   "vllm", "ollama", "rag", "prompt", "token", "embedding",
                   "大模型", "智能体", "推理", "微调", "提示词", "模型")
    if not any(k in nm + " " + ds for k in strong_core):
        return False, "仅协议词命中，非大模型工具"
    # 明确是清单/教程/资料集合的排除
    list_markers = ("awesome list", "curated list", "resources list",
                    "a list of", "collection of tools", "cheatsheet",
                    "interview questions", "roadmap", "resources for",
                    "学习笔记", "教程", "面试题", "学习路线", "资源汇总")
    if any(k in blob for k in list_markers):
        return False, "资料集合/教程，非工具"
    return True, "大模型工具"


def is_domain_only(repo, domain):
    """判定「是否沾 <domain> 这个领域」（不要求 Skill 形态）。

    用于「最火的音频制作项目」这类需求 —— 只要是这个领域的开源项目即可。

    排除「顺带提到」的情况：diffusers 的描述里写了 audio generation，
    但它的 topics 全是图像相关（image-generation / text2image），
    它是通用扩散模型库而不是音频项目。
    """
    spec = DOMAIN_SKILL_MARKERS.get(domain)
    if not spec:
        return False, ""
    nm = (repo.get("name") or "").lower()
    topics = [t.lower() for t in (repo.get("topics") or [])]
    strong, weak = _domain_hits(repo, domain)

    # 名称不含领域词、且 topics 明确属于其它领域 => 只是顺带提到
    name_has_domain = any(k in nm for k in spec["strong"]) or \
                      any(k in nm for k in spec["weak"])
    if not name_has_domain and topics:
        other_domain_topics = {
            "audio": {"image-generation", "text2image", "image2image",
                      "stable-diffusion", "inpainting", "depth-estimation",
                      "ai-video", "motion-design", "text2video"},
            "image": {"text2speech", "tts", "voice-cloning"},
            "video": {"text2speech", "tts"},
        }.get(domain, set())
        if other_domain_topics & set(topics):
            return False, "topics 属于其它领域，只是顺带提到"

    if strong:
        return True, "强领域词命中"
    # 仅 weak 命中时，要求名称或 topics 也带该领域信号 ——
    # 否则描述里偶然出现 "sound"/"music" 就会误收
    # （video-shotcraft 是 AI 视频 skill，描述里提了 "sound design"）
    if weak:
        topics_blob = " ".join(topics)
        topic_hit = any(k in topics_blob for k in spec["strong"] + spec["weak"])
        if name_has_domain or topic_hit:
            return True, "弱领域词命中且名称/topics 同向"
        return False, "仅描述顺带提到"
    return False, "与该领域无关"


# 大模型工具专用分类
# 顺序即优先级：越具体的分类越靠前，避免被泛化关键词抢走
LLM_TAG_RULES = [
    ("桌面 / 电脑操作 Agent", ["computer-use agent", "computer use agent",
                              "desktop agent", "control your desktop",
                              "voice + screen agent", "screen agent",
                              "桌面", "电脑操作", "控制你的电脑",
                              "openai alternative", "open-source alternative to openai",
                              "native rust alternative", "alternative to openai"]),
    ("Agent 框架", ["autonomous ai agents", "agent teams", "self-improving agent",
                    "agent runtime", "agent framework", "agent harness"]),
    ("MCP / 工具协议", ["model context protocol", "mcp server", "mcp client",
                        "mcp toolkit", "mcp client", "mcp registry",
                        "tool protocol", "tool server", "function calling",
                        "tool use", "tool integration"]),
    ("Skills / 技能包", ["agent skills", "agent-skills", "skill pack",
                         "skills for", "slash command", "skills marketplace",
                         "skill library", "claude skills", "plugin"]),
    ("Agent 框架", ["agent framework", "agent harness", "agent orchestration",
                    "multi-agent", "multi agent", "agent runtime", "agent platform",
                    "coding agent", "coding-agent", "autonomous agent",
                    "agent engineering", "agent-managed", "agentic skills",
                    "agent memory", "agent infrastructure", "agent"]),
    ("模型服务 / 运行时", ["inference engine", "inference server", "inference",
                           "model serving", "llm server", "local llm",
                           "runtime", "serving", "ollama", "vllm", "llama.cpp",
                           "llama-cpp", "quantization", "model gateway",
                           "api gateway", "model router", "provider agnostic",
                           "deployment", "text generation", "diffusion library",
                           "transformers", "model definition framework"]),
    ("Prompt / 上下文工程", ["prompt engineering", "prompt management",
                             "prompt library", "prompt store", "system prompt",
                             "context engineering", "context management",
                             "instructions", "prompt"]),
    ("RAG / 知识", ["rag pipeline", "rag", "retrieval", "knowledge base",
                    "vector database", "embedding", "document ai",
                    "knowledge graph", "codebase graph", "knowledge infrastructure"]),
    ("评测 / 可观测", ["evaluation", "benchmark", "observability", "tracing",
                       "llm monitoring", "eval", "guardrail", "safety",
                       "performance optimization"]),
    ("多模型编排", ["multi-model", "multi model", "model-agnostic",
                    "llm orchestration", "model orchestration", "orchestration",
                    "agent orchestration"]),
    ("开发工具 / SDK", ["sdk", "client library", "developer tool", "toolkit",
                        "library for", "python package", "typescript sdk",
                        "framework for building", "chat ui", "chat interface"]),
    ("工作流 / 低代码", ["workflow", "low-code", "no-code", "drag and drop",
                         "visual builder", "canvas", "automation platform",
                         "workflow automation"]),
]


def guess_llm_tag(repo):
    """大模型工具专用分类。"""
    blob = " ".join([
        repo.get("name", ""),
        repo.get("description") or "",
        " ".join(repo.get("topics") or []),
    ]).lower()
    for tag, keys in LLM_TAG_RULES:
        for k in keys:
            if k in blob:
                return tag
    return "大模型工具"


def guess_domain_tag(repo):
    """制作类主题的分类。"""
    blob = " ".join([
        repo.get("name", ""),
        repo.get("description") or "",
        " ".join(repo.get("topics") or []),
    ]).lower()
    if any(k in blob for k in ("voice clone", "voice cloning", "语音克隆",
                               "speaker", "talking face", "lip sync")):
        return "语音克隆"
    if any(k in blob for k in ("tts", "text to speech", "text-to-speech",
                               "speech synthesis", "语音合成", "配音")):
        return "TTS 语音合成"
    if any(k in blob for k in ("transcri", "speech to text", "asr", "whisper",
                               "转录", "字幕")):
        return "语音识别"
    if any(k in blob for k in ("music generation", "musicgen", "ace-step",
                               "音乐生成", "作曲")):
        return "音乐生成"
    if any(k in blob for k in ("audiobook", "有声书", "podcast", "播客")):
        return "有声内容"
    if any(k in blob for k in ("audio edit", "audio process", "lossless",
                               "音频编辑", "音频处理", "ffmpeg")):
        return "音频处理"
    if any(k in blob for k in ("voice agent", "voice chat", "语音对话",
                               "voice assistant", "voicebot")):
        return "语音 Agent"
    if any(k in blob for k in ("audio", "voice", "speech", "sound", "音乐",
                               "音频", "语音")):
        return "音频工具"
    if any(k in blob for k in ("pptx", "powerpoint", "ppt")):
        return "PPTX 生成"
    if any(k in blob for k in ("html slide", "web slide", "reveal", "slidev", "marp")):
        return "HTML 幻灯片"
    if any(k in blob for k in ("image", "picture", "gpt-image", "nano banana", "midjourney")):
        return "图片式 PPT"
    if any(k in blob for k in ("editable", "convert", "pdf to", "ppt to")):
        return "格式转换"
    if any(k in blob for k in ("academic", "paper", "thesis", "论文", "学术")):
        return "学术演示"
    if any(k in blob for k in ("template", "theme", "模板", "主题")):
        return "模板 / 主题"
    return "幻灯片工具"


def guess_tech_tag(repo):
    """编程语言 / 生态主题专用分类。"""
    return _first_tag(repo, TECH_TAG_RULES)


def guess_agent_tag(repo):
    """Claude / Agent 生态专用分类。"""
    return _first_tag(repo, AGENT_TAG_RULES)


def guess_lib_tag(repo):
    """库榜单专用分类：按功能领域划分。"""
    return _first_tag(repo, LIB_TAG_RULES)


def guess_tag(repo):
    """按名称 + 描述 + topics 推断分类标签。"""
    return _first_tag(repo, TAG_RULES)


# 库榜单专用分类：按功能领域划分，比通用规则更贴合
LIB_TAG_RULES = [
    ("Web 框架", ["django", "flask", "fastapi", "tornado", "pyramid", "bottle",
                  "sanic", "starlette", "aiohttp", "quart", "web framework",
                  "asgi", "wsgi", "rest api", "api framework"]),
    ("AI / LLM", ["transformers", "langchain", "llama_index", "llama-index",
                  "diffusers", "sentence-transformers", "openai", "anthropic",
                  "agent", "crewai", "autogen", "metagpt", "rag", "llm",
                  "machine learning", "deep learning", "pytorch", "tensorflow",
                  "keras", "langchain", "mlflow", "vllm", "spacy", "nltk"]),
    ("数据处理", ["pandas", "numpy", "polars", "dask", "scipy", "matplotlib",
                  "seaborn", "plotly", "dataframe", "data analysis",
                  "dataframe", "data processing", "etl", "airflow", "prefect",
                  "dagster", "duckdb", "statsmodels"]),
    ("爬虫 / 抓取", ["scrapy", "scrapling", "crawler", "crawling", "scraping",
                     "spider", "beautifulsoup", "selenium", "playwright",
                     "headless", "puppeteer"]),
    ("网络 / API", ["requests", "httpx", "aiohttp", "urllib3", "websocket",
                    "grpc", "rest", "http client", "api client", "sdk client"]),
    ("CLI / 工具", ["click", "typer", "rich", "argparse", "tqdm", "loguru",
                    "pydantic", "attrs", "httptools", "sh", "fire"]),
    ("测试 / 质量", ["pytest", "unittest", "nose", "tox", "coverage", "mock",
                    "fuzzing", "hypothesis", "lint", "mypy", "ruff", "black",
                    "flake8"]),
    ("安全 / 加密", ["cryptography", "jwt", "oauth", "passlib", "bcrypt",
                     "argon2", "bleach", "sanitizer", "vulnerability",
                     "security tool", "pentest"]),
    ("文档 / 写作", ["mkdocs", "sphinx", "docutils", "markdown", "rst",
                     "pdfkit", "weasyprint", "jinja"]),
    ("并发 / 性能", ["asyncio", "trio", "anyio", "uvloop", "cython", "numba",
                     "pyperf", "benchmark", "profil"]),
    ("开发工具", ["spec-kit", "sdd", "spec-driven", "scaffolding", "template",
                  "dev tool", "developer tool", "code generator", "codegen",
                  "static analysis", "type checker", "formatter", "linter"]),
]


# ---------------- 主流程 ----------------
def main():
    ap = argparse.ArgumentParser(description="抓取 GitHub 榜单数据（GraphQL）")
    ap.add_argument("--query", help="搜索关键词")
    ap.add_argument("--repos", help="逗号分隔的仓库名 owner/name")
    ap.add_argument("--topic", help="按 topic 扫描")
    ap.add_argument("--limit", type=int, default=10)
    ap.add_argument("--out", default="data.json")
    ap.add_argument("--scope", choices=["skill", "repo", "library"], default="skill",
                    help="skill=严格排除合集/教程/非技能；repo=通用仓库榜，只排除精选列表；"
                         "library=语言库榜单，额外要求主体语言匹配（Python 生态）")
    ap.add_argument("--keep-all", action="store_true", help="完全不过滤")
    ap.add_argument("--extra-queries", default="",
                    help="额外的搜索查询，用 | 分隔（不能用逗号：GitHub 搜索语法里的 "
                         "in:name,description 本身含逗号，会把查询切碎）。"
                         "多个查询的结果会合并去重 —— 单条查询表达式常常带偏，"
                         "合并多个角度更准")
    ap.add_argument("--domain-skill", default="",
                    help="制作类主题筛选，如 ppt/poster/video/image/website/document/chart."
                         "要求仓库既沾这个领域，又是 Skill 形态")
    ap.add_argument("--llm-tools", action="store_true",
                    help="严格的大模型工具口径：必须沾大模型核心、排除邻域、"
                         "且是可用的工具形态")
    ap.add_argument("--domain-only", default="",
                    help="只要求沾这个领域，不要求 Skill 形态。"
                         "用于「最火的音频制作项目」这类需求")
    ap.add_argument("--theme-mode", choices=["tech", "agent"], default="tech",
                    help="主题榜的分类规则：tech=编程语言/生态类；agent=AI Agent 生态类")
    ap.add_argument("--must-mention", default="",
                    help="仓库名或描述必须包含的关键词（逗号分隔，忽略大小写）。"
                         "用于「claude 相关的仓库」这类主题筛选。"
                         "只看名称与描述，不看 topics —— 否则 AutoGPT/dify 这类"
                         "仅因打了 claude topic 的项目会被误收进来")
    ap.add_argument("--workers", type=int, default=8,
                    help="目录信息补齐的并发数，默认 8（实测 1->90s, 8->20s；"
                         "上限 16，避免触发 secondary rate limit）")
    ap.add_argument("--lang", default="Python",
                    help="library 口径的主体语言，逗号分隔可多个。"
                         "默认 Python（含 Jupyter Notebook/IPython）")
    ap.add_argument("--desc-file", help="每行一条中文说明，与仓库顺序对应")
    args = ap.parse_args()

    if not (args.query or args.repos or args.topic):
        ap.error("必须提供 --query / --repos / --topic 之一")

    token = get_token()
    anon = not token
    if anon:
        # 匿名模式：GraphQL 必须认证，但 REST 搜索可以匿名调用。
        # 代价是限流更严（search 10 次/分钟、core 60 次/小时），字段也更少。
        print("! 未找到 GitHub 凭据，改用匿名 REST 抓取"
              "（限流较低，建议设置 GITHUB_TOKEN 或执行 gh auth login）。",
              file=sys.stderr)

    mode = "gh CLI" if _gh_ok() else ("匿名 REST" if anon else "REST")
    print(f"· 抓取中（{mode}，scope={args.scope}）...")

    if args.repos:
        names = [r.strip() for r in args.repos.split(",") if r.strip()]
        try:
            repos = fetch_by_names(names, token)
        except Exception as e:
            print(f"! GraphQL 取名失败，改用 REST: {e}", file=sys.stderr)
            repos = []
            for n in names:
                try:
                    d = graphql_fetch_rest(n, token)
                    if d:
                        repos.append(d)
                except Exception:
                    pass
    else:
        queries = [args.query]
        if args.extra_queries:
            queries += [q.strip() for q in args.extra_queries.split("|") if q.strip()]
        repos = []
        total = 0
        try:
            for one_q in queries:
                q = f"topic:{args.topic}" if args.topic else one_q
                if args.topic and args.query:
                    q += f" {args.query}"
                q += " sort:stars-desc"
                # 每条查询多取一些，避免高星项目被单查询的截断挤掉
                per_q = min(max(args.limit * 8, 60), 100) if len(queries) > 1 else args.limit
                if anon:
                    # 匿名模式：GraphQL 需要认证，直接走 REST 搜索
                    for r in rest_search(q.replace(" sort:stars-desc", ""), token,
                                         per_page=per_q):
                        repos.append({
                            "full_name": r["full_name"], "name": r["name"],
                            "owner": r["owner"]["login"],
                            "stargazers_count": r["stargazers_count"],
                            "forks_count": r["forks_count"],
                            "description": r.get("description") or "",
                            "created_at": r["created_at"][:10],
                            "homepage": r.get("homepage") or "",
                            "is_archived": r.get("archived", False),
                            "is_fork": r.get("fork", False),
                            "license": ((r.get("license") or {}).get("spdx_id")) or "-",
                            "language": r.get("language") or "-",
                            "topics": r.get("topics") or [],
                            "_has_skill_md": False, "_root_entries": [],
                            "_skills_count": 0, "_agents_count": 0, "_has_pkg": False,
                        })
                    total = max(total, len(repos))
                    continue
                got, cnt = search_graphql(q, per_q, token)
                total = max(total, cnt)
                repos += got
            # 合并去重
            dedup = {}
            for r in repos:
                dedup.setdefault(r["full_name"], r)
            repos = list(dedup.values())
            print(f"  {len(queries)} 条查询合并，命中 {total:,} 个仓库，去重后 {len(repos)} 个")
        except Exception as e:
            print(f"! GraphQL 失败，改用 REST 搜索: {e}", file=sys.stderr)
            repos = []
            for r in rest_search(q.replace(" sort:stars-desc", ""), token):
                repos.append({
                    "full_name": r["full_name"], "name": r["name"],
                    "owner": r["owner"]["login"], "stargazers_count": r["stargazers_count"],
                    "forks_count": r["forks_count"], "description": r.get("description") or "",
                    "created_at": r["created_at"][:10], "homepage": r.get("homepage") or "",
                    "is_archived": r.get("archived", False), "is_fork": r.get("fork", False),
                    "license": ((r.get("license") or {}).get("spdx_id")) or "-",
                    "language": r.get("language") or "-", "topics": r.get("topics") or [],
                    "_has_skill_md": False, "_root_entries": [],
                    "_skills_count": 0, "_agents_count": 0, "_has_pkg": False,
                })

    # 去重 + 排序
    seen = set()
    uniq = []
    for r in repos:
        if r["full_name"] in seen:
            continue
        seen.add(r["full_name"])
        uniq.append(r)
    uniq.sort(key=lambda x: -x["stargazers_count"])

    # 过滤
    must = [k.strip() for k in args.must_mention.split(",") if k.strip()]
    if args.keep_all:
        final = uniq[: args.limit]
    else:
        # skill 口径需要目录信息（skills/ 计数判定合集）
        # library 口径需要打包文件信息（判定是否为可安装的库）
        if args.scope in ("skill", "library") or args.domain_skill or args.domain_only:
            factor = 10 if args.domain_skill else 6
            if args.domain_skill:
                # 两级过滤：先零成本预筛（名称+描述），再对候选查目录。
                # 直接查整个池的目录太慢，预筛后通常只剩几十个。
                pre = [r for r in uniq if domain_skill_prefilter(r, args.domain_skill)]
                print(f"· 预筛出 {len(pre)} 个候选，补齐目录信息...")
                if anon:
                    enrich_dirs_rest(pre)
                else:
                    enrich_dirs(pre, token, workers=args.workers)
                uniq = pre
            elif args.domain_only:
                # domain-only 只按名称+描述判定，不需要目录信息
                pass
            else:
                need = uniq[: args.limit * factor]
                print(f"· 补齐目录信息（{len(need)} 个仓库，分批查询）...")
                if anon:
                    enrich_dirs_rest(need)
                else:
                    enrich_dirs(need, token, workers=args.workers)
                uniq = need + uniq[args.limit * factor:]
        langs = {l.strip() for l in args.lang.split(",") if l.strip()}
        domain = args.domain_skill.strip().lower()
        domain_only = args.domain_only.strip().lower()
        final = []
        for r in uniq:
            if domain:
                ok, why = is_domain_skill(r, domain)
            elif domain_only:
                ok, why = is_domain_only(r, domain_only)
            elif args.llm_tools:
                ok, why = is_llm_tool(r)
            else:
                ok, why = classify(r, args.scope, langs, must)
            if ok:
                final.append(r)
                if len(final) >= args.limit:
                    break
            else:
                print(f"  - 排除 {r['full_name']}（{why}）")

    # 说明
    descs = []
    if args.desc_file and os.path.exists(args.desc_file):
        with open(args.desc_file, encoding="utf-8") as f:
            descs = [l.strip() for l in f if l.strip()]

    theme_mode = args.theme_mode
    if must and any(k in args.must_mention.lower()
                     for k in ("claude", "anthropic", "agent", "mcp", "llm", "prompt")):
        theme_mode = "agent"

    items = []
    for i, r in enumerate(final):
        items.append({
            "rank": i + 1,
            "repo": r["full_name"],
            "name": r["name"],
            "owner": r["owner"],
            "stars": r["stargazers_count"],
            "forks": r["forks_count"],
            "license": r["license"],
            "lang": r["language"],
            "desc_en": r["description"],
            "desc": descs[i] if i < len(descs) else "",
            "tag": (guess_llm_tag(r) if args.llm_tools
                    else (guess_domain_tag(r) if (args.domain_skill or args.domain_only)
                    else (guess_lib_tag(r) if args.scope == "library"
                    else (guess_tech_tag(r) if theme_mode == "tech"
                          else (guess_agent_tag(r) if (must and theme_mode == "agent")
                                else guess_tag(r)))))),
            "home": r["homepage"],
            "created": r["created_at"],
            "topics": r["topics"],
        })

    out = {
        "snapshot_at": datetime.now().strftime("%Y-%m-%d %H:%M"),
        "query": args.query or args.topic or "manual",
        "scope": args.scope,
        "items": items,
    }
    with open(args.out, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=2)

    print(f"✓ 已写入 {args.out}（快照 {out['snapshot_at']}）")
    for it in items:
        print(f"  {it['rank']:2} {it['repo']:40} {it['stars']:>9,}  [{it['tag']}]")


def graphql_fetch_rest(full_name, token):
    """按名取单个仓库的 REST 兜底。"""
    headers = {
        "Accept": "application/vnd.github+json",
        "User-Agent": "github-ranking-poster",
        "Authorization": f"Bearer {token}",
    }
    req = urllib.request.Request(f"https://api.github.com/repos/{full_name}", headers=headers)
    with urllib.request.urlopen(req, timeout=60) as resp:
        r = json.loads(resp.read().decode())
    return {
        "full_name": r["full_name"], "name": r["name"], "owner": r["owner"]["login"],
        "stargazers_count": r["stargazers_count"], "forks_count": r["forks_count"],
        "description": r.get("description") or "", "created_at": r["created_at"][:10],
        "homepage": r.get("homepage") or "", "is_archived": r.get("archived", False),
        "is_fork": r.get("fork", False),
        "license": ((r.get("license") or {}).get("spdx_id")) or "-",
        "language": r.get("language") or "-", "topics": r.get("topics") or [],
        "_has_skill_md": False, "_root_entries": [],
        "_skills_count": 0, "_agents_count": 0,
    }


if __name__ == "__main__":
    main()

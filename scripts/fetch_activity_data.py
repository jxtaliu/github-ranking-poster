# -*- coding: utf-8 -*-
"""活跃度榜单抓取：按「本月社区贡献」排序的 GitHub 仓库榜单。

与 fetch_github_data.py 的区别：
  fetch_github_data.py  按 Star 排序（热门度）—— 谁最受欢迎
  本脚本                按本月活跃度排序 —— 谁正在被真实开发

「活跃」用三个指标刻画，窗口均为本月：
  contributors_dec  本月独立人类贡献者数（主指标）—— 抗 bot 刷量
  commits_dec       本月提交总数（辅指标）
  merged_prs        本月合并 PR 数（辅指标）

关键实现要点（都是踩过的坑，改动前务必读完）：

1. **统计提交数必须用 REST /commits?since=，不能用 REST /contributors?since=。**
   实测 GitHub 会忽略 /contributors 的 since 参数：
   microsoft/autogen 本月 0 提交，/contributors 却返回 100 位"贡献者"（全是历史数据）。
   /commits?since= 则准确（已与 GraphQL history(since:) 交叉验证：deer-flow 164 人、
   crewAI 44 人、autogen 0 人，两条链路完全吻合）。

2. **不要用 GraphQL 的 history 做全池统计。**
   GraphQL 按节点数计费，1400 个候选各翻 12 页会瞬间打爆 5000 点/小时的配额
   （实测一轮就触顶）。REST core 配额独立且便宜得多（100 次请求 = 1 点）。

3. **先用 pushedAt 零成本预筛。**
   主查询顺带取 pushedAt，先滤掉「本月没推过」的仓库，剩下的才做重量级统计。

4. **贡献者统计需要翻页，且要容错。**
   超活跃仓库本月可能有上万个提交，只扫前 600 条会严重低估独立贡献者数
   （实测 orca：扫 600 得 98 人，扫 2500 得 275 人）。
   REST 翻页时大仓库响应体可能触发 IncompleteRead，必须重试。

5. **bot 过滤靠登录名模式。**
   提交数会被自动化提交刷高（okou：4042 次提交只有 8 位真人）。

用法：
  python fetch_activity_data.py --limit 10 --out data.json
  python fetch_activity_data.py --since 2026-11-01 --metric commits
"""
import argparse
import datetime
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import fetch_github_data as F  # noqa: E402

# ---------------- 候选池：AI Agent 生态主题 ----------------
AGENT_TOPICS = [
    "ai-agents", "agentic-ai", "ai-agent", "autonomous-agents",
    "llm-agent", "agent-framework", "agent-harness", "multi-agent",
    "agent-orchestration", "agent-runtime", "agentic-workflow",
    "agent-platform", "agent-memory", "mcp", "model-context-protocol",
    "claude-code", "coding-agent", "computer-use", "agent-skills",
]

# 明确排除：教程/清单/课程/合集类，不是「工具」
EXCLUDE_NAME_PAT = [
    "awesome", "tutorial", "course", "learn", "book", "guide", "roadmap",
    "interview", "cheatsheet", "examples", "sample", "demo-", "boilerplate",
    "paper", "papers", "survey", "newsletter", "collection", "list-of",
    "curated", "resources", "handbook", "notes", "snippets",
]
# 明确排除：与 Agent 无关的领域（避免 topic 泛化带来的误收）
EXCLUDE_TOPIC_PAT = [
    "awesome", "tutorial", "course", "book", "guide", "learning",
    "interview", "roadmap", "game", "gamedev", "blockchain", "cryptocurrency",
    "nft", "web3", "design-system",
]

# 明确排除：本身不是 Agent 工具的通用软件（仅因带 agent 类 topic 被收进来）
# 实测误收案例：t8y2/dbx（数据库客户端）、n8n-io/n8n（通用工作流平台）
EXCLUDE_REPO_PAT = [
    # 数据库 / 数据客户端
    "dbx", "dbeaver", "pgadmin", "mysql", "postgres-gui", "redis-gui",
    "mongodb-gui", "sqlite-gui", "database-gui", "sql-client",
    # 通用自动化 / 编排平台（Agent 能力只是附加，非本职）
    "n8n", "node-red", "airflow", "prefect", "dagster",
    # 通用容器 / 终端 / 编辑器类
    "docker", "podman", "kitty", "alacritty", "wezterm",
]
# 这些仓库名是通用词，但确实是 Agent 工具，不能误杀
EXCLUDE_REPO_ALLOW = [
    "kestra-io/kestra", "prefecthq/fastmcp",
]

# Agent 工具的核心信号（用于「确实属于 Agent 生态」的正向判定）
AGENT_CORE_PAT = [
    "agent", "agentic", "mcp", "model context protocol", "claude code",
    "claude-code", "codex", "copilot", "cursor", "opencode", "superagent",
    "harness", "llm", "gpt", "anthropic", "openai", "gemini", "qwen",
    "autonomous", "multi-agent", "tool use", "tool-use", "assistant",
    "chatgpt", "deepseek", "langchain", "crewai", "autogen",
]
# Agent 归属的「名称+描述」判据（比 topics 判据严格）
# 只看名称与描述，不看 topics —— 否则靠打标签蹭进来的无关项目会混进来。
# 实测 cleanyourtv（Android TV 去广告工具）只因打了 claude-code topic
# 就被判成 Agent 工具，还冲到了增速榜第 9。
AGENT_NAME_DESC_PAT = [
    "agent", "agentic", "mcp", "model context protocol",
    "claude", "codex", "copilot", "cursor", "opencode",
    "llm", "gpt", "anthropic", "openai", "gemini",
    "harness", "autonomous", "multi-agent", "ai-",
    "artificial intelligence", "deepseek", "qwen", "skill",
]

# 非 Agent 信号（命中则说明主体不是 Agent 工具）
AGENT_NEGATIVE_PAT = [
    "database client", "sql client", "gui client", "database gui",
    "spreadsheet", "note-taking", "note taking", "markdown editor",
    "image editor", "video editor", "audio editor", "font", "icon set",
    "css framework", "ui library", "game engine", "blockchain",
]

# bot 账号识别：登录名含这些片段
BOT_PAT = (
    "dependabot", "github-actions", "renovate", "codecov", "snyk",
    "greenkeeper", "imgbot", "semantic-release", "release-please",
    "claude", "cursor", "copilot", "codex", "gemini", "qwen", "devin",
    "sweep", "nightly", "sonar", "allcontributors", "netlify", "vercel",
    "stale", "mergify", "auto", "bot", "ci-", "-ci",
)


def is_bot(login):
    if not login:
        return True
    low = login.lower()
    return any(p in low for p in BOT_PAT)


# 排序指标 -> 数据字段名
METRIC_KEY = {
    "contributors": "contributors_dec",
    "commits": "commits_dec",
    "merged_prs": "merged_prs",
}


def _headers(token):
    return {
        "Accept": "application/vnd.github+json",
        "Authorization": "Bearer " + token,
        "User-Agent": "github-ranking-poster",
    }


def rest_get(url, token, headers, retries=3):
    """REST GET，自动重试。"""
    last = None
    for i in range(retries):
        try:
            req = urllib.request.Request(url, headers=headers)
            with urllib.request.urlopen(req, timeout=90) as resp:
                return json.loads(resp.read().decode()), resp.headers.get("Link", "")
        except urllib.error.HTTPError as e:
            if e.code in (403, 429):
                # 速率限制：退避后重试
                last = e
                time.sleep(3 * (2 ** i))
                continue
            return None, ""
        except Exception as e:
            last = e
            time.sleep(1.5 * (2 ** i))
    raise last


def graphql(query, variables, token, retries=3):
    """GraphQL 请求（仅用于元数据，量小）。"""
    last = None
    for i in range(retries):
        try:
            req = urllib.request.Request(
                "https://api.github.com/graphql",
                data=json.dumps({"query": query, "variables": variables}).encode(),
                headers={"Authorization": "Bearer " + token,
                         "Content-Type": "application/json",
                         "User-Agent": "github-ranking-poster"})
            d = json.loads(urllib.request.urlopen(req, timeout=90).read().decode())
            if d.get("errors"):
                raise RuntimeError(d["errors"][0].get("message", "")[:150])
            return d["data"]
        except Exception as e:
            last = e
            time.sleep(1.5 * (2 ** i))
    raise last


def search_repos(query, n, token):
    """GraphQL 搜索（顺带取 pushedAt 用于预筛）。"""
    Q = """
    query($q: String!, $n: Int!) {
      search(query: $q, type: REPOSITORY, first: $n) {
        repositoryCount
        nodes {
          ... on Repository {
            nameWithOwner name owner { login }
            stargazerCount forkCount description createdAt pushedAt
            isArchived isFork homepageUrl
            licenseInfo { spdxId }
            primaryLanguage { name }
            repositoryTopics(first: 12) { nodes { topic { name } } }
          }
        }
      }
    }
    """
    d = graphql(Q, {"q": query, "n": n}, token)
    out = []
    for nd in (d.get("search") or {}).get("nodes") or []:
        if not nd or "nameWithOwner" not in nd:
            continue
        out.append({
            "full_name": nd["nameWithOwner"],
            "name": nd["name"],
            "owner": (nd.get("owner") or {}).get("login", ""),
            "stars": nd.get("stargazerCount") or 0,
            "forks": nd.get("forkCount") or 0,
            "description": nd.get("description") or "",
            "created": (nd.get("createdAt") or "")[:10],
            "pushed": (nd.get("pushedAt") or "")[:10],
            "home": nd.get("homepageUrl") or "",
            "archived": nd.get("isArchived"),
            "fork": nd.get("isFork"),
            "license": ((nd.get("licenseInfo") or {}).get("spdxId")) or "-",
            "lang": ((nd.get("primaryLanguage") or {}).get("name")) or "-",
            "topics": [t["topic"]["name"] for t in
                       ((nd.get("repositoryTopics") or {}).get("nodes") or [])],
        })
    return out, (d.get("search") or {}).get("repositoryCount") or 0


# 本月提交历史（只要作者 login，不取提交详情）
# 注意：不要在查询里加 rateLimit 字段 —— 它会重复计费，实测会瞬间打爆配额。
Q_HIST = """
query($owner: String!, $name: String!, $since: GitTimestamp!, $after: String) {
  repository(owner: $owner, name: $name) {
    defaultBranchRef {
      target {
        ... on Commit {
          history(first: 100, since: $since, after: $after) {
            totalCount
            pageInfo { hasNextPage endCursor }
            nodes { author { user { login } } }
          }
        }
      }
    }
  }
}
"""


def search_repos_rest(query, per_page, token, headers):
    """REST 搜索降级路径（search 配额独立于 GraphQL）。"""
    qs = urllib.parse.urlencode({"q": query, "sort": "stars",
                                 "order": "desc", "per_page": per_page})
    data, _ = rest_get(f"https://api.github.com/search/repositories?{qs}",
                        token, headers)
    items = (data or {}).get("items") or []
    out = []
    for r in items:
        if not r.get("full_name"):
            continue
        out.append({
            "full_name": r["full_name"],
            "name": r["name"],
            "owner": (r.get("owner") or {}).get("login", ""),
            "stars": r.get("stargazers_count") or 0,
            "forks": r.get("forks_count") or 0,
            "description": r.get("description") or "",
            "created": (r.get("created_at") or "")[:10],
            "pushed": (r.get("pushed_at") or "")[:10],
            "home": r.get("homepage") or "",
            "archived": r.get("archived"),
            "fork": r.get("fork"),
            "license": ((r.get("license") or {}).get("spdx_id")) or "-",
            "lang": r.get("language") or "-",
            "topics": r.get("topics") or [],
        })
    return out, (data or {}).get("total_count") or 0


def collect_candidates(token, topics, per_topic=60, headers=None):
    """按主题抓候选池。

    两套配额要分清：
    - GraphQL：按节点数计费，5000 点/小时。大搜索很容易打爆（本项目已踩过）。
    - REST search：独立配额，每分钟 10 次、每次最多 100 条，单次免费。
    所以默认用 REST search 抓候选池（便宜且配额独立），
    GraphQL 只用于少数需要 pushedAt 精确值的场合。

    注意：REST /search/repositories 不返回 topics 字段，
    分类标签会因此降级（主指标不受影响）。
    """
    pool = {}

    def one_topic(t):
        try:
            return t, search_repos_rest(f"topic:{t}", min(per_topic, 100),
                                        token, headers)
        except Exception as e:
            print(f"  ! topic:{t} 失败 {str(e)[:70]}", file=sys.stderr)
            return t, ([], 0)

    # REST search 每分钟仅 10 次，串行 + 节流，避免触发限流
    for t in topics:
        _, (repos, total) = one_topic(t)
        print(f"  · topic:{t} 命中 {total:,}")
        for r in repos:
            if r.get("archived") or r.get("fork"):
                continue
            pool.setdefault(r["full_name"], r)
        time.sleep(1.2)
    return list(pool.values())


def filter_candidates(repos, since):
    """排除教程/清单/合集、归档仓库、非 Agent 通用软件，以及「本月没推过」的仓库。"""
    out = []
    for r in repos:
        name = (r.get("name") or "").lower()
        desc = (r.get("description") or "").lower()
        full = (r.get("full_name") or "").lower()
        topics = [t.lower() for t in (r.get("topics") or [])]
        if any(p in name for p in EXCLUDE_NAME_PAT):
            continue
        if any(p in desc for p in ("awesome list", "curated list",
                                   "collection of", "resources for",
                                   "learning path", "study guide")):
            continue
        if topics and all(any(p in t for p in EXCLUDE_TOPIC_PAT) for t in topics):
            continue
        # 通用软件排除（带白名单，避免误杀确实是 Agent 工具的同名项目）
        if full not in EXCLUDE_REPO_ALLOW:
            if any(full == p or full.endswith("/" + p) for p in EXCLUDE_REPO_PAT):
                continue
        # 非 Agent 主体判定：描述里出现明显的非 Agent 领域信号
        if any(p in desc for p in AGENT_NEGATIVE_PAT):
            continue
        # 正向判定：确实是 Agent 生态项目
        # 先看名称+描述（必须命中，否则多半是只打了 topic 蹭标签）
        # 再看 topics（补充信号）
        name_desc = " ".join([name, desc])
        if not any(p in name_desc for p in AGENT_NAME_DESC_PAT):
            continue
        blob = " ".join([name, desc, " ".join(topics)])
        if not any(p in blob for p in AGENT_CORE_PAT):
            continue
        # 零成本预筛：本月没推过 => 本月不可能活跃
        if (r.get("pushed") or "") < since:
            continue
        out.append(r)
    return out


def graphql_remaining(token, cache=None):
    """查 GraphQL 剩余配额，查不到返回 None。

    带缓存：配额查询本身也要花 1 点，不能每个仓库查一次。
    缓存有效期 30 秒，足够覆盖一个批次。
    """
    if cache is not None:
        val, ts = cache
        if ts is not None and (time.time() - ts) < 30:
            return val
    try:
        d = graphql("query { rateLimit { remaining } }", {}, token, retries=1)
        val = (d.get("rateLimit") or {}).get("remaining")
    except Exception:
        val = None
    if cache is not None:
        cache[0], cache[1] = val, time.time()
    return val


def commits_since_graphql(owner, name, since_ts, token, max_pages):
    """用 GraphQL 翻页统计本月提交的独立人类作者。

    为什么不用 REST /commits：
    实测大仓库单页 REST 响应 536 KB / 11 秒，还常触发 IncompleteRead；
    GraphQL 只取 author.login 一个字段，单页 4.4 KB / 1.6 秒 —— 快 7 倍、轻 120 倍。
    且 GraphQL 每页只消耗 1 点配额（实测 cost=1），REST 则是 100 次请求 = 1 点。

    注意：查询里不要带 rateLimit 字段，它会重复计费。
    """
    humans, bots, anon = set(), 0, 0
    after, total = None, 0
    for _ in range(max_pages):
        d = graphql(Q_HIST, {"owner": owner, "name": name, "since": since_ts,
                             "after": after}, token)
        r = d.get("repository")
        if not r:
            break
        h = (((r.get("defaultBranchRef") or {}).get("target") or {})
             .get("history") or {})
        total = h.get("totalCount") or 0
        for nd in (h.get("nodes") or []):
            u = ((nd.get("author") or {}).get("user") or {}).get("login")
            if not u:
                anon += 1
            elif is_bot(u):
                bots += 1
            else:
                humans.add(u)
        pi = h.get("pageInfo") or {}
        if not pi.get("hasNextPage"):
            break
        after = pi.get("endCursor")
    return {"humans": len(humans), "bots": bots, "anon": anon,
            "commits": total, "authors": sorted(humans)}


def commits_since_rest(full_name, since, token, headers, max_pages):
    """REST 降级路径：翻页取本月提交，统计独立人类作者。"""
    humans, bots, anon = set(), 0, 0
    total = 0
    for pg in range(1, max_pages + 1):
        url = (f"https://api.github.com/repos/{full_name}/commits"
               f"?since={since}&per_page=100&page={pg}")
        try:
            data, link = rest_get(url, token, headers)
        except Exception:
            break
        if not data:
            break
        for c in data:
            au = (c.get("author") or {})
            login = au.get("login")
            if not login:
                anon += 1
                total += 1
                continue
            total += 1
            if is_bot(login):
                bots += 1
            else:
                humans.add(login)
        if 'rel="next"' not in (link or ""):
            break
    return {"humans": len(humans), "bots": bots, "anon": anon,
            "commits": total, "authors": sorted(humans)}


def merged_pr_count(full_name, since_date, token, headers=None):
    """本月合并 PR 数。

    优先走 REST search/issues（配额独立，每分钟 10 次），
    GraphQL 作为备选（1 点/仓库）。
    REST 的 search 每分钟 10 次，候选池大时会限流 —— 所以并发要用小值。
    """
    q = f"repo:{full_name} is:pr is:merged merged:>={since_date}"
    if headers:
        try:
            qs = urllib.parse.urlencode({"q": q, "per_page": 1})
            data, _ = rest_get(
                f"https://api.github.com/search/issues?{qs}", token, headers)
            if data is not None:
                return data.get("total_count", 0)
        except Exception:
            pass
    try:
        d = graphql("query($q: String!) { search(query: $q, type: ISSUE) "
                    "{ issueCount } }", {"q": q}, token)
        return d["search"]["issueCount"]
    except Exception:
        return -1


def main():
    ap = argparse.ArgumentParser(description="抓取 GitHub 本月活跃度榜单数据")
    ap.add_argument("--limit", type=int, default=10)
    ap.add_argument("--out", default="data.json")
    ap.add_argument("--since", default="", help="起始日期 YYYY-MM-DD，默认当月 1 日")
    ap.add_argument("--metric", default="contributors",
                    choices=["contributors", "commits", "merged_prs"],
                    help="主排序指标，默认 contributors（本月独立贡献者数）")
    ap.add_argument("--topics", default="", help="逗号分隔的主题，默认 AI Agent 生态主题")
    ap.add_argument("--per-topic", type=int, default=60)
    ap.add_argument("--workers", type=int, default=6)
    ap.add_argument("--max-pages", type=int, default=25,
                    help="每个仓库最多翻多少页提交（100 条/页），默认 25")
    ap.add_argument("--quota-floor", type=int, default=500,
                    help="GraphQL 剩余配额低于此值时改用 REST 路线（core 配额独立），"
                         "默认 500")
    ap.add_argument("--min-stars", type=int, default=0)
    ap.add_argument("--desc-file", help="每行一条中文说明，与仓库顺序对应")
    args = ap.parse_args()

    token = F.get_token()
    if not token:
        print("! 需要 GitHub 凭据（设置 GITHUB_TOKEN 或执行 gh auth login）",
              file=sys.stderr)
        sys.exit(1)
    headers = _headers(token)

    today = datetime.date.today()
    since = args.since or today.replace(day=1).isoformat()
    since_ts = since + "T00:00:00Z"
    topics = ([t.strip() for t in args.topics.split(",") if t.strip()]
              if args.topics else AGENT_TOPICS)

    print(f"· 统计窗口：{since} 至今 · 主指标：{args.metric}")
    print(f"· 抓取候选池（{len(topics)} 个主题）...")
    pool = collect_candidates(token, topics, args.per_topic, headers)
    pool = filter_candidates(pool, since)
    if args.min_stars:
        pool = [r for r in pool if r.get("stars", 0) >= args.min_stars]
    print(f"  过滤后 {len(pool)} 个候选（本月有推送）")

    print(f"· 采集本月活跃度（并发 {args.workers}）...")
    rows, failed = [], 0

    quota_cache = [None, None]

    def one(r):
        owner, name = r["full_name"].split("/", 1)
        # 优先 GraphQL（快 7 倍、轻 120 倍），配额不足时降级 REST
        st = None
        rem = graphql_remaining(token, quota_cache)
        if rem is None or rem > args.quota_floor:
            try:
                st = commits_since_graphql(owner, name, since_ts, token,
                                           args.max_pages)
            except Exception:
                st = None
        if st is None or (st["commits"] == 0 and st["humans"] == 0):
            # GraphQL 配额耗尽或静默失败 -> REST 降级（core 配额独立）
            st = commits_since_rest(r["full_name"], since_ts, token,
                                    headers, args.max_pages)
        total = st["commits"]
        out = {
            "repo": r["full_name"], "name": r["name"], "owner": r["owner"],
            "stars": r.get("stars", 0), "forks": r.get("forks", 0),
            "created": r.get("created", ""), "pushed": r.get("pushed", ""),
            "desc_en": r.get("description", ""),
            "description": r.get("description", ""),
            "home": r.get("home", ""), "lang": r.get("lang", "-"),
            "license": r.get("license", "-"), "topics": r.get("topics", []),
            "contributors_dec": st["humans"], "commits_dec": total,
            "bots_dec": st["bots"], "anon_dec": st["anon"],
            "authors": st["authors"][:12],
        }
        out["merged_prs"] = merged_pr_count(out["repo"], since, token, headers)
        return out

    with ThreadPoolExecutor(max_workers=args.workers) as ex:
        futs = [ex.submit(one, r) for r in pool]
        for i, fut in enumerate(futs, 1):
            try:
                rows.append(fut.result())
            except Exception:
                failed += 1
            if i % 50 == 0:
                print(f"  · {i}/{len(pool)}  成功 {len(rows)}", flush=True)

    if not rows:
        print("! 未取到任何仓库数据", file=sys.stderr)
        sys.exit(1)

    rows.sort(key=lambda x: (-(x.get(METRIC_KEY[args.metric]) or 0), -x["stars"]))
    for i, r in enumerate(rows, 1):
        r["rank"] = i
        r["tag"] = F.guess_agent_tag(r)
        r["desc"] = ""

    if args.desc_file and os.path.exists(args.desc_file):
        with open(args.desc_file, encoding="utf-8") as f:
            lines = [l.strip() for l in f.read().split("\n") if l.strip()]
        for r, d in zip(rows, lines):
            r["desc"] = d

    final = rows[:args.limit]
    data = {
        "snapshot_at": datetime.datetime.now().strftime("%Y-%m-%d %H:%M"),
        "query": f"active since {since}",
        "scope": "repo",
        "metric": args.metric,
        "window_start": since,
        "items": final,
    }
    with open(args.out, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    print(f"✓ 已写入 {args.out}（{len(final)} 条，失败 {failed}）")
    for r in final:
        print(f"  {r['rank']:>2}. {r['repo']:<44} 贡献者 {r['contributors_dec']:>4} "
              f"提交 {r['commits_dec']:>6} PR {r['merged_prs']:>6} ★ {r['stars']:,}")


if __name__ == "__main__":
    main()

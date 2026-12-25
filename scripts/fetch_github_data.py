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
import subprocess
import sys
import time
import urllib.error
import urllib.request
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
# 一次拿到：基础字段 + topics + 根目录全部条目 + SKILL.md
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
        skillMd: object(expression: "HEAD:SKILL.md") { __typename ... on Blob { byteSize } }
        skillsTree: object(expression: "HEAD:skills/") {
          __typename
          ... on Tree { entries { name type } }
        }
        agentsTree: object(expression: "HEAD:.agents/") {
          __typename
          ... on Tree { entries { name type } }
        }
        tree: object(expression: "HEAD:") {
          __typename
          ... on Tree { entries { name type path } }
        }
      }
    }
  }
}
"""


def search_graphql(search_query, limit, token):
    """GraphQL 搜索，返回带根目录条目的仓库列表。"""
    # 多取一些，用于过滤后补足数量
    n = min(max(limit * 3, 20), 100)
    data = graphql(QUERY, {"q": search_query, "n": n}, token)
    nodes = data["search"]["nodes"]
    out = []
    for n_ in nodes:
        if not n_ or "nameWithOwner" not in n_:
            continue
        tree = (n_.get("tree") or {}).get("entries") or []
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
            "_has_skill_md": bool(n_.get("skillMd")),
            "_root_entries": [e["name"] for e in tree],
            "_skills_count": len((n_.get("skillsTree") or {}).get("entries") or []),
            "_agents_count": len((n_.get("agentsTree") or {}).get("entries") or []),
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


def classify(repo, scope):
    """返回 (是否保留, 原因)。scope: skill | repo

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


# ---------------- 自动分类标签 ----------------
TAG_RULES = [
    ("安全", ["security", "audit", "pentest", "vulnerab", "cve", "threat", "redteam", "soc2", "osv"]),
    ("架构", ["architect", "archify", "schema", "infra", "topolog", "design-doc"]),
    ("知识图谱", ["knowledge", "rag", "memory", "context", "wiki", "graphify", "graph"]),
    ("研究", ["research", "search", "scrap", "survey", "paper", "academic", "arxiv", "news"]),
    ("写作", ["writ", "copy", "blog", "humaniz", "ghostwrit", "seo", "markdown", "book", "doc"]),
    ("设计", ["design", "ui", "ux", "frontend", "css", "taste", "impeccable", "style", "pixel", "svg"]),
    ("工程规范", ["guideline", "karpathy", "ponytail", "review", "refactor", "lint", "test", "perf", "commit"]),
    ("工具", ["tool", "cli", "api", "mcp", "plugin", "extension", "bridge", "bot", "agent"]),
]


def guess_tag(repo):
    blob = " ".join([
        repo.get("name", ""),
        repo.get("description") or "",
        " ".join(repo.get("topics") or []),
    ]).lower()
    for tag, keys in TAG_RULES:
        for k in keys:
            if k in blob:
                return tag
    return "其他"


# ---------------- 主流程 ----------------
def main():
    ap = argparse.ArgumentParser(description="抓取 GitHub 榜单数据（GraphQL）")
    ap.add_argument("--query", help="搜索关键词")
    ap.add_argument("--repos", help="逗号分隔的仓库名 owner/name")
    ap.add_argument("--topic", help="按 topic 扫描")
    ap.add_argument("--limit", type=int, default=10)
    ap.add_argument("--out", default="data.json")
    ap.add_argument("--scope", choices=["skill", "repo"], default="skill",
                    help="skill=严格排除合集/教程/非技能；repo=通用仓库榜，只排除精选列表")
    ap.add_argument("--keep-all", action="store_true", help="完全不过滤")
    ap.add_argument("--desc-file", help="每行一条中文说明，与仓库顺序对应")
    args = ap.parse_args()

    if not (args.query or args.repos or args.topic):
        ap.error("必须提供 --query / --repos / --topic 之一")

    token = get_token()
    if not token:
        print("! 未找到 GitHub 凭据。匿名 GraphQL 会立即失败，"
              "请设置 GITHUB_TOKEN 或执行 gh auth login。", file=sys.stderr)
        sys.exit(2)

    print(f"· 抓取中（{'gh CLI' if _gh_ok() else 'REST'}，scope={args.scope}）...")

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
        q = f"topic:{args.topic}" if args.topic else args.query
        if args.topic and args.query:
            q += f" {args.query}"
        q += " sort:stars-desc"
        try:
            repos, total = search_graphql(q, args.limit, token)
            print(f"  搜索命中 {total:,} 个仓库")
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
    if args.keep_all:
        final = uniq[: args.limit]
    else:
        final = []
        for r in uniq:
            ok, why = classify(r, args.scope)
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
            "tag": guess_tag(r),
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
    }


if __name__ == "__main__":
    main()

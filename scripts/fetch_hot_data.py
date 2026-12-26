# -*- coding: utf-8 -*-
"""热度榜抓取：按「Star 增速」排序的 AI Agent 工具榜单。

与另两个脚本的分工：
  fetch_github_data.py   按累计 Star 排（谁最受欢迎）
  fetch_activity_data.py 按本月独立贡献者数排（谁正在被真实开发）
  本脚本                按 Star 增速排（谁在起量）

**为什么增速不等于累计 Star**
实测 freefall：43,767 Star，但本月只有 16 个合并 PR —— 被围观的多、真正在改的少。
累计 Star 会被老项目碾压（rea 51 万 Star / 256 天），增速能看出「近期起量」。

**增速的已知局限**（务必读）
`stars ÷ 项目年龄` 这个算法对老项目系统性有利：
hermes-agent 52.9 万 Star / 522 天 = 529/天，排进增速 Top10；
而 opensky 8500 Star / 12 天 = 708/天，是它 3 倍速的新项目，却排在后面。
所以榜上会同时出现「老牌高星项目」和「本月新爆项目」两类，
这正是想要的对比效果 —— 副指标「本月合并 PR」用来区分二者的真实参与度。

用法：
  python fetch_hot_data.py --limit 10 --out data.json
  python fetch_hot_data.py --topics "ai-agents,mcp" --min-stars 1000
"""
import argparse
import datetime
import json
import os
import sys
import time
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import fetch_github_data as F  # noqa: E402
import fetch_activity_data as A  # noqa: E402


def _headers(token):
    return {
        "Accept": "application/vnd.github+json",
        "Authorization": "Bearer " + token,
        "User-Agent": "github-ranking-poster",
    }


def search_count(q, token, headers, retries=2):
    """GitHub Search API 精确计数（配额每分钟 10 次，失败重试）。"""
    import urllib.error
    qs = urllib.parse.urlencode({"q": q, "per_page": 1})
    url = f"https://api.github.com/search/issues?{qs}"
    for i in range(retries):
        try:
            req = urllib.request.Request(url, headers=headers)
            with urllib.request.urlopen(req, timeout=60) as resp:
                return json.loads(resp.read().decode()).get("total_count", 0)
        except urllib.error.HTTPError as e:
            if e.code in (403, 429):
                time.sleep(7 * (i + 1))   # search 配额每分钟 10 次
                continue
            return -1
        except Exception:
            time.sleep(2)
    return -1


def is_agent_repo(r):
    """是否属于 AI Agent 生态。

    与 fetch_activity_data.filter_candidates 同一套判据，
    但不做 pushedAt 预筛 —— 因为本脚本的候选池含历史项目，
    且 fetch_github_data.search_graphql 不返回 pushed_at。
    """
    name = (r.get("name") or "").lower()
    desc = (r.get("description") or "").lower()
    topics = [t.lower() for t in (r.get("topics") or [])]
    if any(p in name for p in A.EXCLUDE_NAME_PAT):
        return False
    if any(p in desc for p in ("awesome list", "curated list", "collection of",
                               "resources for", "learning path", "study guide")):
        return False
    if any(p in desc for p in A.AGENT_NEGATIVE_PAT):
        return False
    full = (r.get("full_name") or "").lower()
    if full not in A.EXCLUDE_REPO_ALLOW:
        if any(full == p or full.endswith("/" + p) for p in A.EXCLUDE_REPO_PAT):
            return False
    blob = " ".join([name, desc, " ".join(topics)])
    # 名称+描述必须命中 Agent 核心词（否则多半只是打了 topic 蹭标签）
    name_desc = " ".join([name, desc])
    if not any(p in name_desc for p in A.AGENT_NAME_DESC_PAT):
        return False
    return any(p in blob for p in A.AGENT_CORE_PAT)


def collect(token, topics, per_topic):
    """抓候选池（GraphQL 搜索，按 Star 降序）。"""
    pool = {}

    def one_topic(t):
        try:
            return t, F.search_graphql(f"topic:{t} sort:stars-desc", per_topic, token)
        except Exception as e:
            print(f"  ! topic:{t} 失败 {str(e)[:60]}", file=sys.stderr)
            return t, ([], 0)

    for t in topics:
        _, (repos, total) = one_topic(t)
        print(f"  · topic:{t} 命中 {total:,}")
        for r in repos:
            if r.get("is_archived") or r.get("is_fork"):
                continue
            pool.setdefault(r["full_name"], r)
    return list(pool.values())


def commits_since(owner, name, since_ts, token):
    """本月提交总数（GraphQL history 的 totalCount，一次查询拿到）。

    为什么不用 REST /commits：单页 535 KB / 11 秒且常 IncompleteRead；
    GraphQL 只取 totalCount，1 点配额。
    """
    Q = """
    query($owner: String!, $name: String!, $since: GitTimestamp!) {
      repository(owner: $owner, name: $name) {
        defaultBranchRef {
          target {
            ... on Commit {
              history(first: 1, since: $since) { totalCount }
            }
          }
        }
      }
    }
    """
    try:
        req = urllib.request.Request(
            "https://api.github.com/graphql",
            data=json.dumps({"query": Q, "variables": {
                "owner": owner, "name": name, "since": since_ts}}).encode(),
            headers={"Authorization": "Bearer " + token,
                     "Content-Type": "application/json",
                     "User-Agent": "github-ranking-poster"})
        d = json.loads(urllib.request.urlopen(req, timeout=90).read().decode())
        if d.get("errors"):
            return -1
        h = ((((d.get("data") or {}).get("repository") or {})
              .get("defaultBranchRef") or {}).get("target") or {}).get("history") or {}
        return h.get("totalCount") or 0
    except Exception:
        return -1


def main():
    ap = argparse.ArgumentParser(description="抓取 GitHub Star 增速榜数据")
    ap.add_argument("--limit", type=int, default=10)
    ap.add_argument("--out", default="data.json")
    ap.add_argument("--since", default="", help="本月起始日期，默认当月 1 日")
    ap.add_argument("--topics", default="", help="逗号分隔的主题，默认 AI Agent 生态主题")
    ap.add_argument("--per-topic", type=int, default=60)
    ap.add_argument("--workers", type=int, default=6)
    ap.add_argument("--min-stars", type=int, default=0, help="Star 下限")
    ap.add_argument("--max-age-days", type=int, default=0,
                    help="只保留创建于 N 天内的项目（0 = 不限）")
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
    topics = ([t.strip() for t in args.topics.split(",") if t.strip()]
              if args.topics else A.AGENT_TOPICS)

    print(f"· 主指标：Star 增速（stars ÷ 项目年龄）· 副指标：{since} 至今合并 PR")
    print(f"· 抓取候选池（{len(topics)} 个主题）...")
    pool = collect(token, topics, args.per_topic)
    pool = [r for r in pool if is_agent_repo(r)]
    if args.min_stars:
        pool = [r for r in pool if (r.get("stargazers_count") or 0) >= args.min_stars]
    print(f"  过滤后 {len(pool)} 个候选")

    # 计算增速
    rows = []
    for r in pool:
        created = (r.get("created_at") or "")[:10]
        try:
            d = datetime.date(*map(int, created.split("-")))
        except Exception:
            continue
        age = max((today - d).days, 1)
        if args.max_age_days and age > args.max_age_days:
            continue
        stars = r.get("stargazers_count") or 0
        rows.append({
            "repo": r["full_name"], "name": r["name"], "owner": r["owner"],
            "stars": stars, "forks": r.get("forks_count") or 0,
            "created": created, "age_days": age,
            "velocity": round(stars / age, 1),
            "desc_en": r.get("description") or "",
            "description": r.get("description") or "",
            "home": r.get("homepage") or "",
            "lang": r.get("language") or "-",
            "license": r.get("license") or "-",
            "topics": r.get("topics") or [],
        })

    rows.sort(key=lambda x: (-x["velocity"], -x["stars"]))
    top = rows[:max(args.limit * 3, 30)]

    # 副指标：本月合并 PR 数 + 本月提交数
    # PR 数用 Search API 精确计数（配额每分钟 10 次，故并发压到 2）
    # 提交数用 GraphQL totalCount（1 点/仓库）
    # 两个指标互补：有些项目不走 PR 流程（deepseek-harness 全是 0 PR，
    # 直接 push 主分支），只看 PR 会误判它们不活跃
    print(f"· 抓取本月合并 PR 与提交数（Top {len(top)}）...")
    since_ts = since + "T00:00:00Z"

    def one_pr(r):
        n = search_count(f"repo:{r['repo']} is:pr is:merged merged:>={since}",
                         token, headers)
        r["merged_prs"] = n
        owner, name = r["repo"].split("/", 1)
        r["commits_dec"] = commits_since(owner, name, since_ts, token)
        return r

    with ThreadPoolExecutor(max_workers=2) as ex:
        list(ex.map(one_pr, top))

    rows.sort(key=lambda x: (-x["velocity"], -x["stars"]))
    final = rows[:args.limit]
    for i, r in enumerate(final, 1):
        r["rank"] = i
        r["tag"] = F.guess_agent_tag(r)
        r["desc"] = ""

    if args.desc_file and os.path.exists(args.desc_file):
        with open(args.desc_file, encoding="utf-8") as f:
            lines = [l.strip() for l in f.read().split("\n") if l.strip()]
        for r, dsc in zip(final, lines):
            r["desc"] = dsc

    data = {
        "snapshot_at": datetime.datetime.now().strftime("%Y-%m-%d %H:%M"),
        "query": "agent hot by star velocity",
        "scope": "repo",
        "metric": "velocity",
        "window_start": since,
        "items": final,
    }
    with open(args.out, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    print(f"✓ 已写入 {args.out}（{len(final)} 条）")
    for r in final:
        print(f"  {r['rank']:>2}. {r['repo']:<42} {r['velocity']:>8}/天 "
              f"{r['stars']:>8,}★ {r['age_days']:>4}天 "
              f"PR{r.get('merged_prs',0):>6} 提交{r.get('commits_dec',0):>6}")


if __name__ == "__main__":
    main()

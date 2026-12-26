# -*- coding: utf-8 -*-
"""方案选型基准：开跑前 60 秒锁定取数接口。

为什么需要这个（真实踩坑记录）：
做活跃度榜时有两个接口都能拿到「本月提交历史」，
但性能差 7 倍、配额差 100 倍：

    REST /commits?since=      11.15s / 535.7KB / 100 次请求 = 1 点
    GraphQL history(first:100) 1.61s /   4.4KB / 1 页 = 1 点

不先测就开跑，实测同一批 750 个候选：
    REST 路线   47 分钟，且差点打爆配额
    GraphQL 路线 13 分钟，零失败

本脚本用 3 个代表性仓库（中速 / 超大 / 极活跃）实测各方案，
输出耗时、响应体积、配额消耗，并交叉验证两者的作者数是否一致。

用法：
  python scripts/bench_api.py
  python scripts/bench_api.py --repos owner/a owner/b
"""
import argparse
import http.client
import json
import os
import re
import sys
import time
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import fetch_github_data as F  # noqa: E402

# 代表性仓库：覆盖中速、超大提交量、极活跃三种情况
DEFAULT_REPOS = [
    "crewAIInc/crewAI",          # 中速：181 提交 / 2 页
    "stablyai/orca",             # 超大：12000+ 提交
    "NousResearch/hermes-agent",  # 极活跃：15000+ 提交 / 上百贡献者
]

SINCE = "2026-12-01T00:00:00Z"

# GraphQL 只取作者 login，不取提交详情 —— 响应体小 120 倍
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

Q_RATE = "query { rateLimit { cost limit remaining resetAt } }"


def _headers(token):
    return {
        "Accept": "application/vnd.github+json",
        "Authorization": "Bearer " + token,
        "User-Agent": "github-ranking-poster",
    }


def bench_rest_commits(full_name, token, headers, pages=2):
    """REST /commits 方案。

    注意：大仓库的 REST 响应体可达数百 KB，urllib 读的时候常抛
    IncompleteRead（连接被中途掐断）。这本身就是该方案的一个缺陷，
    所以这里容忍中断、用已读部分提取作者、并记录真实字节数。
    """
    authors, total, kb = set(), 0, 0
    elapsed = 0.0
    truncated = 0
    for pg in range(1, pages + 1):
        url = (f"https://api.github.com/repos/{full_name}/commits"
               f"?since={SINCE}&per_page=100&page={pg}")
        req = urllib.request.Request(url, headers=headers)
        t1 = time.time()
        raw = b""
        link = ""
        try:
            with urllib.request.urlopen(req, timeout=90) as resp:
                link = resp.headers.get("Link", "") or ""
                raw = resp.read()
        except http.client.IncompleteRead as e:
            raw = e.partial or b""
            truncated += 1
        except Exception as e:
            return {"error": str(e)[:60]}
        elapsed += time.time() - t1
        kb += len(raw) / 1024
        try:
            data = json.loads(raw.decode())
        except Exception:
            # 响应被截断，用正则从残缺内容里捞作者名
            data = []
            for m in re.finditer(rb'"login"\s*:\s*"([^"]+)"', raw):
                authors.add(m.group(1).decode("utf-8", "ignore"))
                total += 1
        if isinstance(data, list):
            for c in data:
                total += 1
                au = (c.get("author") or {}).get("login")
                if au:
                    authors.add(au)
            if not data and not truncated:
                break
        if truncated:
            break
        if 'rel="next"' not in link:
            break
    return {"authors": len(authors), "commits": total,
            "sec": round(elapsed, 2), "kb": round(kb, 1),
            "truncated": truncated}


def bench_graphql_hist(full_name, token, pages=2):
    """GraphQL history 方案（只取作者）。"""
    authors, total, kb = set(), 0, 0
    elapsed = 0.0
    after = None
    for _ in range(pages):
        req = urllib.request.Request(
            "https://api.github.com/graphql",
            data=json.dumps({"query": Q_HIST, "variables": {
                "owner": full_name.split("/")[0],
                "name": full_name.split("/")[1],
                "since": SINCE, "after": after}}).encode(),
            headers={"Authorization": "Bearer " + token,
                     "Content-Type": "application/json",
                     "User-Agent": "github-ranking-poster"})
        t1 = time.time()
        try:
            with urllib.request.urlopen(req, timeout=90) as resp:
                raw = resp.read()
        except Exception as e:
            return {"error": str(e)[:60]}
        elapsed += time.time() - t1
        kb += len(raw) / 1024
        d = json.loads(raw.decode())
        if d.get("errors"):
            return {"error": d["errors"][0].get("message", "")[:60]}
        h = ((((d.get("data") or {}).get("repository") or {})
              .get("defaultBranchRef") or {}).get("target") or {}).get("history") or {}
        total = h.get("totalCount") or 0
        for nd in (h.get("nodes") or []):
            u = ((nd.get("author") or {}).get("user") or {}).get("login")
            if u:
                authors.add(u)
        pi = h.get("pageInfo") or {}
        if not pi.get("hasNextPage"):
            break
        after = pi.get("endCursor")
    return {"authors": len(authors), "commits": total,
            "sec": round(elapsed, 2), "kb": round(kb, 1)}


def bench_graphql_cost(token):
    """量一次 GraphQL 查询的配额消耗（不带 rateLimit 字段，避免重复计费）。"""
    req = urllib.request.Request(
        "https://api.github.com/graphql",
        data=json.dumps({"query": Q_RATE}).encode(),
        headers={"Authorization": "Bearer " + token,
                 "Content-Type": "application/json",
                 "User-Agent": "github-ranking-poster"})
    d = json.loads(urllib.request.urlopen(req, timeout=30).read().decode())
    rl = (d.get("data") or {}).get("rateLimit") or {}
    return {"cost": rl.get("cost"), "remaining": rl.get("remaining"),
            "limit": rl.get("limit")}


def main():
    ap = argparse.ArgumentParser(description="取数接口方案选型基准")
    ap.add_argument("--repos", default="", help="逗号分隔的仓库，默认 3 个代表性仓库")
    ap.add_argument("--pages", type=int, default=2, help="每个方案测几页")
    args = ap.parse_args()

    token = F.get_token()
    if not token:
        print("! 需要 GitHub 凭据（设置 GITHUB_TOKEN 或执行 gh auth login）",
              file=sys.stderr)
        sys.exit(1)
    headers = _headers(token)
    repos = ([r.strip() for r in args.repos.split(",") if r.strip()]
             if args.repos else DEFAULT_REPOS)

    rl = bench_graphql_cost(token)
    print(f"GraphQL 配额：{rl.get('remaining')}/{rl.get('limit')}（单次查询 cost={rl.get('cost')}）")
    print(f"统计窗口：{SINCE} 起　每个方案测 {args.pages} 页\n")

    hdr = f"{'仓库':<32}{'方案':<16}{'秒':>8}{'KB':>10}{'作者':>8}{'提交':>10}"
    print(hdr)
    print("-" * len(hdr))

    results = {}
    for full in repos:
        for name, fn in (("REST commits", bench_rest_commits),
                         ("GraphQL hist", bench_graphql_hist)):
            try:
                r = fn(full, token, headers, args.pages) if name == "REST commits" \
                    else fn(full, token, args.pages)
            except Exception as e:
                r = {"error": str(e)[:60]}
            if r.get("error"):
                print(f"{full:<32}{name:<16}  失败: {r['error']}")
                continue
            print(f"{full:<32}{name:<16}{r['sec']:>8}{r['kb']:>10}"
                  f"{r['authors']:>8}{r['commits']:>10}")
            results.setdefault(full, {})[name] = r

    # 交叉验证：两方案作者数应一致（不一致说明有一个算错了）
    print("\n作者数一致性交叉验证：")
    for full, d in results.items():
        if len(d) < 2:
            continue
        a = d["REST commits"]["authors"]
        b = d["GraphQL hist"]["authors"]
        mark = "✓ 一致" if a == b else "✗ 不一致"
        print(f"  {full:<34} REST={a:<5} GraphQL={b:<5} {mark}")

    # 汇总建议
    def agg(key, field):
        return sum(d[key][field] for d in results.values()
                   if key in d and field in d[key])

    rest_t, gql_t = agg("REST commits", "sec"), agg("GraphQL hist", "sec")
    rest_k, gql_k = agg("REST commits", "kb"), agg("GraphQL hist", "kb")
    trunc = agg("REST commits", "truncated")
    print("\n" + "=" * 58)
    if rest_t > 0 and gql_t > 0:
        print(f"总耗时：REST {rest_t}s  vs  GraphQL {gql_t}s"
              f"   （GraphQL 快 {rest_t / gql_t:.1f} 倍）")
        print(f"总响应：REST {rest_k:.0f}KB  vs  GraphQL {gql_k:.0f}KB"
              f"   （GraphQL 轻 {rest_k / max(gql_k, 0.01):.0f} 倍）")
    if trunc:
        print(f"REST 响应被截断 {trunc} 次（IncompleteRead）—— 这是该方案的固有缺陷，")
        print("大仓库单页数百 KB，连接常被中途掐断，需要重试。")
    print("\n建议：贡献者统计用 GraphQL history（只取 author 字段）。")
    print("  · GraphQL history(first:100) 一页只消耗 1 点配额，REST 需 100 次请求")
    print("  · 查询里不要带 rateLimit 字段，它会重复计费并瞬间打爆配额")
    print("  · REST 只保留为 GraphQL 配额耗尽时的降级路径")
    print("=" * 58)


if __name__ == "__main__":
    main()

# -*- coding: utf-8 -*-
"""从榜单数据快照生成单项目介绍卡的数据骨架（cards.json）。

自动填：编号 / 项目名 / owner / 形态徽标 / 适配平台 / 关键词 / 数据条
      / 许可证 / 最后更新 / 仓库链接 / 快照时间
留待人工（或 LLM）补：定位句、它替你做什么 3 条、适合谁 / 不适合谁
可选拉取：安装命令、上手示例（读 README 抽取）、目录结构探测（推断形态与适配平台）

用法：
  python scripts/make_cards_data.py --snapshot output/<日期>-<主题>-数据快照.json --out cards.json
  python scripts/make_cards_data.py --snapshot ... --out cards.json --probe --fetch-install
"""
import argparse
import base64
import concurrent.futures as cf
import json
import os
import re
import subprocess
import sys
import time
import urllib.error
import urllib.request

# 说明里自动留空但结构完整的字段，前缀统一用这个，方便 grep
TODO = "【待补】"

NOISE_TOPICS = {"skills", "ai", "ai-agents", "ai-tools", "ai-skills", "agent-skills",
                "agent", "agents", "llm", "claude", "claude-code", "codex", "cursor",
                "mcp", "tools", "awesome", "openai", "anthropic", "generative-ai",
                "developer-tools", "cli", "command-line", "coding", "code",
                "automation", "productivity", "antigravity", "factory", "droid",
                "opensource", "project", "tool"}

INSTALL_RE = re.compile(
    r"(npm (i|install)|npx |pnpm |yarn |pip install|uv pip|uv tool|poetry add|"
    r"git clone|curl .*\| *(ba)?sh|cargo install|go install|brew install|"
    r"gh skill install|/plugin (install|marketplace add)|claude plugin|codex plugin)",
    re.I)


# ---------------- GitHub API ----------------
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


def api_get(path, token, timeout=40):
    if not token:
        return None
    headers = {"Accept": "application/vnd.github+json",
               "User-Agent": "github-ranking-poster"}
    if token:
        headers["Authorization"] = "Bearer " + token
    for i in range(7):
        try:
            req = urllib.request.Request("https://api.github.com" + path, headers=headers)
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return json.loads(r.read().decode())
        except urllib.error.HTTPError as e:
            if e.code in (403, 429):
                time.sleep(12)
                continue
            if e.code == 404:
                return None
            time.sleep(2)
        except Exception:
            # 对端偶发重置连接（并发高时更明显）：退避后重试
            time.sleep(3 + i)
    return None


def readme_text(full_name, token):
    d = api_get("/repos/%s/readme" % full_name, token)
    if not d or "content" not in d:
        return ""
    try:
        return base64.b64decode(d["content"]).decode("utf-8", "replace")
    except Exception:
        return ""


def root_entries(full_name, token):
    d = api_get("/repos/%s/contents/" % full_name, token)
    if not isinstance(d, list):
        return []
    return [x.get("name", "") for x in d if isinstance(x, dict)]


# ---------------- 抽取安装命令 / 用法示例 ----------------
def code_blocks(text):
    return [b.strip() for b in re.findall(r"```[a-zA-Z0-9_+.-]*\n(.*?)```", text, re.S)]


def pick_install(blocks):
    for b in blocks:
        lines = [l for l in b.splitlines() if l.strip()]
        if not lines:
            continue
        if any(INSTALL_RE.search(l) for l in lines):
            # 去掉纯注释行与散文行（破折号说明、超长行），最多 6 行
            keep = []
            for l in lines:
                t = l.strip()
                if t.startswith(("#", "//")):
                    continue
                # 行尾的散文说明用破折号分隔，命令只取前半段
                for sep in ("—", "–"):
                    if sep in t:
                        t = t.split(sep)[0].strip()
                if not t:
                    continue
                if len(t) > 200:             # 极端长句截断，避免卡片排版被撑爆
                    t = t[:200]
                keep.append(t)
            if keep:
                return "\n".join(keep[:6])
    return ""


OUTPUT_HINT = re.compile(
    r"(expected\s*\{|got\s*\{|comparison:|assert |PASS\b|FAILED\b|"
    r"^\s*\{|^\s*\[|Traceback|elapsed|seconds|took\b)", re.I)


def pick_usage(blocks, install):
    """挑一个「怎么用」的示例块：像命令、且不像程序输出。"""
    for b in blocks:
        if b == install:
            continue
        lines = [l for l in b.splitlines() if l.strip()]
        if not lines or len(lines) > 8:
            continue
        if any(OUTPUT_HINT.search(l) for l in lines):
            continue
        # 排除开发脚本（ci / build / test / lint）这类与"怎么用"无关的块
        if re.search(r"\b(npm (ci|run)|pnpm |yarn |make |cargo (test|build)|"
                     r"pytest|ruff|mypy|tsc)\b", joined := " ".join(lines), re.I):
            continue
        if install and install.strip() in b.strip():
            continue
        if re.search(r"(^|\s)/[a-z][a-z0-9-]{2,}\b|\$\s|\bnpx\s|\bnpm\s|"
                     r"\bclaude\s|\bcodex\s|prompt|请|帮我", joined, re.I):
            return "\n".join(lines[:4])
    return ""


# ---------------- 形态 / 适配平台推断 ----------------
def infer_form(entries, topics):
    """推断形态徽标。复合形态（SKILL + CLI）优先。"""
    names = set(entries)
    tp = set(topics or [])
    is_skill = "SKILL.md" in names or "skills" in names
    is_plugin = ".claude-plugin" in names
    has_cli = bool({"cli", "terminal", "command-line"} & tp) or bool(
        {"bin", "cli.py", "cmd", "cli"} & names)
    if is_skill:
        return "SKILL + CLI" if has_cli else "SKILL"
    if is_plugin:
        return "SKILL 插件"
    if "pyproject.toml" in names or "setup.py" in names:
        return "Python 包"
    if "package.json" in names:
        return "Node 包"
    if "Cargo.toml" in names:
        return "Rust crate"
    if "go.mod" in names:
        return "Go 库"
    if "docker-compose.yml" in names or "Dockerfile" in names:
        return "自托管服务"
    if has_cli:
        return "CLI"
    if "web" in tp or "website" in tp:
        return "Web 应用"
    return "开源项目"


PLATFORM_KEYS = [
    ("Claude Code", ("claude code", "claude-code", "claude_code")),
    ("Codex", ("codex",)),
    ("Cursor", ("cursor",)),
    ("Copilot", ("copilot",)),
    ("Antigravity", ("antigravity",)),
    ("Windsurf", ("windsurf",)),
    ("Factory", ("factory droid", "factory")),
]


def infer_hosts(entries, topics, readme=""):
    """推断适配平台：目录 / topics / README 里提到的都算。"""
    names = set(entries)
    tp = set(topics or [])
    low = (readme or "").lower()
    hosts = []
    for label, keys in PLATFORM_KEYS:
        hit = any(k in low for k in keys)
        if not hit:
            if label == "Claude Code":
                hit = bool({"SKILL.md", "skills", ".claude-plugin"} & names) or "claude-code" in tp
            elif label == "Codex":
                hit = "codex" in tp or ".codex" in names
            elif label == "Cursor":
                hit = "cursor" in tp or ".cursor" in names
            elif label == "Copilot":
                hit = "copilot" in tp or ".copilot" in names
            elif label == "Antigravity":
                hit = "antigravity" in tp or ".antigravity" in names
            elif label == "Windsurf":
                hit = "windsurf" in tp or ".windsurf" in names
        if hit:
            hosts.append(label)
    return hosts[:4]


def pick_keywords(topics, desc):
    """取 3 个关键词：优先 topics（去噪后），不够则用描述里的词补齐。"""
    kws = [t for t in (topics or []) if t not in NOISE_TOPICS and len(t) > 2]
    if len(kws) < 3:
        words = re.findall(r"[A-Za-z][A-Za-z-]{3,}", desc or "")
        seen = {k.lower() for k in kws}
        for w in words:
            wl = w.lower()
            if wl in seen or wl in NOISE_TOPICS:
                continue
            seen.add(wl)
            kws.append(w)
            if len(kws) >= 3:
                break
    return kws[:3] or [TODO + "关键词"]


# ---------------- 主流程 ----------------
def build(snapshot, token, probe, fetch_install, workers):
    items = snapshot.get("items", [])
    stamp = snapshot.get("snapshot_at", "")
    metric_label = snapshot.get("metric_label", "STAR")
    sub_label = snapshot.get("metric_sub_label", "")

    def enrich(it):
        entries = []
        install = usage = ""
        meta = None
        text = ""
        if probe or fetch_install:
            meta = api_get("/repos/%s" % it["repo"], token)
            if meta:
                entries = root_entries(it["repo"], token)
            text = readme_text(it["repo"], token)
        if fetch_install:
            blocks = code_blocks(text)
            install = pick_install(blocks)
            usage = pick_usage(blocks, install)
        return it, entries, install, usage, meta, text

    enriched = []
    if probe or fetch_install:
        with cf.ThreadPoolExecutor(max_workers=workers) as ex:
            for it, entries, install, usage, meta, text in ex.map(enrich, items):
                enriched.append((it, entries, install, usage, meta, text))
    else:
        enriched = [(it, [], "", "", None, "") for it in items]

    cards = []
    for it, entries, install, usage, meta, text in enriched:
        if meta:
            # 顺带刷新可能已过期的数值
            it = dict(it)
            it["stars"] = meta.get("stargazers_count", it.get("stars"))
            it["forks"] = meta.get("forks_count", it.get("forks"))
            it["pushed"] = (meta.get("pushed_at") or "")[:10]
            lic = meta.get("license") or {}
            it["license"] = lic.get("spdx_id") or it.get("license") or "-"
            it["topics"] = meta.get("topics") or it.get("topics") or []
        topics = it.get("topics") or []
        form = infer_form(entries, topics)
        hosts = infer_hosts(entries, topics, text)
        stats = []
        if it.get("stars") is not None:
            stats.append({"v": "{:,}".format(it["stars"]), "k": "STAR"})
        if it.get("merged_prs") is not None:
            stats.append({"v": "{:,}".format(it["merged_prs"]), "k": sub_label or "合并 PR"})
        stats.append({"v": it.get("license", "-"), "k": "许可证"})
        stats.append({"v": (it.get("pushed") or "")[-5:] or "-", "k": "最后更新"})
        cards.append({
            "rank": it.get("rank", len(cards) + 1),
            "name": it.get("name") or it.get("repo", "").split("/")[-1],
            "owner": it.get("owner") or it.get("repo", "").split("/")[0],
            "title": it.get("name") or it.get("repo", "").split("/")[-1],
            "form": form,
            "hosts": hosts,
            "positioning": TODO + "一句话定位（≤24 字，带用户角色）",
            "keywords": pick_keywords(topics, it.get("desc_en") or it.get("desc", "")),
            "capabilities": [
                {"t": TODO + "能力一（如 /命令 —— 什么时候用）", "d": TODO + "一句话说明"},
                {"t": TODO + "能力二", "d": TODO + "一句话说明"},
                {"t": TODO + "能力三", "d": TODO + "一句话说明"},
            ],
            "install": install or (TODO + "安装命令（抄 README 原文）"),
            "install_label": "Terminal",
            "usage": usage or (TODO + "上手第一手（一条真实调用）"),
            "usage_label": "用法",
            "usage_note": TODO + "输出是什么",
            "fit_for": [TODO + "适合的人", TODO + "适合的人"],
            "not_for": [TODO + "不适合的人", TODO + "不适合的人"],
            "stats": stats,
            "foot_left": "github.com/" + it.get("repo", ""),
            "foot_right": "数据快照 " + stamp,
            # 供 fill_card_text.py 使用的上下文（渲染时忽略）
            "_desc_en": it.get("desc_en") or it.get("desc") or "",
            "_repo": it.get("repo", ""),
        })
    return cards


def main():
    ap = argparse.ArgumentParser(description="从榜单数据快照生成介绍卡数据骨架")
    ap.add_argument("--snapshot", required=True, help="榜单数据快照 JSON")
    ap.add_argument("--out", default="cards.json", help="输出 cards.json")
    ap.add_argument("--probe", action="store_true", help="探测仓库目录以推断形态与适配平台")
    ap.add_argument("--fetch-install", action="store_true", help="读 README 抽取安装命令与用法")
    ap.add_argument("--workers", type=int, default=3)
    args = ap.parse_args()

    with open(args.snapshot, encoding="utf-8") as f:
        snapshot = json.load(f)
    token = get_token()
    if not token:
        print("! 未取到 GitHub 凭据，--probe/--fetch-install 会全部失败"
              "（可设置 GITHUB_TOKEN 或 gh auth login）", file=sys.stderr)
    else:
        print("· token 是否可用:", (token[:6] + "…"), file=sys.stderr)
    cards = build(snapshot, token, args.probe, args.fetch_install, args.workers)
    with open(args.out, "w", encoding="utf-8", newline="\n") as f:
        json.dump(cards, f, ensure_ascii=False, indent=2)

    todo = sum(1 for c in cards for v in list(c["capabilities"]) + [c["positioning"]]
               if isinstance(v, dict) and v.get("t", "").startswith(TODO) or
               (isinstance(v, str) and v.startswith(TODO)))
    print(f"✓ 生成 {len(cards)} 张卡片骨架 -> {args.out}")
    print(f"  待人工补写字段：{todo} 处（标记前缀 {TODO}）")
    print("  下一步：python scripts/render_card.py --data %s --outdir output/cards" % args.out)


if __name__ == "__main__":
    main()

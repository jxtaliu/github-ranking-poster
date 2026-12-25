# -*- coding: utf-8 -*-
"""一键出图：解析一句话 -> 抓 GitHub 数据 -> 渲染 PNG/SVG。

用法：
  python make_poster.py "做一张 GitHub 上最火的十个 Skill 的图" --outdir ./out
  python make_poster.py "claude 热门仓库，纸质风格" --outdir ./out --template b
  python make_poster.py "AI 工具 top 15" --outdir ./out --desc desc.txt --svg

流程：
  1. parse_intent.parse() 解析自然语言
  2. fetch_github_data.py 抓取实时数据（自动排除技能合集）
  3. render_poster.py 渲染三套模板
  4. 产出说明 md + 数据快照 json

输出目录结构：
  <outdir>/
    YYYYMMDD-<slug>/
      YYYYMMDD-<slug>-模板A-暗色终端.png
      YYYYMMDD-<slug>-模板B-纸面编辑部.png
      YYYYMMDD-<slug>-模板C-卡片数据.png
      YYYYMMDD-<slug>-数据快照.json
      YYYYMMDD-<slug>-说明.md
"""
import argparse
import datetime
import json
import os
import re
import subprocess
import sys

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, SCRIPT_DIR)

import parse_intent  # noqa: E402

TPL_NAMES = {"a": "暗色终端", "b": "纸面编辑部", "c": "卡片数据"}


def slugify(s):
    s = re.sub(r"[^\w\u4e00-\u9fff\-]+", "", s.strip())
    return s[:24] or "github-ranking"


def build_titles(intent, limit):
    """根据解析结果生成标题。"""
    hint = intent.get("title_hint") or ""
    if hint:
        return hint, f"TOP {limit}"
    q = intent["query"]
    return f"GitHub 上最火的", f"{limit} 个 {q}"


def auto_scope(query, text):
    """自动判定榜单口径。

    query 里出现 skill / agent skill / plugin 等词 => 严格 skill 口径
    其他（框架、库、工具、语言）=> 通用 repo 口径
    """
    blob = (query + " " + text).lower()
    strict_markers = ["skill", "agent skill", "claude skill", "插件"]
    if any(m in blob for m in strict_markers):
        return "skill"
    return "repo"


def run(cmd, cwd=None):
    r = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, timeout=900)
    return r.returncode, r.stdout, r.stderr


def main():
    ap = argparse.ArgumentParser(description="一句话 -> GitHub 榜单海报")
    ap.add_argument("text", help="用户的一句话")
    ap.add_argument("--outdir", default=".", help="输出根目录")
    ap.add_argument("--template", choices=["a", "b", "c"], help="只出这一套模板")
    ap.add_argument("--all-templates", action="store_true", help="三套全出")
    ap.add_argument("--limit", type=int, help="覆盖解析出的数量")
    ap.add_argument("--query", help="覆盖解析出的搜索词")
    ap.add_argument("--width", type=int)
    ap.add_argument("--height", type=int)
    ap.add_argument("--desc-file", help="每行一条中文说明，与仓库顺序对应")
    ap.add_argument("--svg", action="store_true", help="同时输出 SVG")
    ap.add_argument("--keep-bundles", action="store_true", help="保留技能合集")
    ap.add_argument("--scope", choices=["skill", "repo", "auto"], default="auto",
                    help="统计口径：auto=按搜索词自动判断（默认）")
    ap.add_argument("--slug", help="输出目录名")
    ap.add_argument("--brand", default="大象AI Lab", help="品牌名")
    ap.add_argument("--no-brand", action="store_true", help="不显示品牌标识")
    args = ap.parse_args()

    # 1. 解析
    intent = parse_intent.parse(args.text)
    query = args.query or intent["query"]
    limit = args.limit or intent["limit"]
    width = args.width or intent["width"]
    height = args.height or intent["height"]
    tpl = args.template or intent["template"]
    scope = auto_scope(query, args.text) if args.scope == "auto" else args.scope

    templates = list(TPL_NAMES.keys()) if (args.all_templates or not tpl) else [tpl]
    if args.all_templates:
        templates = list(TPL_NAMES.keys())

    t1, t2 = build_titles(intent, limit)
    scope_text = ("仅单一技能独立仓库" if scope == "skill"
                  else "实时抓取 GitHub 仓库并按 Star 排序")
    slug = args.slug or slugify(f"{query}-{limit}")

    today = datetime.date.today().strftime("%Y%m%d")
    outdir = os.path.join(os.path.abspath(args.outdir), f"{today}-{slug}")
    os.makedirs(outdir, exist_ok=True)
    print(f"· 解析: query={query!r} limit={limit} 画幅={width}x{height} 模板={templates} 口径={scope}")
    print(f"· 输出: {outdir}")

    # 2. 抓数据
    data_path = os.path.join(outdir, "_data.json")
    cmd = [sys.executable, os.path.join(SCRIPT_DIR, "fetch_github_data.py"),
           "--query", query, "--limit", str(limit), "--out", data_path,
           "--scope", scope]
    if args.desc_file:
        cmd += ["--desc-file", args.desc_file]
    if args.keep_bundles:
        cmd += ["--keep-all"]
    code, so, se = run(cmd)
    if code != 0 or not os.path.exists(data_path):
        print("抓取失败:", se[-800:], file=sys.stderr)
        sys.exit(1)
    print(so.strip())

    with open(data_path, encoding="utf-8") as f:
        data = json.load(f)
    if not data["items"]:
        print("未取到任何仓库，请调整搜索词。", file=sys.stderr)
        sys.exit(1)

    # 3. 渲染
    produced = []
    for t in templates:
        out_png = os.path.join(outdir, f"{today}-{slug}-模板{t.upper()}-{TPL_NAMES[t]}.png")
        code, so, se = run([sys.executable, os.path.join(SCRIPT_DIR, "render_poster.py"),
                            "--data", data_path, "--template", t, "--out", out_png,
                            "--width", str(width), "--height", str(height),
                            "--title1", t1, "--title2", t2,
                            "--subtitle", f"{limit} 个项目 · 按 Star 实时降序",
                            "--kicker", f"{query} 精选",
                            "--kicker-en", "MOST POPULAR",
                            "--scope", scope_text,
                            "--slug", slug]
                           + ([] if args.no_brand else ["--brand", args.brand]))
        if code != 0:
            print(f"模板 {t} 渲染失败:", se[-400:], file=sys.stderr)
            continue
        print(so.strip())
        produced.append(out_png)

        if args.svg:
            out_svg = out_png[:-4] + ".svg"
            code2, so2, se2 = run([sys.executable, os.path.join(SCRIPT_DIR, "render_poster.py"),
                                   "--data", data_path, "--template", t, "--out", out_svg,
                                   "--width", str(width), "--height", str(height),
                                   "--title1", t1, "--title2", t2,
                                   "--subtitle", f"{limit} 个项目 · 按 Star 实时降序",
                                   "--kicker", f"{query} 精选",
                                   "--kicker-en", "MOST POPULAR",
                                   "--scope", scope_text,
                                   "--slug", slug]
                                  + ([] if args.no_brand else ["--brand", args.brand]))
            if code2 == 0:
                print(so2.strip())
                produced.append(out_svg)

    # 4. 数据快照 + 说明
    snap_path = os.path.join(outdir, f"{today}-{slug}-数据快照.json")
    with open(snap_path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)

    md_path = os.path.join(outdir, f"{today}-{slug}-说明.md")
    lines = [
        f"# {t1}{t2}",
        "",
        f"> 生成时间 {datetime.datetime.now().strftime('%Y-%m-%d %H:%M')} · 数据快照 {data['snapshot_at']}",
        "",
        "| # | 项目 | Star | Forks | 领域 |",
        "|---|---|---|---|---|",
    ]
    for it in data["items"]:
        lines.append(f"| {it['rank']:02d} | `{it['repo']}` | {it['stars']:,} | {it['forks']:,} | {it.get('tag','')} |")
    lines += [
        "",
        "**数据来源**：GitHub GraphQL API，实时抓取。",
        "**口径**：按仓库 Star 降序取前 N；默认排除技能合集 / 框架库与纯应用仓库。",
        "",
        "## 模板",
        "",
    ]
    for t in templates:
        lines.append(f"- 模板 {t.upper()}（{TPL_NAMES[t]}）")
    with open(md_path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))

    try:
        os.remove(data_path)
    except OSError:
        pass

    print("\n✓ 完成")
    for p in produced:
        print("  " + p)
    print("  " + snap_path)
    print("  " + md_path)


if __name__ == "__main__":
    main()

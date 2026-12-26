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
    """生成目录/文件名用的 slug。

    搜索词常含 GraphQL 语法符号（如 `(library OR framework) language:Python`），
    需要压成可读短名，否则目录名会变成 `20261225-libraryORframeworkORtool` 这种噪音。
    """
    # 先去掉 GraphQL 查询语法残留
    s = re.sub(r"\b(language|topic|stars|forks|in|org|user)\s*:[^\s]+", " ", s)
    s = re.sub(r"[()\"'`:]", " ", s)
    s = re.sub(r"\b(OR|AND|NOT)\b", " ", s, flags=re.I)
    s = re.sub(r"[^\w\u4e00-\u9fff\-]+", "-", s.strip())
    s = re.sub(r"-{2,}", "-", s).strip("-")
    s = s[:24].strip("-")
    return s or "github-ranking"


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
    # 库/框架类需求 => library 口径
    lib_markers = ["库", "library", "libraries", "框架", "framework",
                   "包", "package", "sdk", "工具库"]
    if any(m in blob for m in lib_markers):
        return "library"
    # Skill 类需求 => skill 口径
    strict_markers = ["skill", "agent skill", "claude skill", "插件"]
    if any(m in blob for m in strict_markers):
        return "skill"
    return "repo"


def extract_topic_key(query, title1, title2):
    """从搜索词/标题里提取「主题词」，用于生成目录名。

    搜索词常含 GraphQL 语法（`(library OR framework) language:Python stars:>8000`），
    直接拿来做目录名会变成噪音，所以按优先级挑一个能代表主题的词：
      1. 标题里的技术词（用户自己写的，最准）
      2. 搜索词里的非泛用词
      3. 兜底用搜索词清洗后的结果
    """
    GENERIC = {"library", "libraries", "framework", "toolkit", "package",
               "packages", "sdk", "repo", "repositories", "github",
               "the", "most", "popular", "hot", "best", "top"}
    # 中文泛用词（无主题信息）
    CN_GENERIC = {"最火", "最热", "热门", "全球", "上全球", "个", "的", "排名",
                  "排行", "榜单", "精选", "工具", "前", "top"}
    # 1. 标题优先（但排除「最热的」「GitHub 上全球」这类无信息量的词）
    #    中文按单字切分更可靠：「最热的 10 个 Python 库」里 Python 是英文词，
    #    而「最火的」这种要整词排除，所以中英分开处理。
    for src in (title2, title1):
        # 英文/技术词
        for w in re.findall(r"[A-Za-z][A-Za-z0-9+#.\-]{1,20}", src or ""):
            if w.lower() in GENERIC or w in ("GitHub", "github"):
                continue
            return w
        # 中文词：整词匹配泛用词，剩下的取有信息量的
        for w in re.findall(r"[一-鿿]+", src or ""):
            if w in CN_GENERIC:
                continue
            if any(g in w for g in ("最火", "最热", "全球", "排名", "排行", "榜单", "精选")):
                continue
            if len(w) >= 2:
                return w
    # 2. 搜索词：清洗 GraphQL 语法后取技术词
    q = re.sub(r"\b(language|topic|stars|forks|in|org|user)\s*:[^\s]+", " ", query or "")
    q = re.sub(r"[()\"'`:>]", " ", q)
    q = re.sub(r"\b(OR|AND|NOT)\b", " ", q, flags=re.I)
    q = re.sub(r"stars?\s*:\s*\d+", " ", q, flags=re.I)
    words = [w for w in re.split(r"[\s,]+", q) if w]
    for w in words:
        if w.lower() in GENERIC:
            continue
        if re.search(r"[一-鿿]", w):
            return w
    for w in words:
        if w.lower() not in GENERIC and re.match(r"^[A-Za-z][A-Za-z0-9+#.\-]*$", w):
            return w
    return ""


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
    ap.add_argument("--lang", default="Python,Jupyter Notebook,IPython",
                    help="library 口径的主体语言白名单")
    ap.add_argument("--workers", type=int, default=8,
                    help="目录信息补齐的并发数，默认 8")
    ap.add_argument("--domain-skill", default="",
                    help="制作类主题筛选（ppt/poster/video/image/website/document/chart）")
    ap.add_argument("--extra-queries", default="",
                    help="额外搜索查询，用 | 分隔（不能用逗号）")
    ap.add_argument("--must-mention", default="",
                    help="仓库名或描述必须包含的关键词（逗号分隔）")
    ap.add_argument("--no-brand", action="store_true", help="不显示品牌标识")
    ap.add_argument("--activity", action="store_true",
                    help="活跃度模式：按本月社区贡献排序（而非按 Star）")
    ap.add_argument("--hot", action="store_true",
                    help="热度榜模式：按 Star 增速排序（stars ÷ 项目年龄）")
    ap.add_argument("--max-age-days", type=int, default=0,
                    help="热度榜只保留创建于 N 天内的项目（0 = 不限）")
    ap.add_argument("--metric", default="contributors",
                    choices=["contributors", "commits", "merged_prs", "stars",
                             "velocity"],
                    help="活跃度/热度模式的主指标，默认 contributors。"
                         "velocity=Star 增速（热度榜用），stars=累计 Star")
    ap.add_argument("--since", default="", help="活跃度统计起始日期，默认当月 1 日")
    ap.add_argument("--topics", default="", help="活跃度模式的主题列表（逗号分隔）")
    ap.add_argument("--max-pages", type=int, default=25,
                    help="活跃度模式每个仓库最多翻多少页提交（100 条/页）")
    args = ap.parse_args()

    # 1. 解析
    intent = parse_intent.parse(args.text)
    query = args.query or intent["query"]
    limit = args.limit or intent["limit"]
    width = args.width or intent["width"]
    height = args.height or intent["height"]
    tpl = args.template or intent["template"]
    scope = auto_scope(query, args.text) if args.scope == "auto" else args.scope

    # 制作类主题（PPT/海报/视频…）：用 domain-skill 口径
    domain = args.domain_skill or intent.get("domain") or ""
    domain_label = intent.get("domain_label") or ""

    # 主题榜：命中主题表时改用 topic 搜索 + must-mention 过滤
    theme = intent.get("theme") or ""
    must_mention = args.must_mention
    theme_strategy = ""
    if theme and not args.query and not args.must_mention:
        query = intent["theme_topic"]
        must_mention = intent["theme_must_mention"]
        scope = "repo"
        theme_label = intent["theme_label"]
        theme_strategy = intent.get("strategy", "topic")
    else:
        theme_label = ""

    domain_skill_only = intent.get("domain_skill_only", True)
    if domain and not args.query:
        # 制作类主题的默认检索角度（用 | 分隔，不能用逗号：
        # GitHub 搜索语法里 in:name,description 本身含逗号）
        query = args.query or {
            "ppt": "ppt skill in:name,description",
        }.get(domain, f"{domain} skill in:name,description")
        if not args.extra_queries:
            # 每个领域的检索角度（用 | 分隔）
            DOMAIN_QUERIES = {
                "ppt": "ppt skill in:name,description"
                       "|slides skill in:name,description"
                       "|pptx skill in:name,description"
                       "|presentation skill in:name,description"
                       "|slide deck agent stars:>20",
                "poster": "poster skill in:name,description"
                          "|海报 skill in:name,description"
                          "|flyer skill in:name,description",
                "video": "video skill in:name,description"
                         "|视频 skill in:name,description",
                "image": "image skill in:name,description"
                         "|图片 skill in:name,description",
                "website": "website skill in:name,description"
                           "|网页 skill in:name,description",
                "document": "document skill in:name,description"
                            "|docx skill in:name,description",
                "chart": "chart skill in:name,description"
                         "|dataviz skill in:name,description",
                "audio": "audio generation in:name,description"
                         "|text to speech in:name,description"
                         "|voice cloning in:name,description"
                         "|speech synthesis in:name,description"
                         "|audio editing in:name,description"
                         "|podcast production in:name,description"
                         "|music generation in:name,description"
                         "|sound design in:name,description"
                         "|audio transcription in:name,description",
            }
            args.extra_queries = DOMAIN_QUERIES.get(
                domain, f"{domain} skill in:name,description")
        scope = "repo"

    templates = list(TPL_NAMES.keys()) if (args.all_templates or not tpl) else [tpl]
    if args.all_templates:
        templates = list(TPL_NAMES.keys())

    t1, t2 = build_titles(intent, limit)
    if domain_label:
        t1 = "GitHub 上全球"
        # 只是「该领域的开源项目」时不加 Skill 字样
        # （否则标题与目录名都会带上它，且会干扰主题词提取）
        tail = " Skill" if domain_skill_only else " 项目"
        t2 = f"最火的 {limit} 个 {domain_label}{tail}"
    if theme_label:
        # 主题榜用主题名做标题更贴合
        t1 = "GitHub 上全球"
        t2 = f"最火的 {limit} 个 {theme_label} 仓库"
    scope_text = ("仅单一技能独立仓库" if scope == "skill"
                  else (f"既是 {domain_label} 领域又是 Skill 形态的仓库" if domain
                        else ("仓库名或描述直接提及 " + theme_label if theme_label
                              else "实时抓取 GitHub 仓库并按 Star 排序")))
    subtitle_text = f"{limit} 个项目 · 按 Star 实时降序"
    metric_name = "stars"
    if args.hot:
        # --metric 可覆盖（默认 velocity）；其它取值表示「按该指标渲染」，
        # 但取数仍按增速排序（fetch_hot_data 固定这个口径）
        metric_name = args.metric if args.metric != "contributors" else "velocity"
        win_start = args.since or datetime.date.today().replace(day=1).isoformat()
        scope_text = (f"Star 增速（累计 Star ÷ 项目年龄），"
                      f"副指标为 {win_start} 至今的合并 PR 与提交数")
        subtitle_text = f"{limit} 个项目 · 按 Star 增速降序"
        t1 = "本月最热的"
        t2 = f"{limit} 个 AI Agent 工具"
    elif args.activity:
        metric_name = args.metric
        win_start = args.since or datetime.date.today().replace(day=1).isoformat()
        scope_text = (f"{win_start} 至今的独立贡献者数量（已过滤 bot 与自动化提交）"
                      f"，取前 {limit}")
        subtitle_text = f"{limit} 个项目 · 按本月活跃度降序"
        t1 = "本月最活跃的"
        t2 = f"{limit} 个 AI Agent 工具"
    # 目录名用「主题-数量」。优先取标题里的主题词（最贴近用户意图），
    # 其次用搜索词里的技术词。搜索词常含 GraphQL 语法，不能直接当目录名。
    topic_key = extract_topic_key(query, t1, t2)
    slug = args.slug or slugify(f"{topic_key or 'github'}-{limit}")

    today = datetime.date.today().strftime("%Y%m%d")
    outdir = os.path.join(os.path.abspath(args.outdir), f"{today}-{slug}")
    os.makedirs(outdir, exist_ok=True)
    print(f"· 解析: query={query!r} limit={limit} 画幅={width}x{height} 模板={templates} 口径={scope}"
          + (f" 主题={theme}({theme_strategy})" if theme else ""))
    print(f"· 输出: {outdir}")

    # 2. 抓数据
    data_path = os.path.join(outdir, "_data.json")
    if args.hot:
        cmd = [sys.executable, os.path.join(SCRIPT_DIR, "fetch_hot_data.py"),
               "--limit", str(limit), "--out", data_path,
               "--workers", str(args.workers)]
        if args.since:
            cmd += ["--since", args.since]
        if args.topics:
            cmd += ["--topics", args.topics]
        if args.max_age_days:
            cmd += ["--max-age-days", str(args.max_age_days)]
        if args.desc_file:
            cmd += ["--desc-file", args.desc_file]
    elif args.activity:
        cmd = [sys.executable, os.path.join(SCRIPT_DIR, "fetch_activity_data.py"),
               "--limit", str(limit), "--out", data_path,
               "--metric", args.metric, "--workers", str(args.workers),
               "--max-pages", str(args.max_pages)]
        if args.since:
            cmd += ["--since", args.since]
        if args.topics:
            cmd += ["--topics", args.topics]
        if args.desc_file:
            cmd += ["--desc-file", args.desc_file]
    else:
        cmd = [sys.executable, os.path.join(SCRIPT_DIR, "fetch_github_data.py"),
               "--query", query, "--limit", str(limit), "--out", data_path,
               "--scope", scope]
        if scope == "library":
            cmd += ["--lang", args.lang]
        cmd += ["--workers", str(args.workers)]
        if must_mention:
            cmd += ["--must-mention", must_mention]
        if domain:
            # skill_only=True 才要求 Skill 形态；否则只要是该项目领域即可
            if domain_skill_only:
                cmd += ["--domain-skill", domain]
            else:
                cmd += ["--domain-only", domain]
        if args.extra_queries:
            cmd += ["--extra-queries", args.extra_queries]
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
                            "--subtitle", subtitle_text,
                            "--kicker", f"{theme_label or query} 精选",
                            "--kicker-en", ("MOST ACTIVE" if args.activity
                                           else "MOST HOT" if args.hot
                                           else "MOST POPULAR"),
                            "--scope", scope_text,
                            "--metric", metric_name,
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
                                   "--subtitle", subtitle_text,
                                   "--kicker", f"{theme_label or query} 精选",
                                   "--kicker-en", ("MOST ACTIVE" if args.activity
                                           else "MOST HOT" if args.hot
                                           else "MOST POPULAR"),
                                   "--scope", scope_text,
                                   "--metric", metric_name,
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
    if args.hot:
        win = data.get("window_start", "")
        lines = [
            f"# {t1}{t2}",
            "",
            f"> 生成时间 {datetime.datetime.now().strftime('%Y-%m-%d %H:%M')} · 数据快照 {data['snapshot_at']}",
            "",
            "| # | 项目 | Star增速 | 累计 Star | 项目年龄 | 本月合并PR | 本月提交 | 领域 |",
            "|---|---|---|---|---|---|---|---|",
        ]
        for it in data["items"]:
            lines.append(
                f"| {it['rank']:02d} | `{it['repo']}` | {it.get('velocity',0):,.1f}/天 "
                f"| {it['stars']:,} | {it.get('age_days',0):,} 天 "
                f"| {it.get('merged_prs',0):,} | {it.get('commits_dec',0):,} "
                f"| {it.get('tag','')} |")
        lines += [
            "",
            "**数据来源**：GitHub GraphQL + Search API，实时抓取。",
            f"**统计窗口**：{win} 至今（当月）。",
            "**主指标**：Star 增速 = 累计 Star ÷ 项目年龄（天）。",
            "",
            "> 说明：GitHub 不提供 Star 增长历史，增速用「累计 Star ÷ 存续天数」近似。",
            "> 该算法对老项目系统性有利，因此副指标同时给出本月合并 PR 与提交数，",
            "> 用于区分「老牌高星」与「本月新爆」两类项目的真实参与度。",
            "",
            "## 模板",
            "",
        ]
    elif args.activity:
        win = data.get("window_start", "")
        lines = [
            f"# {t1}{t2}",
            "",
            f"> 生成时间 {datetime.datetime.now().strftime('%Y-%m-%d %H:%M')} · 数据快照 {data['snapshot_at']}",
            "",
            "| # | 项目 | 本月贡献者 | 本月提交 | 本月合并PR | Star | Forks | 领域 |",
            "|---|---|---|---|---|---|---|---|",
        ]
        for it in data["items"]:
            lines.append(
                f"| {it['rank']:02d} | `{it['repo']}` | {it.get('contributors_dec',0):,} | "
                f"{it.get('commits_dec',0):,} | {it.get('merged_prs',0):,} | "
                f"{it['stars']:,} | {it['forks']:,} | {it.get('tag','')} |")
        lines += [
            "",
            "**数据来源**：GitHub GraphQL API，实时抓取。",
            f"**统计窗口**：{win} 至今（当月）。",
            "**主指标**：本月独立人类贡献者数 —— 已按登录名过滤 bot 与自动化提交，"
            "并排除教程/清单/合集类仓库。",
            "",
            "> 说明：GitHub 不提供 Star 增长历史，因此「活跃」用社区贡献行为衡量，"
            "而非热度增长。",
            "",
            "## 模板",
            "",
        ]
    else:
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

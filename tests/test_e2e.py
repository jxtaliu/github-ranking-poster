# -*- coding: utf-8 -*-
"""端到端测试：解析 → 抓取 → 渲染 → 交付。

不依赖 pytest，纯标准库，可直接 `python tests/test_e2e.py` 运行。
CI 里用它做冒烟测试：确保脚本没有语法错误、逻辑没退化、产物能真正生成。

用法：
  python tests/test_e2e.py              # 完整测试（含联网抓取）
  python tests/test_e2e.py --offline    # 跳过联网部分
"""
import json
import os
import re
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS = os.path.join(ROOT, "scripts")
sys.path.insert(0, SCRIPTS)

PASS, FAIL = "\033[92mPASS\033[0m", "\033[91mFAIL\033[0m"
_results = []


def check(name, cond, detail=""):
    _results.append((name, bool(cond), detail))
    mark = PASS if cond else FAIL
    print(f"  [{mark}] {name}" + (f"  — {detail}" if detail and not cond else ""))
    return cond


def run(cmd, timeout=600):
    """执行子进程并返回 CompletedProcess。"""
    return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)



def test_modules_importable():
    print("\n[1] 模块可导入")
    for m in ("parse_intent", "fetch_github_data", "render_poster", "make_poster"):
        r = run([sys.executable, "-c",
                 f"import sys; sys.path.insert(0, {SCRIPTS!r}); import {m}"], timeout=120)
        check(f"import {m}", r.returncode == 0, r.stderr[-300:])


def test_parse_intent():
    print("\n[2] 自然语言解析")
    from parse_intent import parse

    cases = [
        ("做一张 GitHub 上最火的十个 Skill 的图", "Skill", 10, None),
        ("来 15 个最火的 AI 工具榜单，用卡片风格", "AI 工具", 15, "c"),
        ("生成一个深色风格的 Python 库排行榜，横向的", "Python 库", 10, "a"),
        ("做个最火的 AI Agent 框架 top 12", "AI Agent 框架", 12, None),
        ("画一下最受欢迎的 python 机器学习库 top8", "python 机器学习库", 8, None),
    ]
    for text, want_q, want_n, want_t in cases:
        r = parse(text)
        check(f"query: {text[:20]}", r["query"] == want_q,
              f"得到 {r['query']!r}，期望 {want_q!r}")
        check(f"limit: {text[:20]}", r["limit"] == want_n,
              f"得到 {r['limit']}，期望 {want_n}")
        if want_t:
            check(f"template: {text[:20]}", r["template"] == want_t,
                  f"得到 {r['template']!r}，期望 {want_t!r}")


def test_auto_scope():
    print("\n[3] 口径自动判断")
    from make_poster import auto_scope

    cases = [
        ("做一张 GitHub 上最火的十个python库 的图", "library"),
        ("最火的十个 Skill", "skill"),
        ("最火的 AI Agent 框架", "library"),
        ("随便什么热门项目", "repo"),
    ]
    for text, want in cases:
        got = auto_scope(text, text)
        check(f"scope: {text[:20]}", got == want, f"得到 {got!r}，期望 {want!r}")


def test_theme_detect():
    print("\n[4b] 主题榜识别")
    from parse_intent import parse, THEME_REGISTRY

    # 应识别为主题榜
    theme_cases = [
        ("抓取 claude 相关的10个热门仓库", "claude"),
        ("openai 相关的仓库", "openai"),
        ("最火的 rust 项目", "rust"),
        ("react 生态的库", "react"),
        ("langchain 相关的项目", "langchain"),
        ("最火的 MCP 服务器 top 10", "mcp"),
        ("tailwind 相关的项目", "tailwind"),
        ("fastapi 相关项目", "fastapi"),
        ("提示词工程相关的仓库", "prompt"),
        ("大模型相关的项目", "llm"),
        ("智能体生态的工具", "agents"),
        ("最火的容器项目", "docker"),
        ("最火的 remix 项目", "remix"),
        ("electron 相关的仓库", "electron"),
    ]
    for text, want in theme_cases:
        r = parse(text)
        check(f"主题: {text[:18]}", r["theme"] == want,
              f"得到 {r['theme']!r}，期望 {want!r}")

    # 不应走主题榜
    not_theme = [
        "最火的 Python 库",              # 走 library 口径
        "生成一个深色风格的 Python 库排行榜，横向的",
        "做一张 GitHub 上最火的十个 Skill 的图",  # 走 skill 口径
        "来 15 个最火的 AI 工具榜单，用卡片风格",
        "最火的 cursor 项目 top 15",      # 闭源产品，故意不收录
        "最火的 vscode 插件",
    ]
    for text in not_theme:
        r = parse(text)
        check(f"非主题: {text[:18]}", r["theme"] == "",
              f"误判为 {r['theme']!r}")

    # 主题表完整性
    check("主题表非空", len(THEME_REGISTRY) >= 20, f"只有 {len(THEME_REGISTRY)} 个")
    for k, v in THEME_REGISTRY.items():
        if len(v) != 4:
            check(f"主题 {k} 结构完整", False, f"元组长度 {len(v)}")
            break
    else:
        check("主题表结构完整", True)


def test_domain_skill():
    print("\n[4c] 制作类主题识别与判定")
    from parse_intent import parse
    from fetch_github_data import is_domain_skill, domain_skill_prefilter

    # 识别
    domain_cases = [
        ("10个最火的PPT制作Skill", "ppt"),
        ("最好的海报 Skill", "poster"),
        ("最火的视频制作技能", "video"),
        ("最活的网页制作 Skill", "website"),
        ("最火的10大制作音频项目", "audio"),
    ]
    for text, want in domain_cases:
        r = parse(text)
        check(f"domain: {text[:18]}", r["domain"] == want,
              f"得到 {r['domain']!r}，期望 {want!r}")

    # 不该误判
    for text in ("最火的 Python 库", "做一张最火的 Skill 图", "最火的 rust 项目"):
        r = parse(text)
        check(f"非 domain: {text[:18]}", r["domain"] == "",
              f"误判为 {r['domain']!r}")

    # 判定逻辑
    def repo(**kw):
        base = dict(full_name="o/r", name="r", description="", topics=[],
                    is_fork=False, is_archived=False, _has_skill_md=False,
                    _skills_count=0, _agents_count=0, _root_entries=[])
        base.update(kw)
        return base

    ok, _ = is_domain_skill(
        repo(name="guizang-ppt-skill", description="AI-agent Skill for slides",
             _has_skill_md=True), "ppt")
    check("domain: 含 SKILL.md 的 ppt 仓库 => 保留", ok)

    # 大模型工具严格口径
    from fetch_github_data import is_llm_tool
    ok, _ = is_llm_tool(repo(name="ollama", description="run Llama locally"))
    check("llm-tools: ollama => 保留", ok)
    ok, why = is_llm_tool(repo(name="ComfyUI", description="diffusion model GUI"))
    check("llm-tools: ComfyUI(图像) => 排除", not ok, why)
    ok, why = is_llm_tool(repo(name="JavaGuide", description="Java 面试题"))
    check("llm-tools: Java 教程 => 排除", not ok, why)
    ok, why = is_llm_tool(repo(name="MRNote", description="Notion alternative",
                               topics=["mcp", "office-suite", "app"]))
    check("llm-tools: 仅 mcp 协议的办公套件 => 排除", not ok, why)
    ok, _ = is_llm_tool(repo(name="opencode", description="The open source coding agent"))
    check("llm-tools: opencode => 保留", ok)

    # domain-only 口径：只要沾领域，不要求 Skill 形态
    from fetch_github_data import is_domain_only
    ok, _ = is_domain_only(
        repo(name="VoiceStudio", description="open-source local AI voice studio"), "audio")
    check("domain-only: 音频工作室 => 保留", ok)
    ok, why = is_domain_only(
        repo(name="diffusers", description="diffusion models for image and audio",
             topics=["image-generation", "text2image"]), "audio")
    check("domain-only: 图像领域只是顺带提音频 => 排除", not ok, why)
    ok, why = is_domain_only(
        repo(name="video-shotcraft", description="AI video skill with sound design",
             topics=["ai-video", "motion-design"]), "audio")
    check("domain-only: 视频项目顺带提 sound => 排除", not ok, why)
    ok, why = is_domain_skill(
        repo(name="genoffice",
             description="AI Office suite: Docs, Sheets, Slides, PDF, Markdown editors",
             _has_skill_md=True), "ppt")
    check("domain: 仅列举格式的 Office 套件 => 排除", not ok, why)
    ok, why = is_domain_skill(
        repo(name="frontend-slides",
             description="Create beautiful slides on the web using a coding agent's frontend skills",
             _has_skill_md=True), "ppt")
    check("domain: frontend-slides => 保留", ok, why)
    # 描述里没有 skill 语义、也没有生成语义 => 不该收
    ok, why = is_domain_skill(
        repo(name="random-tool", description="a generic utility library",
             _has_skill_md=True), "ppt")
    check("domain: 无关仓库 => 排除", not ok, why)


def test_slug():
    print("\n[4] 目录名生成")
    from make_poster import slugify, extract_topic_key

    q = "(library OR framework OR toolkit OR package) language:Python stars:>8000"
    key = extract_topic_key(q, "GitHub 上全球", "最火的 10 个 Python 库")
    slug = slugify(f"{key}-10")
    check("slug 不含 GraphQL 语法", "OR" not in slug and "(" not in slug, slug)
    check("slug 含主题词", "python" in slug.lower(), slug)
    check("slug 保留中文", "库" in slugify("python库-10"), slugify("python库-10"))


def test_classify():
    print("\n[5] 口径判定逻辑")
    from fetch_github_data import classify

    def repo(**kw):
        base = dict(full_name="o/r", name="r", description="", topics=[], language="Python",
                    is_fork=False, is_archived=False, _has_skill_md=False,
                    _skills_count=0, _agents_count=0, _root_entries=[])
        base.update(kw)
        return base

    ok, _ = classify(repo(_skills_count=19), "skill")
    check("skill: 19 个子技能 => 合集", not ok)
    ok, _ = classify(repo(_skills_count=2), "skill")
    check("skill: 2 个子技能 => 单一技能包", ok)
    ok, _ = classify(repo(_has_skill_md=True), "skill")
    check("skill: 含 SKILL.md => 保留", ok)
    ok, _ = classify(repo(topics=["awesome-list"]), "skill")
    check("skill: awesome-list => 排除", not ok)

    ok, why = classify(repo(language="C++"), "library")
    check("library: C++ => 排除", not ok, why)
    ok, _ = classify(repo(_has_pkg=True), "library")
    check("library: 有打包文件 => 保留", ok)
    ok, _ = classify(repo(name="awesome-python", topics=["awesome"]), "library")
    check("library: awesome-python => 排除", not ok)
    ok, _ = classify(repo(description="A tutorial for learning Python"), "library")
    check("library: tutorial 描述 => 排除", not ok)
    ok, why = classify(repo(name="fastapi", _has_pkg=True,
                            topics=["python", "tutorial", "learning"]), "library")
    check("library: fastapi(topics 含 tutorial) => 保留", ok, why)

    ok, _ = classify(repo(_skills_count=19), "repo")
    check("repo: 合集也保留", ok)

    # 主题关键词过滤（只看名称与描述，不看 topics）
    ok, why = classify(repo(name="claude-mem", description="memory layer"), "repo",
                        must_mention=["claude", "anthropic"])
    check("must-mention: 命中 claude => 保留", ok, why)
    ok, why = classify(repo(name="dify", description="Build Agentic workflows",
                             topics=["claude"]), "repo",
                       must_mention=["claude", "anthropic"])
    check("must-mention: 仅 topics 含 claude => 排除", not ok, why)
    ok, _ = classify(repo(name="x", description="no keyword"), "repo",
                     must_mention=["claude"])
    check("must-mention: 无关键词 => 排除", not ok)


def test_tag_guess():
    print("\n[6] 自动分类")
    from fetch_github_data import guess_tag, guess_lib_tag, guess_agent_tag

    check("库分类: django => Web 框架",
          guess_lib_tag(dict(name="django", description="The Web framework",
                             topics=[])) == "Web 框架")
    check("库分类: pandas => 数据处理",
          guess_lib_tag(dict(name="pandas", description="data analysis",
                             topics=[])) == "数据处理")
    check("通用分类: humanizer => 写作",
          guess_tag(dict(name="humanizer", description="removes AI writing",
                         topics=[])) == "写作")
    check("Agent 分类: claude-mem => 上下文/记忆",
          guess_agent_tag(dict(name="claude-mem",
                               description="Persistent Context Across Sessions",
                               topics=[])) == "上下文 / 记忆")
    check("Agent 分类: OmniRoute => 模型网关/代理",
          guess_agent_tag(dict(name="OmniRoute", description="541 providers",
                               topics=[])) == "模型网关 / 代理")
    check("Agent 分类: system prompts => 提示词/逆向",
          guess_agent_tag(dict(name="system_prompts_leaks",
                               description="Leaked system prompts", topics=[]))
          == "提示词 / 逆向")

    # —— 打标引擎回归：分词 + 词边界，旧版子串匹配会误判 ——
    check("子串误伤: archive 不再判成「安全」",
          guess_tag(dict(name="demo", description="Keeps a local archive of prompts",
                         topics=[])) != "安全")
    check("子串误伤: docker 不再判成「写作」",
          guess_tag(dict(name="demo", description="A docker compose stack",
                         topics=[])) != "写作")
    check("子串误伤: build 不再判成「设计」",
          guess_tag(dict(name="demo", description="A tool to build things fast",
                         topics=[])) != "设计")
    check("子串误伤: rapid 不再判成「工具」",
          guess_tag(dict(name="demo", description="A rapid prototype kit",
                         topics=[])) != "工具")
    check("子串误伤: robot 不再判成「工具」",
          guess_tag(dict(name="demo", description="A robot simulation sandbox",
                         topics=[])) != "工具")
    check("子串误伤: client 不再判成「工具」",
          guess_tag(dict(name="demo", description="A graphql client library",
                         topics=[])) != "工具")
    check("子串误伤: notebook 不再判成「写作」",
          guess_tag(dict(name="demo", description="A jupyter notebook for data",
                         topics=[])) != "写作")
    check("PPT 技能 => 幻灯片",
          guess_tag(dict(name="ppt-master",
                         description="AI turns documents into native PowerPoint decks",
                         topics=[])) == "幻灯片")
    check("PPT 技能 => 幻灯片（slides）",
          guess_tag(dict(name="frontend-slides",
                         description="Create beautiful slides on the web",
                         topics=[])) == "幻灯片")
    check("推理引擎 => 推理部署",
          guess_tag(dict(name="vllm", description="memory-efficient inference engine",
                         topics=[])) == "推理部署")
    check("微调工具 => 模型训练",
          guess_tag(dict(name="LlamaFactory", description="Efficient Fine-Tuning of LLMs",
                         topics=[])) == "模型训练")
    check("深度学习框架 => 深度学习",
          guess_tag(dict(name="pytorch", description="dynamic neural networks in Python",
                         topics=[])) == "深度学习")
    check("爬虫库 => 爬虫 / 抓取",
          guess_tag(dict(name="crawl4ai", description="Web scraping and extraction",
                         topics=[])) == "爬虫 / 抓取")


def test_logo_asset():
    print("\n[7] 品牌标识素材")
    p = os.path.join(ROOT, "assets", "logo.svg")
    if not check("logo.svg 存在", os.path.exists(p)):
        return
    s = open(p, encoding="utf-8").read()
    m = re.search(r'<g fill="currentColor">(.*?)</g>', s, re.S)
    if check("含 currentColor 分组", m is not None):
        n = len(re.findall(r"<path[^>]*/>", m.group(1)))
        check("含 path 图形", n >= 4, f"只有 {n} 个 path")


def test_render_offline():
    print("\n[8] 渲染（离线，构造数据）")
    items = [{
        "rank": i + 1, "repo": f"owner/pkg{i}", "name": f"pkg{i}", "owner": "owner",
        "stars": 100000 - i * 5000, "forks": 1000 - i * 50, "license": "MIT",
        "lang": "Python", "desc_en": f"English description for pkg{i}",
        "desc": f"中文说明 {i}", "tag": ["Web 框架", "AI / LLM", "数据处理"][i % 3],
        "home": "", "created": "2026-01-01", "topics": ["python"],
    } for i in range(10)]
    data = {"snapshot_at": "2026-01-01 00:00", "query": "test",
            "scope": "library", "items": items}

    with tempfile.TemporaryDirectory() as td:
        dp = os.path.join(td, "d.json")
        with open(dp, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False)

        for t in ("a", "b", "c"):
            png = os.path.join(td, f"t{t}.png")
            r = run([sys.executable, os.path.join(SCRIPTS, "render_poster.py"),
                     "--data", dp, "--template", t, "--out", png,
                     "--title1", "GitHub 上全球", "--title2", "最火的 10 个示例",
                     "--subtitle", "10 个项目 · 按 Star 降序",
                     "--kicker", "示例精选"], timeout=180)
            if not check(f"模板 {t} 渲染 PNG",
                         r.returncode == 0 and os.path.exists(png), r.stderr[-300:]):
                continue
            size = os.path.getsize(png)
            check(f"模板 {t} PNG 非空", size > 20000, f"{size} bytes")

            svg = os.path.join(td, f"t{t}.svg")
            r2 = run([sys.executable, os.path.join(SCRIPTS, "render_poster.py"),
                      "--data", dp, "--template", t, "--out", svg,
                      "--title1", "GitHub 上全球", "--title2", "最火的 10 个示例",
                      "--subtitle", "10 个项目 · 按 Star 降序",
                      "--kicker", "示例精选"], timeout=180)
            check(f"模板 {t} 渲染 SVG",
                  r2.returncode == 0 and os.path.exists(svg), r2.stderr[-300:])
            if os.path.exists(svg):
                s = open(svg, encoding="utf-8").read()
                check(f"模板 {t} SVG 含品牌标识", "大象" in s)
                check(f"模板 {t} SVG 含全部条目",
                      all(f"pkg{i}" in s for i in range(10)))


def test_live_fetch():
    print("\n[9] 实时抓取（联网）")
    with tempfile.TemporaryDirectory() as td:
        out = os.path.join(td, "live.json")
        r = run([sys.executable, os.path.join(SCRIPTS, "fetch_github_data.py"),
                 "--query", "agent skill", "--limit", "5", "--scope", "skill",
                 "--out", out], timeout=600)
        if not check("抓取命令成功", r.returncode == 0, r.stderr[-400:]):
            return
        if not check("产出数据文件", os.path.exists(out)):
            return
        d = json.load(open(out, encoding="utf-8"))
        check("抓到 >=5 个仓库", len(d["items"]) >= 5, f"只有 {len(d['items'])} 个")
        check("含快照时刻", bool(d.get("snapshot_at")))
        stars = [i["stars"] for i in d["items"]]
        check("按 Star 降序", stars == sorted(stars, reverse=True), str(stars))
        check("排除技能合集",
              not any(i["repo"] in ("anthropics/skills", "obra/superpowers")
                      for i in d["items"]))


def main():
    offline = "--offline" in sys.argv
    print("=" * 62)
    print("github-ranking-poster 端到端测试")
    print("=" * 62)

    test_modules_importable()
    test_parse_intent()
    test_auto_scope()
    test_theme_detect()
    test_domain_skill()
    test_slug()
    test_classify()
    test_tag_guess()
    test_logo_asset()
    test_render_offline()
    if not offline:
        test_live_fetch()

    total = len(_results)
    failed = [n for n, ok, _ in _results if not ok]
    print("\n" + "=" * 62)
    if failed:
        print(f"{FAIL} {total - len(failed)}/{total} 通过，{len(failed)} 项失败：")
        for n in failed:
            print(f"    - {n}")
        print("=" * 62)
        sys.exit(1)
    print(f"{PASS} 全部 {total} 项测试通过")
    print("=" * 62)
    sys.exit(0)


if __name__ == "__main__":
    main()

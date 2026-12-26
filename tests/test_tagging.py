# -*- coding: utf-8 -*-
"""分类标签回归测试：确保打标引擎不再被相邻词误伤。

背景：旧实现用 `key in blob` 做朴素子串匹配，导致
    "cve"   命中 archive   -> PPT 技能被标成「安全」
    "paper" 命中 paperX    -> PPT 技能被标成「研究」
    "doc"   命中 docker    -> 被标成「写作」
    "ui"    命中 build     -> 被标成「设计」
    "api"   命中 rapid     -> 被标成「工具」
    "bot"   命中 robot     -> 被标成「工具」
    "cli"   命中 client    -> 被标成「工具」
    "book"  命中 notebook  -> 被标成「写作」
现在改为分词 + 词边界匹配，这些误判必须消失。

不依赖 pytest，纯标准库：python tests/test_tagging.py
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import fetch_github_data as F  # noqa: E402

PASS, FAIL = "\033[92mPASS\033[0m", "\033[91mFAIL\033[0m"
_results = []


def check(name, cond, detail=""):
    _results.append((name, bool(cond), detail))
    print(f"  [{PASS if cond else FAIL}] {name}" + (f"  — {detail}" if detail and not cond else ""))
    return cond


def repo(name, desc="", topics=None):
    return {"name": name, "description": desc, "topics": topics or []}


def test_no_substring_false_positives():
    print("\n[1] 相邻词不再误伤")
    # archive 里含 "cve"
    check("archive 不再被判成「安全」",
          F.guess_tag(repo("demo", "Keeps a local archive of prompts")) != "安全",
          F.guess_tag(repo("demo", "Keeps a local archive of prompts")))
    # docker 里含 "doc"
    check("docker 不再被判成「写作」",
          F.guess_tag(repo("demo", "A docker compose stack")) != "写作",
          F.guess_tag(repo("demo", "A docker compose stack")))
    # build / guide 里含 "ui"
    check("build 不再被判成「设计」",
          F.guess_tag(repo("demo", "A tool to build things fast")) != "设计",
          F.guess_tag(repo("demo", "A tool to build things fast")))
    # rapid 里含 "api"
    check("rapid 不再被判成「工具」",
          F.guess_tag(repo("demo", "A rapid prototype kit")) != "工具",
          F.guess_tag(repo("demo", "A rapid prototype kit")))
    # robot 里含 "bot"
    check("robot 不再被判成「工具」",
          F.guess_tag(repo("demo", "A robot simulation sandbox")) != "工具",
          F.guess_tag(repo("demo", "A robot simulation sandbox")))
    # client 里含 "cli"
    check("client 不再被判成「工具」",
          F.guess_tag(repo("demo", "A graphql client library")) != "工具",
          F.guess_tag(repo("demo", "A graphql client library")))
    # notebook 里含 "book"
    check("notebook 不再被判成「写作」",
          F.guess_tag(repo("demo", "A jupyter notebook for data")) != "写作",
          F.guess_tag(repo("demo", "A jupyter notebook for data")))


def test_ppt_skills():
    print("\n[2] PPT 技能分类正确")
    cases = [
        (repo("ppt-master", "AI turns documents or topics into native PowerPoint decks"), "幻灯片"),
        (repo("frontend-slides", "Create beautiful slides on the web using a coding agent"), "幻灯片"),
        (repo("dashi-ppt-skill", "generates browser-editable presentations from markdown"), "幻灯片"),
        (repo("codex-ppt-skill", "GPT-Image-2 PPT Generator Skill"), "幻灯片"),
        (repo("html-ppt-skill", "HTML PPT Studio, 24 themes"), "幻灯片"),
        (repo("image-to-editable-ppt-skill", "convert slide images into editable PPTX"), "幻灯片"),
    ]
    for r, want in cases:
        got = F.guess_tag(r)
        check(f"{r['name']} -> {want}", got == want, f"实际 {got}")


def test_ai_ecosystem_tags():
    print("\n[3] AI 生态分类正确")
    cases = [
        (repo("vllm", "A high-throughput and memory-efficient inference engine"), "推理部署"),
        (repo("ollama", "Run Llama and other large models locally"), "推理部署"),
        (repo("unsloth", "Run and train LLMs locally, faster"), "模型训练"),
        (repo("LlamaFactory", "Unified Efficient Fine-Tuning of 100+ LLMs"), "模型训练"),
        (repo("pytorch", "Tensors and dynamic neural networks in Python"), "深度学习"),
        (repo("crawl4ai", "Web scraping and extraction for LLMs"), "爬虫 / 抓取"),
        (repo("mem0", "The memory layer for AI agents"), "知识图谱"),
    ]
    for r, want in cases:
        got = F.guess_tag(r)
        check(f"{r['name']} -> {want}", got == want, f"实际 {got}")


def test_lib_tags():
    print("\n[4] 库榜单分类（多词关键词）")
    cases = [
        (repo("fastapi", "A web framework for APIs"), "Web 框架"),
        (repo("pandas", "Data analysis with dataframes"), "数据处理"),
        (repo("pytest", "A testing framework with fixtures"), "测试 / 质量"),
    ]
    for r, want in cases:
        got = F.guess_lib_tag(r)
        check(f"{r['name']} -> {want}", got == want, f"实际 {got}")


def test_engine_helpers():
    print("\n[5] 匹配引擎基础行为")
    check("整词匹配 ui == ui", F._match_key("ui", ["ui"], "ui") is True)
    check("build 不含 ui", F._match_key("ui", ["build"], "build") is False)
    check("前缀匹配 writ->writing", F._match_key("writ", ["writing"], "writing") is True)
    check("包含匹配 vulnerab->vulnerabilities",
          F._match_key("vulnerab", ["vulnerabilities"], "vulnerabilities") is True)
    check("多词关键词需全部命中",
          F._match_key("web framework", ["web", "framework"], "web framework") is True)
    check("多词关键词缺一不可",
          F._match_key("web framework", ["web"], "web") is False)


def run_checks(check):
    """把全部断言跑一遍，check(name, cond, detail) 由调用方提供。

    这样 tests/test_e2e.py 可以直接复用本文件的用例，
    CI 跑 e2e 时就顺带覆盖了打标回归。
    """
    def section(title):
        print(f"\n{title}")

    section("[1] 相邻词不再误伤")
    for name, desc, want_not in [
        ("archive", "Keeps a local archive of prompts", "安全"),
        ("docker", "A docker compose stack", "写作"),
        ("build", "A tool to build things fast", "设计"),
        ("rapid", "A rapid prototype kit", "工具"),
        ("robot", "A robot simulation sandbox", "工具"),
        ("client", "A graphql client library", "工具"),
        ("notebook", "A jupyter notebook for data", "写作"),
    ]:
        got = F.guess_tag(repo("demo", desc))
        check(f"{name} 不再被判成「{want_not}」", got != want_not, f"实际 {got}")

    section("[2] PPT 技能分类正确")
    for r, want in [
        (repo("ppt-master", "AI turns documents or topics into native PowerPoint decks"), "幻灯片"),
        (repo("frontend-slides", "Create beautiful slides on the web using a coding agent"), "幻灯片"),
        (repo("dashi-ppt-skill", "generates browser-editable presentations from markdown"), "幻灯片"),
        (repo("codex-ppt-skill", "GPT-Image-2 PPT Generator Skill"), "幻灯片"),
        (repo("html-ppt-skill", "HTML PPT Studio, 24 themes"), "幻灯片"),
        (repo("image-to-editable-ppt-skill", "convert slide images into editable PPTX"), "幻灯片"),
    ]:
        got = F.guess_tag(r)
        check(f"{r['name']} -> {want}", got == want, f"实际 {got}")

    section("[3] AI 生态分类正确")
    for r, want in [
        (repo("vllm", "A high-throughput and memory-efficient inference engine"), "推理部署"),
        (repo("ollama", "Run Llama and other large models locally"), "推理部署"),
        (repo("unsloth", "Run and train LLMs locally, faster"), "模型训练"),
        (repo("LlamaFactory", "Unified Efficient Fine-Tuning of 100+ LLMs"), "模型训练"),
        (repo("pytorch", "Tensors and dynamic neural networks in Python"), "深度学习"),
        (repo("crawl4ai", "Web scraping and extraction for LLMs"), "爬虫 / 抓取"),
        (repo("mem0", "The memory layer for AI agents"), "知识图谱"),
    ]:
        got = F.guess_tag(r)
        check(f"{r['name']} -> {want}", got == want, f"实际 {got}")

    section("[4] 库榜单分类（多词关键词）")
    for r, want in [
        (repo("fastapi", "A web framework for APIs"), "Web 框架"),
        (repo("pandas", "Data analysis with dataframes"), "数据处理"),
        (repo("pytest", "A testing framework with fixtures"), "测试 / 质量"),
    ]:
        got = F.guess_lib_tag(r)
        check(f"{r['name']} -> {want}", got == want, f"实际 {got}")

    section("[5] 匹配引擎基础行为")
    check("整词匹配 ui == ui", F._match_key("ui", ["ui"], "ui") is True)
    check("build 不含 ui", F._match_key("ui", ["build"], "build") is False)
    check("前缀匹配 writ->writing", F._match_key("writ", ["writing"], "writing") is True)
    check("包含匹配 vulnerab->vulnerabilities",
          F._match_key("vulnerab", ["vulnerabilities"], "vulnerabilities") is True)
    check("多词关键词需全部命中",
          F._match_key("web framework", ["web", "framework"], "web framework") is True)
    check("多词关键词缺一不可",
          F._match_key("web framework", ["web"], "web") is False)


def main():
    print("分类标签回归测试")
    test_no_substring_false_positives()
    test_ppt_skills()
    test_ai_ecosystem_tags()
    test_lib_tags()
    test_engine_helpers()
    failed = [r for r in _results if not r[1]]
    print(f"\n{'=' * 46}\n通过 {len(_results) - len(failed)}/{len(_results)}")
    if failed:
        for name, _, detail in failed:
            print(f"  ✗ {name}  {detail}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())

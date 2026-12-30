# -*- coding: utf-8 -*-
"""make_cards_data.py 的回归测试（离线：不联网，喂构造数据）。"""
import json
import os
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS = os.path.join(ROOT, "scripts")
sys.path.insert(0, SCRIPTS)

PASS, FAIL = "\033[92mPASS\033[0m", "\033[91mFAIL\033[0m"
_results = []


def check(name, cond, detail=""):
    _results.append((name, bool(cond), detail))
    print(f"  [{PASS if cond else FAIL}] {name}" + (f"  — {detail}" if detail and not cond else ""))
    return cond


SNAPSHOT = {
    "snapshot_at": "2026-12-30 12:23",
    "items": [
        {"rank": 1, "repo": "garrytan/gstack", "name": "gstack", "owner": "garrytan",
         "stars": 146444, "forks": 63401, "license": "MIT", "pushed": "2026-12-29",
         "desc_en": "Ship agent-written code you can trust",
         "topics": ["agent-skills", "code-review", "claude-code"], "merged_prs": 664},
        {"rank": 2, "repo": "someone/demo", "name": "demo", "owner": "someone",
         "stars": 1200, "forks": 30, "license": "Apache-2.0", "pushed": "2026-12-28",
         "desc_en": "A demo tool", "topics": ["cli", "rust"], "merged_prs": 12},
    ],
}


def test_import():
    print("\n[1] 模块可导入")
    try:
        import make_cards_data  # noqa: F401
        check("import make_cards_data", True)
        return True
    except Exception as e:
        check("import make_cards_data", False, str(e)[:200])
        return False


def test_build():
    print("\n[2] 生成骨架")
    import make_cards_data as M
    cards = M.build(SNAPSHOT, token=None, probe=False, fetch_install=False, workers=1)
    check("卡片数量", len(cards) == 2, str(len(cards)))
    c = cards[0]
    check("编号", c["rank"] == 1)
    check("owner/name", c["owner"] == "garrytan" and c["name"] == "gstack")
    check("标题", c["title"] == "gstack")
    check("形态有值", bool(c["form"]), c["form"])
    check("数据条 4 项", len(c["stats"]) == 4, str(c["stats"]))
    check("数据条含 STAR", c["stats"][0]["k"] == "STAR" and c["stats"][0]["v"] == "146,444")
    check("数据条含许可证", any(s["k"] == "许可证" for s in c["stats"]))
    check("数据条含最后更新", any(s["k"] == "最后更新" for s in c["stats"]))
    check("关键词已去噪", "claude-code" not in c["keywords"] and "agent-skills" not in c["keywords"],
          str(c["keywords"]))
    check("关键词有内容", len(c["keywords"]) == 3, str(c["keywords"]))
    check("待补标记存在", c["positioning"].startswith(M.TODO))
    check("能力 3 条待补", len(c["capabilities"]) == 3 and
          all(x["t"].startswith(M.TODO) for x in c["capabilities"]))
    check("适合/不适合各 2 条", len(c["fit_for"]) == 2 and len(c["not_for"]) == 2)
    check("仓库链接", c["foot_left"] == "github.com/garrytan/gstack")
    check("页脚含快照时间", "2026-12-30" in c["foot_right"])
    check("安装命令留占位", c["install"].startswith(M.TODO))
    check("用法留占位", c["usage"].startswith(M.TODO))


def test_install_pick():
    print("\n[3] 安装命令抽取")
    import make_cards_data as M
    blocks = [
        "# Some notes\nnot a command",
        "git clone --depth 1 https://github.com/x/y.git ~/.claude/skills/y\ncd ~/.claude/skills/y && ./setup",
        "npm run build",
    ]
    got = M.pick_install(blocks)
    check("抽到 git clone", got.startswith("git clone"), got[:60])
    check("去掉了注释行", "Some notes" not in got)
    check("未选开发脚本", "npm run build" not in got)


def test_usage_pick():
    print("\n[4] 用法示例抽取")
    import make_cards_data as M
    blocks = [
        "comparison: exact\n1/2 cases match\nhasAt(\"a@b\"): expected {\"ok\":true}",
        "npm ci\nnpm run check",
        "/review   # 在有未推送改动的分支上",
    ]
    got = M.pick_usage(blocks, "")
    check("跳过输出块", "expected" not in got, got[:60])
    check("跳过开发脚本", "npm ci" not in got, got[:60])
    check("抽到命令块", got.startswith("/review"), got[:60])


def test_infer():
    print("\n[5] 形态与适配平台推断")
    import make_cards_data as M
    check("skills/ -> SKILL", M.infer_form(["skills", "README.md"], []) == "SKILL")
    check("SKILL.md -> SKILL", M.infer_form(["SKILL.md"], []) == "SKILL")
    check("pyproject -> Python 包", M.infer_form(["pyproject.toml"], []) == "Python 包")
    check("package.json -> Node 包", M.infer_form(["package.json"], []) == "Node 包")
    check("cli topic -> CLI", M.infer_form(["README.md"], ["cli"]) == "CLI")
    hosts = M.infer_hosts(["skills"], ["codex", "cursor", "copilot"])
    check("推断出 Claude Code", "Claude Code" in hosts, str(hosts))
    check("推断出 Codex", "Codex" in hosts, str(hosts))


def test_new_behaviours():
    print("\n[6] 改进后的行为")
    import make_cards_data as M
    # 复合形态：skills/ + CLI 线索
    check("skills/ + cli topic -> SKILL + CLI",
          M.infer_form(["skills", "README.md"], ["cli"]) == "SKILL + CLI")
    check("SKILL.md + bin/ -> SKILL + CLI",
          M.infer_form(["SKILL.md", "bin"], []) == "SKILL + CLI")
    check("仅 .claude-plugin -> SKILL 插件",
          M.infer_form([".claude-plugin", "README.md"], []) == "SKILL 插件")
    # 适配平台：README 提到也算
    hosts = M.infer_hosts(["skills"], [], "Works with Claude Code and Cursor and Codex")
    check("README 提到 Codex", "Codex" in hosts, str(hosts))
    check("README 提到 Cursor", "Cursor" in hosts, str(hosts))
    # 安装命令：破折号后的散文要截掉
    got = M.pick_install(["npm install -g popost && popost install — help me install Popost"])
    check("截掉破折号后的散文", got.strip() == "npm install -g popost && popost install", got)
    got2 = M.pick_install(["git clone --depth 1 https://github.com/x/y.git ~/.claude/skills/y"])
    check("长命令不被误删", got2.startswith("git clone"), got2[:50])
    # 关键词不足时用描述补齐
    kws = M.pick_keywords(["agent-skills"], "A demo tool for reviewing pull requests and code")
    check("关键词补齐到 3 个", len(kws) == 3, str(kws))


def main():
    print("卡片数据骨架生成器测试")
    if test_import():
        test_build()
        test_install_pick()
        test_usage_pick()
        test_infer()
        test_new_behaviours()
    failed = [r for r in _results if not r[1]]
    print(f"\n{'=' * 46}\n通过 {len(_results) - len(failed)}/{len(_results)}")
    if failed:
        for name, _, detail in failed:
            print(f"  x {name}  {detail}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())

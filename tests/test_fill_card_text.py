# -*- coding: utf-8 -*-
"""fill_card_text.py 回归测试（离线：不联网）。"""
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS = os.path.join(ROOT, "scripts")
sys.path.insert(0, SCRIPTS)

PASS, FAIL = "\033[92mPASS\033[0m", "\033[91mFAIL\033[0m"
_results = []


def check(name, cond, detail=""):
    _results.append((name, bool(cond), detail))
    print(f"  [{PASS if cond else FAIL}] {name}" + (f"  — {detail}" if detail and not cond else ""))
    return cond


CARD = {
    "rank": 1, "name": "demo-skill", "owner": "someone", "title": "demo-skill",
    "form": "SKILL", "hosts": ["Claude Code"], "keywords": ["design", "review"],
    "positioning": "【待补】一句话定位",
    "capabilities": [{"t": "【待补】能力一", "d": "【待补】说明一"},
                      {"t": "【待补】能力二", "d": "【待补】说明二"},
                      {"t": "【待补】能力三", "d": "【待补】说明三"}],
    "install": "npx skills add someone/demo-skill",
    "usage": "【待补】上手第一手",
    "usage_note": "【待补】输出是什么",
    "fit_for": ["【待补】适合的人", "【待补】适合的人"],
    "not_for": ["【待补】不适合的人", "【待补】不适合的人"],
    "stats": [{"v": "1.2k", "k": "STAR"}],
    "foot_left": "github.com/someone/demo-skill",
    "foot_right": "数据快照 2026-12-30",
    "_desc_en": "Ship agent-written code you can trust",
}


def test_import():
    print("\n[1] 模块可导入")
    try:
        import fill_card_text  # noqa: F401
        check("import fill_card_text", True)
        return True
    except Exception as e:
        check("import fill_card_text", False, str(e)[:200])
        return False


def test_parse_json():
    print("\n[2] 模型返回解析")
    import fill_card_text as F
    check("裸 JSON", F.parse_json('{"a": 1}') == {"a": 1})
    check("``` 包裹", F.parse_json('```json\n{"a": 2}\n```') == {"a": 2})
    check("前后有杂句", F.parse_json('好的，结果如下：\n{"a": 3}\n希望有用') == {"a": 3})
    check("空返回", F.parse_json("") is None)
    check("坏 JSON", F.parse_json("not json") is None)


def test_apply():
    print("\n[3] 回填合并")
    import fill_card_text as F
    card = json.loads(json.dumps(CARD))
    ans = {"positioning": "给编码 Agent 的交付三件套",
           "capabilities": [{"t": "/review", "d": "合并前体检"},
                            {"t": "/ship", "d": "带证据发布"},
                            {"t": "/office", "d": "开工前对齐"}],
           "fit_for": ["每天写生产代码的人", "怕 Agent 乱提交的团队"],
           "not_for": ["只想随手生成脚本", "没有评审习惯的团队"],
           "usage": "/review",
           "usage_note": "一份逐条审查结论"}
    changed = F.apply_answer(card, ans)
    check("定位已填", card["positioning"] == "给编码 Agent 的交付三件套")
    check("能力 3 条已填", all(not str(c["t"]).startswith(F.TODO) for c in card["capabilities"]))
    check("适合谁已填", all(not str(v).startswith(F.TODO) for v in card["fit_for"]))
    check("不适合谁已填", all(not str(v).startswith(F.TODO) for v in card["not_for"]))
    check("用法已填", card["usage"] == "/review")
    check("输出说明已填", card["usage_note"] == "一份逐条审查结论")
    check("安装命令未被覆盖", card["install"] == "npx skills add someone/demo-skill")
    check("有变更记录", len(changed) >= 8, str(len(changed)))
    check("待补计数归零", F.count_todo([card]) == 0, str(F.count_todo([card])))


def test_no_overwrite():
    print("\n[4] 不覆盖已写内容")
    import fill_card_text as F
    card = json.loads(json.dumps(CARD))
    card["positioning"] = "人工写好的定位"
    F.apply_answer(card, {"positioning": "模型写的定位"})
    check("保留人工文案", card["positioning"] == "人工写好的定位", card["positioning"])


def test_prompt():
    print("\n[5] 提示词内容")
    import fill_card_text as F
    p = F.build_prompt(CARD, "README 里的一句话说明")
    check("含项目名", "demo-skill" in p)
    check("含形态与适配", "SKILL" in p and "Claude Code" in p)
    check("含自述", "Ship agent-written code" in p)
    check("含 README 摘要", "README 摘要" in p)
    check("要求输出 JSON", "JSON" in p)
    check("限定长度", "24" in p)


def main():
    print("介绍卡补文案脚本测试")
    if test_import():
        test_parse_json()
        test_apply()
        test_no_overwrite()
        test_prompt()
    failed = [r for r in _results if not r[1]]
    print(f"\n{'=' * 46}\n通过 {len(_results) - len(failed)}/{len(_results)}")
    if failed:
        for name, _, detail in failed:
            print(f"  x {name}  {detail}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())

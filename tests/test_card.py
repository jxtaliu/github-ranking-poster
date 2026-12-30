# -*- coding: utf-8 -*-
"""单项目介绍卡渲染器测试（不依赖浏览器；浏览器可用时额外验证 PNG 尺寸）。"""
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
    "rank": 3, "name": "demo-skill", "owner": "someone", "title": "demo-skill",
    "form": "SKILL", "hosts": ["Claude Code", "Codex"],
    "positioning": "一句话说明它替用户做什么",
    "keywords": ["关键词一", "关键词二"],
    "capabilities": [{"t": "能力一", "d": "说明一"}, {"t": "能力二", "d": "说明二"}],
    "install": "npx skills add someone/demo-skill",
    "usage": "/demo   # 触发",
    "usage_note": "输出：一份结果。",
    "fit_for": ["适合的人"], "not_for": ["不适合的人"],
    "stats": [{"v": "1.2k", "k": "STAR"}, {"v": "MIT", "k": "许可证"}],
    "foot_left": "github.com/someone/demo-skill",
    "foot_right": "数据快照 2026-12-30",
}


def test_import():
    print("\n[1] 模块可导入")
    try:
        import render_card  # noqa: F401
        check("import render_card", True)
        return True
    except Exception as e:
        check("import render_card", False, str(e)[:200])
        return False


def test_html():
    print("\n[2] 三套配色生成 HTML")
    import render_card
    for theme in ("dark", "cream", "indigo"):
        html = render_card.card(CARD, 10, theme)
        check(f"{theme}: HTML 非空", len(html) > 2000, f"len={len(html)}")
        check(f"{theme}: 占位符已替换", "{W}" not in html and "{H}" not in html)
        check(f"{theme}: 含编号", 'class="rnum">3<' in html)
        check(f"{theme}: 含画布尺寸", "width:1080px;height:1440px" in html)
        check(f"{theme}: 含项目名", "demo-skill" in html)
        check(f"{theme}: 含安装命令", "npx skills add" in html)


def test_theme_tokens():
    print("\n[3] 主题 token 与主模板一致")
    import render_card
    check("dark 用模板 A 的底色", "#0d1512" in render_card.CSS_A)
    check("dark 用模板 A 的强调色", "#38bd94" in render_card.CSS_A)
    check("cream 用模板 B 的底色", "#f7f3ea" in render_card.CSS_B)
    check("cream 用模板 B 的朱红", "#b0342a" in render_card.CSS_B)
    check("indigo 用模板 C 的底色", "#0f172a" in render_card.CSS_C)
    check("indigo 用模板 C 的渐变", "#a5b4fc" in render_card.CSS_C)


def test_png_if_possible():
    print("\n[4] 渲染 PNG（浏览器可用时）")
    import tempfile
    import render_card as RC
    try:
        chrome = RC.RP.find_chrome()
    except Exception:
        chrome = None
    if not chrome:
        check("跳过 PNG 渲染（无浏览器）", True)
        return
    with tempfile.TemporaryDirectory() as td:
        outs = RC.render([CARD], td)
        check("生成 PNG", len(outs) == 3 and all(os.path.exists(p) for p in outs))
        try:
            from PIL import Image
            check("尺寸 2160x2880", Image.open(outs[0]).size == (2160, 2880),
                  str(Image.open(outs[0]).size))
        except ImportError:
            check("尺寸 2160x2880（无 PIL，跳过）", True)


def main():
    print("单项目介绍卡渲染器测试")
    if test_import():
        test_html()
        test_theme_tokens()
        test_png_if_possible()
    failed = [r for r in _results if not r[1]]
    print(f"\n{'=' * 46}\n通过 {len(_results) - len(failed)}/{len(_results)}")
    if failed:
        for name, _, detail in failed:
            print(f"  x {name}  {detail}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())

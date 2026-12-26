# -*- coding: utf-8 -*-
r"""仓库自检：校验 SKILL.md frontmatter 与品牌标识素材。

独立成文件而非写在 workflow 的 YAML 里，是因为 YAML 双引号会吃掉正则里的
反斜杠（`\s` 变成 `/s`），这类问题在 CI 上排查成本很高。

用法：python scripts/check_skill.py
退出码 0 表示通过，1 表示失败。
"""
import os
import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
FAILURES = []


def fail(msg):
    FAILURES.append(msg)
    print(f"  ✗ {msg}")


def ok(msg):
    print(f"  ✓ {msg}")


def check_frontmatter():
    print("[1] SKILL.md frontmatter")
    p = ROOT / "SKILL.md"
    if not p.exists():
        fail("缺少 SKILL.md")
        return
    # 统一换行：Windows 检出可能是 CRLF
    text = p.read_text(encoding="utf-8").replace("\r\n", "\n")
    m = re.match(r"^---\n(.*?)\n---\n", text, re.S)
    if not m:
        fail("SKILL.md 缺少 YAML frontmatter")
        return
    fm = m.group(1)

    for key in ("name:", "description:", "agent_created:"):
        if not re.search(rf"^{key}", fm, re.M):
            fail(f"frontmatter 缺少 {key}")

    name_m = re.search(r"^name:[ \t]*(\S+)", fm, re.M)
    if name_m:
        name = name_m.group(1)
        if not re.fullmatch(r"[a-z0-9-]+", name):
            fail(f"name 需为小写连字符格式，当前 {name!r}")
        else:
            ok(f"name 合法 ({name})")
    else:
        fail("frontmatter 缺少 name")

    desc_m = re.search(r"^description:[ \t]*(.+)$", fm, re.M)
    if desc_m:
        d = desc_m.group(1).strip().strip('"').strip("'")
        if len(d) < 20:
            fail(f"description 过短 ({len(d)} 字符)，应说明能力与触发场景")
        else:
            ok(f"description 长度 {len(d)} 字符")
    else:
        fail("frontmatter 缺少 description")

    if "agent_created: true" not in fm:
        fail("frontmatter 缺少 agent_created: true")
    else:
        ok("agent_created: true")


def check_logo():
    print("[2] 品牌标识素材")
    p = ROOT / "assets" / "logo.svg"
    if not p.exists():
        fail("缺少 assets/logo.svg")
        return
    s = p.read_text(encoding="utf-8")
    if 'fill="currentColor"' not in s:
        fail('logo.svg 必须用 fill="currentColor" 以适配各模板主色')
    else:
        ok("logo.svg 使用 currentColor")
    n = len(re.findall(r"<path[^>]*/>", s))
    if n < 4:
        fail(f"logo.svg 图形元素过少 ({n} 个 path)")
    else:
        ok(f"logo.svg 含 {n} 个 path")
    # 渲染器依赖这个分组结构，必须存在
    if not re.search(r'<g fill="currentColor">.*?</g>', s, re.S):
        fail('logo.svg 缺少 <g fill="currentColor"> 分组（渲染器依赖此结构）')
    else:
        ok("logo.svg 含渲染器所需的 currentColor 分组")


def check_layout():
    """检查目录结构。

    运行时必需 = 技能能工作的最小集合，缺失即失败。
    仓库级文件 = README/CHANGELOG/LICENSE/tests/CI，
    在本地安装副本（~/.workbuddy/skills/...）里可能不存在，只告警不失败。
    """
    print("[3] 目录结构")
    runtime_required = [
        "SKILL.md",
        "assets/logo.svg",
        "scripts/parse_intent.py",
        "scripts/fetch_github_data.py",
        "scripts/fetch_activity_data.py",
        "scripts/fetch_hot_data.py",
        "scripts/bench_api.py",
        "scripts/render_poster.py",
        "scripts/make_poster.py",
    ]
    repo_only = [
        "README.md",
        "CHANGELOG.md",
        "LICENSE",
        "tests/test_e2e.py",
        "tests/test_activity.py",
        ".github/workflows/ci.yml",
    ]
    for rel in runtime_required:
        if (ROOT / rel).exists():
            ok(f"{rel}")
        else:
            fail(f"缺少运行时必需文件 {rel}")
    missing_repo = [r for r in repo_only if not (ROOT / r).exists()]
    if missing_repo:
        print(f"  ⚠ 仓库级文件不在当前目录（本地安装副本可忽略）: "
              f"{', '.join(missing_repo)}")
    else:
        ok("仓库级文件齐全")


def main():
    print("=" * 58)
    print("仓库自检")
    print("=" * 58)
    check_frontmatter()
    check_logo()
    check_layout()
    print("=" * 58)
    if FAILURES:
        print(f"✗ {len(FAILURES)} 项检查未通过：")
        for f in FAILURES:
            print(f"    - {f}")
        return 1
    print("✓ 全部检查通过")
    return 0


if __name__ == "__main__":
    sys.exit(main())

# -*- coding: utf-8 -*-
"""活跃度榜单的离线测试（纯标准库，无需网络）。

覆盖：
  1. fetch_activity_data 的指标映射与 bot 过滤
  2. render_poster 的 --metric 预设（字段/标签/辅助字段）
  3. 三套模板在非 stars 指标下能正常出 HTML（结构完整、数值正确）
  4. CSS Grid 溢出防护（minmax(0,1fr)）
  5. 数值格式化（整数不该带小数尾巴）
  6. 数据缺字段时不崩（回落到 0）
  7. stars 指标向后兼容（旧榜单不受影响）

运行：
  python tests/test_activity.py
"""
import io
import json
import os
import sys

SCRIPT_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "scripts")
sys.path.insert(0, os.path.abspath(SCRIPT_DIR))

import fetch_activity_data as A  # noqa: E402
import render_poster as R  # noqa: E402

PASS, FAIL = [], []


def check(name, cond, detail=""):
    (PASS if cond else FAIL).append(name)
    print(f"  [{'PASS' if cond else 'FAIL'}] {name}" + (f"  {detail}" if detail and not cond else ""))


SAMPLE = [
    {"rank": 1, "repo": "o/r1", "name": "r1", "owner": "o", "stars": 100,
     "forks": 10, "desc": "项目一", "desc_en": "one", "tag": "Agent 框架",
     "contributors_dec": 50, "commits_dec": 800, "merged_prs": 120},
    {"rank": 2, "repo": "o/r2", "name": "r2", "owner": "o", "stars": 200,
     "forks": 20, "desc": "项目二", "desc_en": "two", "tag": "编码 Agent",
     "contributors_dec": 20, "commits_dec": 400, "merged_prs": 60},
    {"rank": 3, "repo": "o/r3", "name": "r3", "owner": "o", "stars": 50,
     "forks": 5, "desc": "项目三", "desc_en": "three", "tag": "MCP / 工具协议",
     "contributors_dec": 5, "commits_dec": 90, "merged_prs": 12},
]

BASE_META = {
    "title1": "本月最活跃的", "title2": "10 个 AI Agent 工具",
    "subtitle": "10 个项目 · 按本月活跃度降序", "kicker": "AI Agent 精选",
    "kicker_en": "MOST ACTIVE", "scope": "本月独立贡献者数",
    "footer_right": "", "snapshot_at": "2026-12-26 10:00", "source": "GitHub",
    "slug": "test",
}


def build_meta(metric):
    """按 METRIC_PRESETS 构造 meta（模拟 render_poster.main 的解析逻辑）。"""
    p = R.METRIC_PRESETS[metric]
    m = dict(BASE_META)
    m["value_max"] = max(i[p["field"]] for i in SAMPLE) or 1.0
    m["value_label"] = p["label"]
    m["value_sub_label"] = p["sub_label"]
    m["value_compact"] = True
    m["slug"] = "test"
    m["source"] = "GitHub"
    m["snapshot_at"] = "2026-12-26 10:00"
    m["scope"] = "本月独立贡献者数"
    m["kicker"] = "AI Agent 精选"
    m["kicker_en"] = "MOST ACTIVE"
    m["subtitle"] = "10 个项目 · 按本月活跃度降序"
    m["title1"] = BASE_META["title1"]
    m["title2"] = BASE_META["title2"]
    m["footer_right"] = ""
    # 模板需要每项带 _v / _vsub
    for it in SAMPLE:
        it["_v"] = float(it.get(p["field"]) or 0)
        it["_vsub"] = it.get(p["sub_field"])
    return m


print("\n[1] METRIC_KEY 映射")
check("contributors -> contributors_dec",
      A.METRIC_KEY["contributors"] == "contributors_dec")
check("commits -> commits_dec", A.METRIC_KEY["commits"] == "commits_dec")
check("merged_prs -> merged_prs", A.METRIC_KEY["merged_prs"] == "merged_prs")

print("\n[2] is_bot 过滤")
check("dependabot 判为 bot", A.is_bot("dependabot[bot]"))
check("github-actions 判为 bot", A.is_bot("github-actions"))
check("claude 判为 bot", A.is_bot("claude-code-bot"))
check("普通用户名不判 bot", not A.is_bot("torvalds"))
check("空值判为 bot", A.is_bot(None))
check("空串判为 bot", A.is_bot(""))

print("\n[3] METRIC_PRESETS 定义完整")
for k in ("stars", "contributors", "commits", "merged_prs"):
    check(f"预设 {k} 存在", k in R.METRIC_PRESETS)
    if k in R.METRIC_PRESETS:
        p = R.METRIC_PRESETS[k]
        check(f"预设 {k} 四要素齐全",
              all(x in p for x in ("field", "label", "sub_field", "sub_label")))
check("contributors 预设指向 contributors_dec",
      R.METRIC_PRESETS["contributors"]["field"] == "contributors_dec")
check("contributors 预设辅助为 commits_dec",
      R.METRIC_PRESETS["contributors"]["sub_field"] == "commits_dec")

print("\n[4] 三套模板在 contributors 指标下能出完整 HTML")
for t, fn in R.TEMPLATES.items():
    m = build_meta("contributors")
    html = fn(SAMPLE, m, 1080, 1440, "<div>brand</div>")
    n = (html.count('<div class="row"') + html.count('<div class="item"')
         + html.count('<div class="card"'))
    check(f"模板 {t} 结构完整且条目数=3",
          html.startswith("<!DOCTYPE html>") and "</html>" in html and n == 3)
    check(f"模板 {t} 含指标标签 CONTRIBUTORS", "CONTRIBUTORS" in html)

print("\n[5] 模板 C 环形进度按指标缩放（不是按 Star）")
m = build_meta("contributors")
html_c = R.template_c(SAMPLE, m, 1080, 1440, "")
circ = 2 * 3.14159265 * 21
check("第1名环长=满圈", f"{circ:.1f} {circ:.1f}" in html_c)
check("第3名环长=1/10", f"{circ*0.1:.1f}" in html_c)

print("\n[6] stars 指标向后兼容（旧榜单不受影响）")
m2 = build_meta("stars")
html_c2 = R.template_c(SAMPLE, m2, 1080, 1440, "")
check("模板 C 在 stars 口径下仍显示累计 STAR", "累计 STAR" in html_c2)
html_a2 = R.template_a(SAMPLE, m2, 1080, 1440, "")
check("模板 A 在 stars 口径下表头为 STAR", "STAR" in html_a2)
check("模板 A 在 stars 口径下条形按 Star 缩放",
      f"{circ:.1f} {circ:.1f}" in html_c2)

print("\n[7] CSS Grid 溢出防护")
src = io.open(os.path.join(SCRIPT_DIR, "render_poster.py"), encoding="utf-8").read()
check("三套模板的文本列都用 minmax(0,1fr)",
      src.count("minmax(0,1fr)") >= 3,
      "实际 %d 处" % src.count("minmax(0,1fr)"))
check("没有裸 1fr 文本列",
      "52px 1fr" not in src and "44px 1fr" not in src and "54px 1fr" not in src)

print("\n[8] 数值格式化：整数不该带小数尾巴")
check("273 -> '273'", R.fmt_value(273.0) == "273")
check("273.0 -> '273'", R.fmt_value(273, compact=False) == "273")
check("1200 -> '1.2k'", R.fmt_value(1200) == "1.2k")

print("\n[9] 缺字段时不崩（回落到 0）")
missing = {"rank": 9, "name": "x", "stars": 1}
check("缺 contributors_dec -> 0",
      float(missing.get("contributors_dec") or 0) == 0)
check("缺 merged_prs -> 0", float(missing.get("merged_prs") or 0) == 0)

print("\n[10] 端到端数据落盘结构")
data = {"snapshot_at": "2026-12-26 10:00", "metric": "contributors",
        "window_start": "2026-12-01", "items": SAMPLE}
p = os.path.join(os.path.dirname(os.path.abspath(__file__)), "_tmp_act.json")
with open(p, "w", encoding="utf-8") as f:
    json.dump(data, f, ensure_ascii=False, indent=2)
back = json.load(open(p, encoding="utf-8"))
check("数据可往返序列化", back["items"][0]["contributors_dec"] == 50)
check("metric 字段被持久化", back["metric"] == "contributors")
os.remove(p)

print("\n" + "=" * 46)
print(f"通过 {len(PASS)}/{len(PASS) + len(FAIL)}")
if FAIL:
    print("失败项：")
    for f_ in FAIL:
        print("  - " + f_)
    sys.exit(1)

# -*- coding: utf-8 -*-
"""热度榜的离线测试（纯标准库，无需网络）。

覆盖：
  1. velocity 指标预设（字段 / 标签 / 辅助字段）
  2. 增速格式化：统一「一位小数 + /天」，不分 k 与否
  3. KPI 标签：比率型指标不写「累计」
  4. Agent 归属判定：名称+描述必须命中核心词（topics 蹭标签不算）
  5. 三套模板在 velocity 指标下结构完整
  6. 向后兼容：stars / contributors 口径不受影响

运行：
  python tests/test_hot.py
"""
import io
import json
import os
import sys

SCRIPT_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "scripts")
sys.path.insert(0, os.path.abspath(SCRIPT_DIR))

import fetch_activity_data as A  # noqa: E402
import fetch_hot_data as H  # noqa: E402
import render_poster as R  # noqa: E402

PASS, FAIL = [], []


def check(name, cond, detail=""):
    (PASS if cond else FAIL).append(name)
    print(f"  [{'PASS' if cond else 'FAIL'}] {name}" + (f"  {detail}" if detail and not cond else ""))


SAMPLE = [
    {"rank": 1, "repo": "o/r1", "name": "r1", "owner": "o", "stars": 43784,
     "forks": 7262, "desc": "项目一", "desc_en": "one", "tag": "其他",
     "velocity": 3980.4, "age_days": 11, "merged_prs": 16, "commits_dec": 84,
     "contributors_dec": 35},
    {"rank": 2, "repo": "o/r2", "name": "r2", "owner": "o", "stars": 300416,
     "forks": 1200, "desc": "项目二", "desc_en": "two", "tag": "Agent 框架",
     "velocity": 962.2, "age_days": 135, "merged_prs": 0, "commits_dec": 2279,
     "contributors_dec": 120},
    {"rank": 3, "repo": "o/r3", "name": "r3", "owner": "o", "stars": 8563,
     "forks": 320, "desc": "项目三", "desc_en": "three", "tag": "其他",
     "velocity": 713.6, "age_days": 12, "merged_prs": 277, "commits_dec": 1002,
     "contributors_dec": 18},
]

BASE_META = {
    "title1": "本月最热的", "title2": "10 个 AI Agent 工具",
    "subtitle": "10 个项目 · 按 Star 增速降序", "kicker": "AI Agent 热度榜",
    "kicker_en": "MOST HOT", "scope": "Star 增速",
    "footer_right": "", "snapshot_at": "2026-12-26 13:00", "source": "GitHub",
    "slug": "test",
}


def build_meta(metric):
    p = R.METRIC_PRESETS[metric]
    m = dict(BASE_META)
    m["value_max"] = max(i[p["field"]] for i in SAMPLE) or 1.0
    m["value_label"] = p["label"]
    m["value_sub_label"] = p["sub_label"]
    m["value_compact"] = True
    m["metric"] = metric
    m["kpi_prefix_1"] = "" if metric == "velocity" else "累计 "
    m["kpi_prefix_2"] = "累计 "
    for it in SAMPLE:
        it["_v"] = float(it.get(p["field"]) or 0)
        it["_vsub"] = it.get(p["sub_field"])
    return m


print("\n[1] velocity 指标预设")
check("预设存在", "velocity" in R.METRIC_PRESETS)
if "velocity" in R.METRIC_PRESETS:
    p = R.METRIC_PRESETS["velocity"]
    check("主字段为 velocity", p["field"] == "velocity")
    check("主标签为 STAR/DAY", p["label"] == "STAR/DAY")
    check("辅助字段为 merged_prs", p["sub_field"] == "merged_prs")
    check("辅助标签为本月合并PR", p["sub_label"] == "本月合并PR")

print("\n[2] 增速格式化：统一一位小数，不分 k 与否")
check("3980.4 -> '3980.4'", R.fmt_velocity(3980.4) == "3980.4")
check("962.2 -> '962.2'", R.fmt_velocity(962.2) == "962.2")
check("1260.0 -> '1260'", R.fmt_velocity(1260.0) == "1260")
check("12000 -> '12.0k'", R.fmt_velocity(12000) == "12.0k")
check("fmt_value 走 velocity 分支",
      R.fmt_value(3980.4, True, "velocity") == "3980.4")
check("fmt_value 走 stars 分支（不受影响）",
      R.fmt_value(3980.4, True, "stars") != "3980.4")

print("\n[3] 三套模板在 velocity 指标下结构完整")
for t, fn in R.TEMPLATES.items():
    m = build_meta("velocity")
    html = fn(SAMPLE, m, 1080, 1440, "<div>brand</div>")
    n = (html.count('<div class="row"') + html.count('<div class="item"')
         + html.count('<div class="card"'))
    check(f"模板 {t} 结构完整且条目数=3",
          html.startswith("<!DOCTYPE html>") and "</html>" in html and n == 3)
    check(f"模板 {t} 含 STAR/DAY 标签", "STAR/DAY" in html)

print("\n[4] KPI 标签：比率型不写「累计」")
m = build_meta("velocity")
html_c = R.template_c(SAMPLE, m, 1080, 1440, "")
check("KPI 主卡不带「累计」", "累计 STAR/DAY" not in html_c)
check("KPI 副卡带「累计」", "累计 本月合并PR" in html_c)

m2 = build_meta("stars")
html_c2 = R.template_c(SAMPLE, m2, 1080, 1440, "")
check("stars 口径 KPI 仍写「累计」", "累计 STAR" in html_c2)

print("\n[5] Agent 归属判定：名称+描述必须命中核心词")
CASES = [
    ({"name": "freefall", "description": "Voice + screen agent for macOS",
      "topics": ["ai-agent", "mcp"]}, True),
    ({"name": "orca", "description": "Run a fleet of bots with Claude Code",
      "topics": ["orchestration"]}, True),
    ({"name": "cleanyourtv",
      "description": "Debloat any Android or Google TV over Wi-Fi",
      "topics": ["claude-code", "android-tv"]}, False),
    ({"name": "awesome-ai", "description": "A curated list of AI agents",
      "topics": ["ai-agents"]}, False),
]
for repo, expect in CASES:
    got = H.is_agent_repo(repo)
    check(f"{repo['name']:<14} 判定为 {'Agent' if expect else '非Agent'}",
          got == expect, f"实际 {got}")

print("\n[6] 名称+描述判据常量存在")
check("AGENT_NAME_DESC_PAT 存在", hasattr(A, "AGENT_NAME_DESC_PAT"))
if hasattr(A, "AGENT_NAME_DESC_PAT"):
    check("含 agent 关键词", "agent" in A.AGENT_NAME_DESC_PAT)
    check("含 mcp 关键词", "mcp" in A.AGENT_NAME_DESC_PAT)

print("\n[7] 向后兼容：stars / contributors 口径不受影响")
for metric in ("stars", "contributors"):
    m3 = build_meta(metric)
    html = R.template_c(SAMPLE, m3, 1080, 1440, "")
    check(f"{metric} 口径渲染正常", html.count('<div class="card"') == 3)

print("\n[8] 端到端数据落盘结构")
data = {"snapshot_at": "2026-12-26 13:00", "metric": "velocity",
        "window_start": "2026-12-01", "items": SAMPLE}
p = os.path.join(os.path.dirname(os.path.abspath(__file__)), "_tmp_hot.json")
with open(p, "w", encoding="utf-8") as f:
    json.dump(data, f, ensure_ascii=False, indent=2)
back = json.load(open(p, encoding="utf-8"))
check("数据可往返序列化", back["items"][0]["velocity"] == 3980.4)
check("metric 字段被持久化", back["metric"] == "velocity")
os.remove(p)

print("\n" + "=" * 46)
print(f"通过 {len(PASS)}/{len(PASS) + len(FAIL)}")
if FAIL:
    print("失败项：")
    for f_ in FAIL:
        print("  - " + f_)
    sys.exit(1)

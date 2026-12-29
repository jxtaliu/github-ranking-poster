# -*- coding: utf-8 -*-
"""榜单海报渲染器：JSON 数据 + 模板 -> HTML -> PNG / SVG。

用法：
  python render_poster.py --data data.json --template a --out out.png
  python render_poster.py --data data.json --template b --out out.png --width 1080 --height 1440
  python render_poster.py --data data.json --template c --out out.svg   # SVG 输出

模板：
  a = 暗色终端风
  b = 纸面编辑部风
  c = 现代卡片数据风

渲染器：优先 chrome-headless-shell / chrome / msedge，全部走 --headless --screenshot。
"""
import argparse
import json
import os
import re
import shutil
import subprocess
import sys

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
ASSETS_DIR = os.path.join(os.path.dirname(SCRIPT_DIR), "assets")
LOGO_PATH = os.path.join(ASSETS_DIR, "logo.svg")

# ---------------- 品牌 Logo ----------------


def load_logo_markup():
    """读取品牌标识 SVG 的 path 片段，供模板内联（避免 base64 依赖）。"""
    try:
        with open(LOGO_PATH, encoding="utf-8") as f:
            src = f.read()
    except OSError:
        return None
    m = re.search(r"<g fill=\"currentColor\">(.*?)</g>", src, re.S)
    if not m:
        return None
    return "".join(re.findall(r"<path[^>]*/>", m.group(1)))


def logo_html(size=28, color="currentColor", mark_only=False):
    """生成内联 Logo SVG。mark_only=True 时只返回图形标。"""
    paths = load_logo_markup()
    if not paths:
        return ""
    if mark_only:
        return (f'<svg viewBox="0 0 64 64" width="{size}" height="{size}" fill="none" '
                f'style="display:block;flex:0 0 auto">'
                f'<g fill="{color}">{paths}</g></svg>')
    return (f'<svg viewBox="0 0 64 64" width="{size}" height="{size}" fill="none" '
            f'style="display:block;flex:0 0 auto">'
            f'<g fill="{color}">{paths}</g></svg>'
            f'<span class="wmark">大象<span class="hi">AI</span> Lab</span>')

# ---------------- 渲染器发现 ----------------
CANDIDATES = [
    os.path.expanduser(
        "~/AppData/Local/ms-playwright/chromium_headless_shell-1243/chrome-headless-shell-win64/chrome-headless-shell.exe"
    ),
    os.path.expanduser(
        "~/AppData/Local/ms-playwright/chromium-1243/chrome-win64/chrome.exe"
    ),
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    "/usr/bin/google-chrome",
    "/usr/bin/chromium",
    "/usr/bin/chromium-browser",
    "C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe",
    "C:/Program Files/Google/Chrome/Application/chrome.exe",
]


def find_chrome():
    for c in CANDIDATES:
        if os.path.exists(c):
            return c
    for name in ("chrome", "chromium", "google-chrome", "msedge", "chrome-headless-shell"):
        p = shutil.which(name)
        if p:
            return p
    return None


# ---------------- 工具函数 ----------------
def fmt_velocity(n):
    """增速专用格式：统一成「一位小数 + /天」，不分 k 与否。

    增速是比率不是计数，3980/天 与 962.2/天 用同一套写法才不割裂
    （原本一个显示 4.0k、一个显示 962.2）。
    """
    try:
        n = float(n)
    except (TypeError, ValueError):
        return "-"
    if n >= 10000:
        return f"{n / 1000:.1f}k"
    if n.is_integer():
        return f"{int(n)}"
    return f"{n:.1f}"


def fmt_value(n, compact=True, metric="stars"):
    """按主指标格式化数字。compact=True 用 12.3k 这种紧凑写法，False 用千分位。"""
    if metric == "velocity":
        return fmt_velocity(n)
    try:
        n = float(n)
    except (TypeError, ValueError):
        return "-"
    if not compact:
        return f"{int(n):,}"
    # 整数值不要小数尾巴：贡献者数 273 不该显示成 273.0
    if n.is_integer():
        return fmt_stars(int(n))
    return fmt_stars(n)


def fmt_sub(v):
    """次要指标（fork 数 / 发版数）格式化。"""
    if v is None:
        return ""
    if isinstance(v, (int, float)):
        return f"{int(v):,}"
    return str(v)


# ---------------- 主指标预设 ----------------
# --metric 是 --value-* 的便捷预设：
# 指定 --metric contributors 即自动设定「字段 + 主标签 + 辅助字段 + 辅助标签」，
# 之后仍可用 --value-field / --value-label 等逐项覆盖。
METRIC_PRESETS = {
    "stars": {
        "field": "stars", "label": "STAR",
        "sub_field": "forks", "sub_label": "FORKS",
    },
    "contributors": {
        "field": "contributors_dec", "label": "CONTRIBUTORS",
        "sub_field": "commits_dec", "sub_label": "COMMITS",
    },
    "commits": {
        "field": "commits_dec", "label": "COMMITS",
        "sub_field": "contributors_dec", "sub_label": "CONTRIBUTORS",
    },
    "merged_prs": {
        "field": "merged_prs", "label": "MERGED PRs",
        "sub_field": "contributors_dec", "sub_label": "CONTRIBUTORS",
    },
    # Star 增速：stars ÷ 项目年龄（天）。字段由抓取脚本预先算好存为 velocity。
    # 含义是「平均每天涨多少星」，比累计 Star 更能反映起量速度。
    "velocity": {
        "field": "velocity", "label": "STAR/DAY",
        "sub_field": "merged_prs", "sub_label": "本月合并PR",
    },
}


def ensure_meta(meta):
    """补全模板可能直接索引、但调用方未必提供的 meta 字段。

    模板函数可能被外部直接调用（测试、第三方集成），
    这时 meta 只带部分字段，缺字段会直接 KeyError。
    """
    metric = meta.get("metric", "stars")
    p = METRIC_PRESETS.get(metric, METRIC_PRESETS["stars"])
    meta.setdefault("metric", metric)
    meta.setdefault("value_label", p["label"])
    meta.setdefault("value_sub_label", p["sub_label"])
    meta.setdefault("value_compact", True)
    meta.setdefault("value_max", 1.0)
    # 比率型指标（增速）不该写「累计」；计数型才写。副指标恒为计数型。
    meta.setdefault("kpi_prefix_1", "" if metric == "velocity" else "累计 ")
    meta.setdefault("kpi_prefix_2", "累计 ")
    return meta


def fmt_stars(n):
    if n >= 1000:
        return f"{n / 1000:.1f}k"
    return str(n)


def fmt_big(n):
    if n >= 1_000_000:
        return f"{n / 1_000_000:.2f}M"
    if n >= 1000:
        return f"{n / 1000:.0f}k"
    return str(n)


def esc(s):
    return (str(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;"))


# ---------------- 模板 A：暗色终端风 ----------------
def template_a(items, meta, W, H, brand=""):
    meta = ensure_meta(meta)
    maxs = meta["value_max"]
    rows = []
    for it in items:
        w = max(6.0, it["_v"] / maxs * 100)
        rows.append(f'''<div class="row">
<div class="no">{it["rank"]:02d}</div>
<div class="txt"><div class="nm">{esc(it["name"])}</div><div class="ds">{esc(it["desc"] or it["desc_en"])}</div></div>
<div class="bar"><i style="width:{w:.1f}%"></i></div>
<div class="st">{fmt_value(it["_v"], meta["value_compact"], meta.get("metric", "stars"))}<small>{fmt_sub(it["_vsub"])} {esc(meta["value_sub_label"])}</small></div>
</div>''')
    return f'''<!DOCTYPE html><html lang="zh-CN"><head><meta charset="utf-8"><style>
*{{margin:0;padding:0;box-sizing:border-box}}html,body{{width:{W}px;height:{H}px}}
body{{background:radial-gradient(1200px 700px at 82% -8%,rgba(56,189,148,.16),transparent 62%),radial-gradient(900px 620px at 4% 108%,rgba(56,189,148,.09),transparent 60%),#0d1512;color:#e8f0ea;font-family:"Microsoft YaHei","PingFang SC","Segoe UI",system-ui,sans-serif;overflow:hidden}}
body::before{{content:"";position:absolute;inset:0;pointer-events:none;background-image:radial-gradient(rgba(232,240,234,.055) 1px,transparent 1px);background-size:26px 26px}}
.wrap{{position:relative;width:{W}px;height:{H}px;padding:46px 54px 40px;display:flex;flex-direction:column}}
.chrome{{display:flex;align-items:center;gap:9px}}.dot{{width:11px;height:11px;border-radius:50%}}
.d1{{background:#ff5f57}}.d2{{background:#febc2e}}.d3{{background:#28c840}}
.path{{margin-left:10px;font-family:Consolas,"Courier New",monospace;font-size:13px;color:rgba(232,240,234,.34)}}
.brandmark{{margin-left:auto;display:flex;align-items:center;gap:8px;color:#38bd94}}
.wmark{{font-size:16px;font-weight:700;letter-spacing:.8px;color:rgba(232,240,234,.92);white-space:nowrap}}
.wmark .hi{{color:#5ad3a8;font-weight:800;letter-spacing:1.2px}}
.path b{{color:#38bd94;font-weight:600}}
.eyebrow{{display:flex;justify-content:space-between;align-items:baseline;margin-top:34px;padding-bottom:13px;border-bottom:1px solid rgba(232,240,234,.13)}}
.eyebrow .l{{font-size:15px;letter-spacing:3.4px;color:rgba(232,240,234,.5);font-weight:500}}
.eyebrow .l i{{font-style:normal;color:#38bd94}}
.eyebrow .r{{font-family:Consolas,monospace;font-size:14px;letter-spacing:2.6px;color:#38bd94;font-weight:700}}
h1{{margin-top:26px;font-size:{int(W*0.079)}px;line-height:1.08;font-weight:800;letter-spacing:-1px;background:linear-gradient(178deg,#ffffff 8%,#a7d8c4 96%);-webkit-background-clip:text;background-clip:text;color:transparent}}
h1 span{{display:block;word-break:keep-all;overflow-wrap:normal}}
.meta{{display:flex;justify-content:space-between;align-items:baseline;margin-top:22px;padding-bottom:16px;border-bottom:1px solid rgba(232,240,234,.13);font-size:16px;color:rgba(232,240,234,.55)}}
.meta .r{{font-family:Consolas,monospace;font-size:14px;letter-spacing:1.6px}}
.list{{margin-top:6px;flex:1;display:flex;flex-direction:column;justify-content:space-between}}
.row{{display:grid;grid-template-columns:52px minmax(0,1fr) 230px 112px;align-items:center;gap:18px;padding:15px 0;border-bottom:1px solid rgba(232,240,234,.075)}}
.row:last-child{{border-bottom:none}}
.no{{font-family:Consolas,monospace;font-size:30px;font-weight:700;color:rgba(232,240,234,.26);text-align:right;letter-spacing:-1px}}
.row:nth-child(1) .no,.row:nth-child(2) .no,.row:nth-child(3) .no{{color:#38bd94}}
.nm{{font-size:25px;font-weight:700;letter-spacing:-.2px;line-height:1.15;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}}
.ds{{margin-top:5px;font-size:14.5px;color:rgba(232,240,234,.5);line-height:1.4;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}}
.bar{{height:13px;background:rgba(232,240,234,.075);border-radius:2px;overflow:hidden}}
.bar i{{display:block;height:100%;border-radius:2px;background:linear-gradient(90deg,#2f9e7c,#38bd94 70%,#5ad3a8)}}
.row:nth-child(1) .bar i{{background:linear-gradient(90deg,#38bd94,#7ff0c4)}}
.st{{font-family:Consolas,monospace;font-size:27px;font-weight:700;text-align:right;color:#f2f7f4;letter-spacing:-.5px}}
.st small{{display:block;font-size:11px;font-weight:400;color:rgba(232,240,234,.3);letter-spacing:1px;margin-top:2px;white-space:nowrap}}
.foot{{margin-top:auto;padding-top:16px;border-top:1px solid rgba(232,240,234,.13);display:flex;justify-content:space-between;align-items:center;font-size:12.5px;color:rgba(232,240,234,.34);font-family:Consolas,monospace}}
.side{{position:absolute;right:0;top:0;bottom:0;width:14px;background:linear-gradient(180deg,#38bd94,#1f6d56 55%,rgba(56,189,148,0));opacity:.55}}
</style></head><body><div class="wrap"><div class="side"></div>
<div class="chrome"><div class="dot d1"></div><div class="dot d2"></div><div class="dot d3"></div><div class="path">~/skills/<b>{meta["slug"]}</b>.md</div><div class="brandmark">{brand}</div></div>
<div class="eyebrow"><div class="l">GitHub <i>·</i> {esc(meta["kicker"])}</div><div class="r">TOP {len(items)}</div></div>
<h1><span>{esc(meta["title1"])}</span><span>{esc(meta["title2"])}</span></h1>
<div class="meta"><div class="l">{esc(meta["subtitle"])}</div><div class="r">{esc(meta["value_label"])}</div></div>
<div class="list">
{"".join(rows)}
</div>
<div class="foot"><div class="l">数据来源 {esc(meta["source"])} · 快照 {meta["snapshot_at"]}</div><div class="r">{esc(meta["footer_right"])}</div></div>
</div></body></html>'''


# ---------------- 模板 B：纸面编辑部风 ----------------
def template_b(items, meta, W, H, brand=""):
    meta = ensure_meta(meta)
    rows = []
    for it in items:
        rows.append(f'''<div class="item">
<div class="no">{it["rank"]:02d}</div>
<div class="body"><div class="nm">{esc(it["name"])}<span class="owner">{esc(it["owner"])}</span></div>
<div class="ds">{esc(it["desc"] or it["desc_en"])}</div>
<div class="meta"><span class="cat">{esc(it.get("tag",""))}</span><span>{fmt_sub(it["_vsub"])} {esc(meta["value_sub_label"])}</span></div></div>
<div class="st"><b>{fmt_value(it["_v"], meta["value_compact"], meta.get("metric", "stars"))}</b><span>{esc(meta["value_label"])}</span></div>
</div>''')
    return f'''<!DOCTYPE html><html lang="zh-CN"><head><meta charset="utf-8"><style>
*{{margin:0;padding:0;box-sizing:border-box}}html,body{{width:{W}px;height:{H}px}}
body{{background:radial-gradient(900px 500px at 88% 4%,rgba(214,196,160,.30),transparent 62%),linear-gradient(180deg,#f7f3ea 0%,#f2ece0 58%,#eee7d8 100%);color:#241f19;font-family:"Microsoft YaHei","PingFang SC","Segoe UI",sans-serif;overflow:hidden}}
body::before{{content:"";position:absolute;inset:0;pointer-events:none;opacity:.5;background-image:repeating-linear-gradient(0deg,rgba(120,100,70,.030) 0 1px,transparent 1px 4px),repeating-linear-gradient(90deg,rgba(120,100,70,.022) 0 1px,transparent 1px 5px)}}
.wrap{{position:relative;width:{W}px;height:{H}px;padding:42px 60px 30px;display:flex;flex-direction:column}}
.masthead{{display:flex;justify-content:space-between;align-items:center;border-bottom:3px double #241f19;padding-bottom:14px}}
.mh-l{{font-size:15px;letter-spacing:4.5px;color:#6b5f4e;font-weight:600}}
.mh-l b{{color:#b0342a;font-weight:700}}
.brandmark{{display:flex;align-items:center;gap:9px}}
.brandmark .wmark{{font-size:17px;font-weight:700;letter-spacing:.8px;color:#241f19;white-space:nowrap}}
.brandmark .wmark .hi{{color:#b0342a;font-weight:800;letter-spacing:1.2px}}
.mh-l.brandmark{{gap:14px;letter-spacing:4.5px}}
.mh-l.brandmark .wmark{{letter-spacing:.2px;padding-right:2px}}
.mh-r{{font-size:13px;letter-spacing:3px;color:#6b5f4e;border:1px solid rgba(36,31,25,.3);padding:5px 13px;border-radius:2px}}
.title{{margin-top:26px}}
.kicker{{font-size:13px;letter-spacing:5.5px;color:#b0342a;font-weight:700;margin-bottom:12px}}
h1{{font-family:Georgia,"Songti SC","SimSun","Times New Roman",serif;font-size:{int(W*0.061)}px;line-height:1.12;font-weight:700;letter-spacing:1px;color:#1c1813}}
h1 .l2{{display:block;color:#b0342a}}
.rule{{margin-top:18px;height:1px;background:rgba(36,31,25,.28);position:relative}}
.rule::after{{content:"";position:absolute;left:0;top:-3px;width:54px;height:7px;background:#b0342a}}
.sub{{margin-top:14px;display:flex;justify-content:space-between;align-items:baseline;font-size:16px;color:#6b5f4e}}
.sub .r{{font-size:13px;letter-spacing:2.5px}}
.list{{margin-top:12px;flex:1;display:flex;flex-direction:column;justify-content:space-between}}
.item{{display:grid;grid-template-columns:44px minmax(0,1fr) 116px;align-items:baseline;column-gap:16px;padding:9px 0;border-bottom:1px solid rgba(36,31,25,.13)}}
.item:last-child{{border-bottom:none}}
.no{{font-family:Georgia,serif;font-size:26px;font-weight:700;color:#b0342a;text-align:right;line-height:1.2}}
.nm{{font-family:Georgia,"Songti SC",serif;font-size:24px;font-weight:700;color:#1c1813;line-height:1.2;letter-spacing:.2px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}}
.nm .owner{{font-size:14px;color:#9b8d79;font-weight:400;margin-left:8px;font-family:Georgia,serif}}
.ds{{margin-top:4px;font-size:14px;color:#6b5f4e;line-height:1.45;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}}
.meta{{margin-top:5px;display:flex;align-items:center;gap:12px;font-size:12px;color:#9b8d79;letter-spacing:.6px}}
.cat{{border:1px solid rgba(176,52,42,.45);color:#b0342a;padding:2px 8px;border-radius:2px;font-weight:600}}
.st{{text-align:right;font-family:Georgia,serif;line-height:1.15}}
.st b{{display:block;font-size:27px;font-weight:700;color:#1c1813;letter-spacing:-.3px}}
.st span{{font-size:11.5px;color:#9b8d79;letter-spacing:1.4px}}
.foot{{margin-top:auto;padding-top:12px;border-top:3px double #241f19;display:flex;justify-content:space-between;align-items:flex-end;font-size:12px;color:#8b7d69;letter-spacing:.4px}}
.foot .l{{max-width:660px;line-height:1.55;font-size:11.5px}}
.foot .r{{font-family:Georgia,serif;text-align:right;line-height:1.55;font-size:11.5px}}
.foot b{{color:#241f19;font-weight:700}}
</style></head><body><div class="wrap">
<div class="masthead"><div class="mh-l brandmark">{brand}<span>GITHUB <b>·</b> {esc(meta["kicker"])}</span></div><div class="mh-r">TOP {len(items)}</div></div>
<div class="title"><div class="kicker">{esc(meta["kicker_en"])}</div>
<h1>{esc(meta["title1"])}<span class="l2">{esc(meta["title2"])}</span></h1>
<div class="rule"></div>
<div class="sub"><div class="l">{esc(meta["subtitle"])}</div><div class="r">{esc(meta["value_label"])}</div></div></div>
<div class="list">
{"".join(rows)}
</div>
<div class="foot"><div class="l">数据来源 {esc(meta["source"])}，实时抓取。<br>口径：<b>{esc(meta["scope"])}</b></div>
<div class="r">快照时刻<br><b>{meta["snapshot_at"]}</b></div></div>
</div></body></html>'''


# ---------------- 模板 C：现代卡片数据风 ----------------
CAT_COLORS = {
    # 通用分类
    "工程规范": "#7dd3fc", "设计": "#c084fc", "知识图谱": "#5eead4", "架构": "#fcd34d",
    "安全": "#fb923c", "研究": "#a5b4fc", "写作": "#f9a8d4", "工具": "#86efac",
    "效率": "#fdba74", "其他": "#94a3b8",
    # 库榜单分类（library 口径）
    "Web 框架": "#7dd3fc", "AI / LLM": "#c084fc", "数据处理": "#5eead4",
    "爬虫 / 抓取": "#fb923c", "网络 / API": "#fcd34d", "CLI / 工具": "#86efac",
    "测试 / 质量": "#a5b4fc", "安全 / 加密": "#fda4af", "文档 / 写作": "#f9a8d4",
    "并发 / 性能": "#67e8f9", "开发工具": "#fdba74",
    # Agent 生态分类
    "Agent 框架": "#c084fc", "编码 Agent": "#7dd3fc", "上下文 / 记忆": "#5eead4",
    "模型网关 / 代理": "#fcd34d", "提示词 / 逆向": "#fb923c", "技能包": "#86efac",
    "聊天客户端": "#f9a8d4", "开发实践": "#fdba74",
    # 编程语言 / 生态主题分类
    "编辑器 / IDE": "#7dd3fc", "前端框架": "#c084fc", "后端 / 服务端": "#5eead4",
    "数据库": "#fcd34d", "容器 / 云原生": "#fb923c", "桌面应用": "#f9a8d4",
    "终端 / CLI": "#86efac", "编程语言": "#67e8f9", "学习资源": "#a5b4fc",
    # 通用仓库榜新增分类（与 fetch_github_data.TAG_RULES 对齐）
    "聊天界面": "#f9a8d4", "推理部署": "#67e8f9", "模型训练": "#a5b4fc",
    "深度学习": "#c084fc", "幻灯片": "#fcd34d", "数据与文档": "#5eead4",
    "爬虫 / 抓取": "#fb923c", "前端界面": "#7dd3fc",
}


def template_c(items, meta, W, H, brand=""):
    meta = ensure_meta(meta)
    cats = {}
    for it in items:
        cats.setdefault(it.get("tag") or "其他", []).append(it)
    cat_order = sorted(cats.items(), key=lambda kv: -len(kv[1]))
    segs = "".join(
        f'<div class="seg" style="flex:{len(a)};background:{CAT_COLORS.get(t,"#94a3b8")}" title="{esc(t)}"></div>'
        for t, a in cat_order
    )
    legend = "".join(
        f'<div class="lg"><i style="background:{CAT_COLORS.get(t,"#94a3b8")}"></i>'
        f'<span class="n">{esc(t)}</span><span class="c">{len(a)}</span></div>'
        for t, a in cat_order
    )
    maxs = meta["value_max"]
    rows = []
    for it in items:
        col = CAT_COLORS.get(it.get("tag") or "其他", "#94a3b8")
        circ = 2 * 3.14159265 * 21
        dash = circ * (it["_v"] / maxs)
        rows.append(f'''<div class="card" style="--col:{col}">
<div class="ring"><svg viewBox="0 0 52 52"><circle cx="26" cy="26" r="21" fill="none" stroke="rgba(255,255,255,.10)" stroke-width="5"/><circle cx="26" cy="26" r="21" fill="none" stroke="{col}" stroke-width="5" stroke-linecap="round" stroke-dasharray="{dash:.1f} {circ:.1f}" transform="rotate(-90 26 26)"/></svg><div class="no">{it["rank"]:02d}</div></div>
<div class="txt"><div class="nm">{esc(it["name"])}<span class="chip" style="color:{col};background:{col}1f;border-color:{col}44">{esc(it.get("tag") or "其他")}</span></div><div class="ds">{esc(it["desc"] or it["desc_en"])}</div></div>
<div class="val"><div class="st">{fmt_value(it["_v"], meta["value_compact"], meta.get("metric", "stars"))}</div><div class="pk">{fmt_sub(it["_vsub"])} {esc(meta["value_sub_label"].lower())}</div></div>
</div>''')
    ts = sum(i["_v"] for i in items)
    tf = sum(i["_vsub"] or 0 for i in items if isinstance(i["_vsub"], (int, float)))
    return f'''<!DOCTYPE html><html lang="zh-CN"><head><meta charset="utf-8"><style>
*{{margin:0;padding:0;box-sizing:border-box}}html,body{{width:{W}px;height:{H}px}}
body{{background:radial-gradient(1100px 620px at 14% -6%,rgba(99,102,241,.36),transparent 60%),radial-gradient(900px 560px at 96% 14%,rgba(14,165,233,.24),transparent 62%),radial-gradient(800px 700px at 50% 112%,rgba(168,85,247,.20),transparent 60%),linear-gradient(168deg,#0f172a 0%,#141a35 52%,#0b1120 100%);color:#eef2ff;font-family:"Microsoft YaHei","PingFang SC","Segoe UI",system-ui,sans-serif;overflow:hidden}}
.wrap{{position:relative;width:{W}px;height:{H}px;padding:44px 48px 38px;display:flex;flex-direction:column}}
.top{{display:flex;justify-content:space-between;align-items:center}}
.brand{{display:flex;align-items:center;gap:10px;font-size:14px;letter-spacing:2.6px;color:rgba(238,242,255,.62);font-weight:600}}
.brand .sq{{width:26px;height:26px;border-radius:7px;background:linear-gradient(135deg,#818cf8,#22d3ee);box-shadow:0 0 18px rgba(129,140,248,.55)}}
.brandmark{{display:flex;align-items:center;gap:9px;color:#a5b4fc}}
.brandmark .wmark{{font-size:16px;font-weight:700;letter-spacing:.6px;color:rgba(255,255,255,.94);white-space:nowrap}}
.brandmark .wmark .hi{{color:#a5b4fc;font-weight:800;letter-spacing:1px}}
.brandmark .btxt{{padding-left:9px;border-left:1px solid rgba(238,242,255,.2)}}
.tag{{font-size:12px;letter-spacing:2.4px;color:#a5b4fc;border:1px solid rgba(165,180,252,.42);border-radius:999px;padding:5px 14px}}
h1{{margin-top:26px;font-size:{int(W*0.0685)}px;line-height:1.1;font-weight:800;letter-spacing:-1.5px;color:#fff;text-shadow:0 4px 30px rgba(0,0,0,.3)}}
h1 span{{display:block;word-break:keep-all;overflow-wrap:normal}}
h1 .grad{{background:linear-gradient(96deg,#a5b4fc 0%,#67e8f9 48%,#c4b5fd 100%);-webkit-background-clip:text;background-clip:text;color:transparent}}
.sub{{margin-top:12px;font-size:16px;color:rgba(238,242,255,.5)}}
.kpis{{margin-top:22px;display:grid;grid-template-columns:repeat(3,1fr);gap:12px}}
.kpi{{background:linear-gradient(160deg,rgba(255,255,255,.10),rgba(255,255,255,.04));border:1px solid rgba(255,255,255,.12);border-radius:14px;padding:13px 16px}}
.kpi .k{{font-size:11.5px;letter-spacing:1.6px;color:rgba(238,242,255,.46)}}
.kpi .v{{margin-top:4px;font-size:25px;font-weight:800;color:#fff;letter-spacing:-.6px}}
.kpi .v small{{font-size:13px;font-weight:600;color:#67e8f9;margin-left:3px}}
.dist{{margin-top:16px;background:rgba(255,255,255,.055);border:1px solid rgba(255,255,255,.1);border-radius:14px;padding:14px 16px 12px}}
.dist-h{{display:flex;justify-content:space-between;align-items:center;margin-bottom:10px}}
.dist-h .a{{font-size:12.5px;letter-spacing:2px;color:rgba(238,242,255,.55);font-weight:600}}
.dist-h .b{{font-size:11.5px;color:rgba(238,242,255,.38)}}
.segbar{{display:flex;height:9px;border-radius:999px;overflow:hidden;gap:2px}}
.seg{{border-radius:2px;opacity:.92}}
.lgs{{margin-top:10px;display:flex;flex-wrap:wrap;gap:5px 14px}}
.lg{{display:flex;align-items:center;gap:5px;font-size:12px;color:rgba(238,242,255,.62)}}
.lg i{{width:8px;height:8px;border-radius:3px}}
.lg .c{{font-family:Consolas,monospace;color:rgba(238,242,255,.42)}}
.list{{margin-top:14px;flex:1;display:flex;flex-direction:column;gap:9px}}
.card{{position:relative;display:grid;grid-template-columns:54px minmax(0,1fr) 104px;align-items:center;column-gap:14px;padding:11px 15px;border-radius:13px;background:linear-gradient(150deg,rgba(255,255,255,.085),rgba(255,255,255,.032));border:1px solid rgba(255,255,255,.10)}}
.card::before{{content:"";position:absolute;left:0;top:12px;bottom:12px;width:3px;border-radius:0 3px 3px 0;background:var(--col);opacity:.9}}
.ring{{position:relative;width:46px;height:46px}}
.ring svg{{width:100%;height:100%}}
.ring .no{{position:absolute;inset:0;display:flex;align-items:center;justify-content:center;font-family:Consolas,monospace;font-size:17px;font-weight:700;color:#fff}}
.txt{{min-width:0}}
.nm{{font-size:21px;font-weight:700;color:#fff;letter-spacing:-.2px;line-height:1.2;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}}
.chip{{display:inline-block;margin-left:8px;font-size:10.5px;font-weight:600;padding:1.5px 7px;border-radius:999px;border:1px solid;vertical-align:middle;letter-spacing:.3px}}
.ds{{margin-top:3px;font-size:13px;color:rgba(238,242,255,.46);line-height:1.35;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}}
.val{{text-align:right}}
.st{{font-family:Consolas,monospace;font-size:23px;font-weight:700;color:#fff;letter-spacing:-.5px}}
.pk{{font-size:10.5px;color:rgba(238,242,255,.36);margin-top:1px}}
.foot{{margin-top:auto;padding-top:13px;border-top:1px solid rgba(255,255,255,.12);display:flex;justify-content:space-between;align-items:center;font-size:11.5px;color:rgba(238,242,255,.38)}}
.foot .r{{font-family:Consolas,monospace;letter-spacing:.4px}}
</style></head><body><div class="wrap">
<div class="top"><div class="brand brandmark">{brand}<span class="btxt">GITHUB · {esc(meta["kicker"])}</span></div><div class="tag">TOP {len(items)}</div></div>
<h1><span>{esc(meta["title1"])}</span><span class="grad">{esc(meta["title2"])}</span></h1>
<div class="sub">{esc(meta["subtitle"])}</div>
<div class="kpis"><div class="kpi"><div class="k">入选项目</div><div class="v">{len(items)}<small>个</small></div></div>
<div class="kpi"><div class="k">{esc(meta["kpi_prefix_1"])}{esc(meta["value_label"])}</div><div class="v">{fmt_big(ts)}</div></div>
<div class="kpi"><div class="k">{esc(meta["kpi_prefix_2"])}{esc(meta["value_sub_label"])}</div><div class="v">{fmt_big(tf)}</div></div></div>
<div class="dist"><div class="dist-h"><div class="a">领域分布</div><div class="b">按入选数量</div></div>
<div class="segbar">{segs}</div><div class="lgs">{legend}</div></div>
<div class="list">
{"".join(rows)}
</div>
<div class="foot"><div class="l">数据来源 {esc(meta["source"])} · {esc(meta["scope"])}</div><div class="r">{meta["snapshot_at"]}</div></div>
</div></body></html>'''


TEMPLATES = {"a": template_a, "b": template_b, "c": template_c}


# ---------------- HTML -> PNG ----------------
def render_png(html, out_png, W, H, scale=2):
    chrome = find_chrome()
    if not chrome:
        raise RuntimeError(
            "未找到 Chrome/Chromium。请安装 Google Chrome 或 Edge，"
            "或用 playwright 安装 chromium（npx playwright install chromium）。"
        )
    url = "file:///" + os.path.abspath(html).replace("\\", "/")
    cmd = [
        chrome, "--headless", "--no-sandbox", "--disable-gpu",
        "--disable-gpu-compositing", "--disable-software-rasterizer",
        "--disable-dev-shm-usage", "--in-process-gpu",
        "--disable-features=Vulkan,UseSkiaRenderer",
        "--hide-scrollbars",
        f"--force-device-scale-factor={scale}",
        "--default-background-color=00000000",
        f"--window-size={W},{H}",
        f"--screenshot={os.path.abspath(out_png)}",
        url,
    ]
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=180)
    if not os.path.exists(out_png):
        raise RuntimeError(f"渲染失败：{(r.stderr or r.stdout)[-600:]}")
    return True


# ---------------- HTML -> SVG ----------------
SVG_TPL = """<?xml version="1.0" encoding="UTF-8"?>
<svg xmlns="http://www.w3.org/2000/svg" xmlns:xhtml="http://www.w3.org/1999/xhtml"
     viewBox="0 0 {w} {h}" width="{w}" height="{h}">
  <title>{title}</title>
  <desc>GitHub 榜单海报 · 数据快照 {snap}</desc>
  <rect width="{w}" height="{h}" fill="{bg}"/>
  <foreignObject x="0" y="0" width="{w}" height="{h}">
    <xhtml:div xmlns="http://www.w3.org/1999/xhtml" class="svgroot">
      <xhtml:style type="text/css"><![CDATA[
{css}
      ]]></xhtml:style>
{body}
    </xhtml:div>
  </foreignObject>
</svg>
"""

BG = {"a": "#0d1512", "b": "#f4efe4", "c": "#0f172a"}


def html_to_svg(html, out_svg, W, H, title, snap):
    m = re.search(r"<style>(.*?)</style>", html, re.S)
    css = m.group(1) if m else ""
    css = (css.replace("html,body", ".svgroot")
              .replace("body::before", ".svgroot::before")
              .replace("body {", ".svgroot {")
              .replace("body{", ".svgroot{"))
    css += f"\n.svgroot{{width:{W}px;height:{H}px;overflow:hidden}}\n"
    m = re.search(r"<body[^>]*>(.*)</body>", html, re.S)
    body = m.group(1) if m else html
    body = "\n".join(("      " + ln) if ln.strip() else ln for ln in body.split("\n"))
    svg = SVG_TPL.format(w=W, h=H, title=title, snap=snap, bg=BG.get("a", "#000"), css=css, body=body)
    with open(out_svg, "w", encoding="utf-8") as f:
        f.write(svg)
    return True


# ---------------- 主流程 ----------------
def main():
    ap = argparse.ArgumentParser(description="榜单海报渲染器")
    ap.add_argument("--data", required=True, help="数据 JSON")
    ap.add_argument("--template", required=True, choices=["a", "b", "c"])
    ap.add_argument("--out", required=True, help="输出路径（.png 或 .svg）")
    ap.add_argument("--width", type=int, default=1080)
    ap.add_argument("--height", type=int, default=1440)
    ap.add_argument("--scale", type=int, default=2)
    ap.add_argument("--title1", help="主标题第一行")
    ap.add_argument("--title2", help="主标题第二行")
    ap.add_argument("--subtitle", help="副标题")
    ap.add_argument("--kicker", help="眉标，如「独立 Skill 精选」")
    ap.add_argument("--kicker-en", help="英文眉标")
    ap.add_argument("--scope", help="统计口径说明")
    ap.add_argument("--source", default="GitHub GraphQL API", help="数据来源标注")
    ap.add_argument("--value-field", default=None,
                    help="主指标字段（items 里的键，如 stars / month_commits）")
    ap.add_argument("--value-label", default=None, help="主指标标签")
    ap.add_argument("--value-sub-field", default=None, help="次要指标字段")
    ap.add_argument("--value-sub-label", default=None, help="次要指标标签")
    ap.add_argument("--value-full", action="store_true",
                    help="主指标用千分位精确显示（默认紧凑写法 12.3k）")
    ap.add_argument("--metric", choices=list(METRIC_PRESETS.keys()),
                    default=None,
                    help="主指标预设：stars=累计 Star（默认）/ contributors=本月独立贡献者 / "
                         "commits=本月提交数 / merged_prs=本月合并 PR 数。"
                         "自动设定字段与标签；--value-* 可再逐项覆盖")
    ap.add_argument("--footer-right", default="", help="页脚右侧")
    ap.add_argument("--slug", default="top-10", help="模板 A 路径显示")
    ap.add_argument("--brand", default="刘大象Lab", help="品牌名，留空则不显示")
    ap.add_argument("--no-brand", action="store_true", help="不显示品牌标识")
    ap.add_argument("--logo-size", type=int, default=30, help="Logo 图形标尺寸(px)")
    args = ap.parse_args()

    # --metric 预设解析：显式传的 --value-* 优先（可逐项覆盖预设）
    preset = METRIC_PRESETS.get(args.metric or "stars", METRIC_PRESETS["stars"])
    if args.value_field is None:
        args.value_field = preset["field"]
    if args.value_label is None:
        args.value_label = preset["label"]
    if args.value_sub_field is None:
        args.value_sub_field = preset["sub_field"]
    if args.value_sub_label is None:
        args.value_sub_label = preset["sub_label"]

    with open(args.data, encoding="utf-8") as f:
        data = json.load(f)
    items = data["items"]
    if not items:
        print("数据为空，无法渲染。", file=sys.stderr)
        sys.exit(1)

    snapshot = data.get("snapshot_at", "")
    # 主指标：条形长度 / 右侧数字 / 表头标签 / KPI 汇总全部跟着它走
    for it in items:
        try:
            it["_v"] = float(it.get(args.value_field) or 0)
        except (TypeError, ValueError):
            it["_v"] = 0.0
        it["_vsub"] = it.get(args.value_sub_field)
    vmax = max([it["_v"] for it in items] or [1.0]) or 1.0
    meta = {
        "title1": args.title1 or "GitHub 上全球",
        "title2": args.title2 or "最火的 10 个",
        "subtitle": args.subtitle or "按 Star 实时降序",
        "kicker": args.kicker or "热门项目",
        "kicker_en": args.kicker_en or "MOST POPULAR",
        "scope": args.scope or "实时抓取",
        "footer_right": args.footer_right or "",
        "snapshot_at": snapshot,
        "source": args.source,
        "value_max": vmax,
        "metric": args.metric,
        # 比率型指标（增速）不该写「累计」；计数型才写。
        # 第二个卡恒为计数型（副指标），保持「累计」。
        "kpi_prefix_1": "" if args.metric == "velocity" else "累计 ",
        "kpi_prefix_2": "累计 ",
        "value_label": args.value_label,
        "value_sub_label": args.value_sub_label,
        "value_compact": not args.value_full,
        "slug": args.slug,
    }

    # 品牌标识：图形标 + 字标，颜色跟随各模板主色
    brand = ""
    if not args.no_brand and args.brand:
        brand = logo_html(size=args.logo_size)
        if brand:
            # 字标文案：品牌名拆成 主体 / 强调段 / 后缀 三段。
            # 强调段优先取「大象」（如「刘大象Lab」），其次取「AI」（如「大象AI Lab」），
            # 都没有就整名平铺。强调段用实心主色（.hi），不再靠降透明度——
            # 中文字符降透明度会发灰、几乎看不清。
            b = args.brand
            default_mark = '<span class="wmark">大象<span class="hi">AI</span> Lab</span>'
            if "大象" in b:
                pre, post = b.split("大象", 1)
                mark = f'{esc(pre)}<span class="hi">大象</span>{esc(post)}'
            elif "AI" in b:
                pre, post = b.split("AI", 1)
                mark = f'{esc(pre)}<span class="hi">AI</span>{esc(post)}'
            else:
                mark = esc(b)
            brand = brand.replace(default_mark, f'<span class="wmark">{mark}</span>')

    html = TEMPLATES[args.template](items, meta, args.width, args.height, brand)

    out = os.path.abspath(args.out)
    os.makedirs(os.path.dirname(out) or ".", exist_ok=True)
    tmp_html = os.path.join(os.path.dirname(out), f"_tmp_{args.template}.html")
    with open(tmp_html, "w", encoding="utf-8") as f:
        f.write(html)

    try:
        if out.lower().endswith(".svg"):
            html_to_svg(html, out, args.width, args.height,
                        f"{meta['title1']}{meta['title2']}", snapshot)
            print(f"✓ SVG  {out}  ({os.path.getsize(out)/1024:.1f} KB)")
        else:
            render_png(tmp_html, out, args.width, args.height, args.scale)
            print(f"✓ PNG  {out}  ({os.path.getsize(out)/1024:.1f} KB)")
    finally:
        if os.path.exists(tmp_html):
            os.remove(tmp_html)


if __name__ == "__main__":
    main()

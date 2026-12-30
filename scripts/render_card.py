# -*- coding: utf-8 -*-
"""单项目介绍卡渲染器：三套配色严格对齐榜单的三个主模板，画布同为 1080x1440。

  dark   -> 榜单模板 A「暗色终端风」
  cream  -> 榜单模板 B「纸面编辑部风」
  indigo -> 榜单模板 C「现代卡片数据风」

与榜单主模板的关系
  - 画布尺寸完全一致（1080x1440，输出 2160x2880），可与榜单长图无缝拼接
  - 色值、字阶、装饰件（终端圆点条 / 双线报头 / 玻璃拟态卡）都取自主模板 CSS，
    不是另起一套「接近」的配色

卡片结构按用户决策路径分三层：
  ① 3 秒看懂：编号徽标 / 形态徽标 / 一句话定位 / 能力关键词 / 它替你做什么
  ② 5 分钟能用：怎么装 / 上手第一手 / 适合谁·不适合谁
  ③ 敢不敢用：数据条 / 许可证 / 最后更新

用法
  python render_card.py --data cards.json --outdir out/cards

cards.json 是一个列表，每项字段：
  rank, name, owner, title, form, hosts[], positioning, keywords[],
  capabilities[{t,d}], install, usage, usage_note,
  fit_for[], not_for[], stats[{v,k}], foot_left, foot_right
"""
import html, os, sys

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, SCRIPT_DIR)
import render_poster as RP  # noqa: E402

CSS_A = """
*{margin:0;padding:0;box-sizing:border-box}html,body{width:{W}px;height:{H}px}
body{background:radial-gradient(1200px 700px at 82% -8%,rgba(56,189,148,.16),transparent 62%),radial-gradient(900px 620px at 4% 108%,rgba(56,189,148,.09),transparent 60%),#0d1512;color:#e8f0ea;font-family:"Microsoft YaHei","PingFang SC","Segoe UI",system-ui,sans-serif;overflow:hidden}
body::before{content:"";position:absolute;inset:0;pointer-events:none;background-image:radial-gradient(rgba(232,240,234,.055) 1px,transparent 1px);background-size:26px 26px}
.wrap{position:relative;width:{W}px;height:{H}px;padding:46px 54px 40px;display:flex;flex-direction:column}
.side{position:absolute;right:0;top:0;bottom:0;width:14px;background:linear-gradient(180deg,#38bd94,#1f6d56 55%,rgba(56,189,148,0));opacity:.55}
.chrome{display:flex;align-items:center;gap:9px}.dot{width:11px;height:11px;border-radius:50%}
.d1{background:#ff5f57}.d2{background:#febc2e}.d3{background:#28c840}
.path{margin-left:10px;font-family:Consolas,"Courier New",monospace;font-size:13px;color:rgba(232,240,234,.34)}
.path b{color:#38bd94;font-weight:600}
.brandmark{margin-left:auto;display:flex;align-items:center;gap:8px;color:#38bd94}
.wmark{font-size:16px;font-weight:700;letter-spacing:.8px;color:rgba(232,240,234,.92);white-space:nowrap}
.wmark .hi{color:#5ad3a8;font-weight:800;letter-spacing:1.2px}
.eyebrow{display:flex;justify-content:space-between;align-items:baseline;margin-top:30px;padding-bottom:13px;border-bottom:1px solid rgba(232,240,234,.13)}
.eyebrow .l{font-size:15px;letter-spacing:3.4px;color:rgba(232,240,234,.5);font-weight:500}
.eyebrow .r{font-family:Consolas,monospace;font-size:14px;letter-spacing:2.6px;color:#38bd94;font-weight:700}
.titlerow{display:flex;gap:22px;align-items:center;margin-top:28px}
.rankbox{flex:0 0 auto;width:86px;height:86px;border-radius:10px;border:1px solid rgba(56,189,148,.35);background:rgba(56,189,148,.1);display:flex;flex-direction:column;align-items:center;justify-content:center}
.rnum{font-family:Consolas,monospace;font-size:44px;font-weight:700;line-height:1;color:#5ad3a8}
.rof{font-family:Consolas,monospace;font-size:12px;letter-spacing:1.6px;color:rgba(232,240,234,.34);margin-top:5px}
.repo{font-family:Consolas,monospace;font-size:14px;color:rgba(232,240,234,.42);letter-spacing:.6px}
.repo b{color:rgba(232,240,234,.72);font-weight:600}
h1{margin-top:5px;font-size:54px;line-height:1.08;font-weight:800;letter-spacing:-1px;background:linear-gradient(178deg,#ffffff 8%,#a7d8c4 96%);-webkit-background-clip:text;background-clip:text;color:transparent}
.pos{margin-top:20px;font-size:26px;font-weight:700;line-height:1.45;color:#a7d8c4}
.kws{margin-top:18px;display:flex;gap:9px;flex-wrap:wrap}
.kw{font-size:15px;color:rgba(232,240,234,.75);background:rgba(56,189,148,.12);border:1px solid rgba(56,189,148,.3);border-radius:999px;padding:7px 16px}
.sec{margin-top:32px}
.sect{font-family:Consolas,monospace;font-size:13px;letter-spacing:2.6px;color:#38bd94;margin-bottom:14px;display:flex;align-items:center;gap:9px}
.sect::after{content:"";flex:1;height:1px;background:rgba(232,240,234,.13)}
.cap{display:flex;gap:12px;margin-bottom:17px;align-items:flex-start}
.cn{font-family:Consolas,monospace;font-size:14.5px;font-weight:700;color:#5ad3a8;background:rgba(56,189,148,.13);border-radius:6px;padding:6px 9px;line-height:1.25}
.ctt{font-size:19px;font-weight:700;color:#f2f7f4;line-height:1.4}
.cd{font-size:15.5px;color:rgba(232,240,234,.5);line-height:1.55;margin-top:3px}
.code{background:rgba(0,0,0,.36);border:1px solid rgba(56,189,148,.22);border-radius:10px;padding:15px 17px;margin-bottom:12px}
.cbl{font-family:Consolas,monospace;font-size:12px;letter-spacing:1.4px;color:rgba(56,189,148,.8);margin-bottom:9px}
.cl{display:flex;gap:10px;font-family:Consolas,"Courier New",monospace;font-size:15.5px;line-height:1.72}
.ln{color:rgba(232,240,234,.26);min-width:18px;text-align:right}
.ct{color:#cfe9dc}
.note{font-size:14.5px;color:rgba(232,240,234,.46);line-height:1.55;margin-top:4px}
.two{display:grid;grid-template-columns:1fr 1fr;gap:14px}
.box{border-radius:8px;padding:15px 18px;border:1px solid rgba(232,240,234,.12)}
.box.y{background:rgba(56,189,148,.08);border-color:rgba(56,189,148,.26)}
.box.n{background:rgba(232,240,234,.045)}
.bt{font-size:15px;font-weight:700;margin-bottom:9px;display:flex;align-items:center;gap:7px}
.box.y .bt{color:#5ad3a8}.box.n .bt{color:rgba(232,240,234,.6)}
.box ul{list-style:none}.box li{font-size:14.5px;line-height:1.72;color:rgba(232,240,234,.62);padding-left:14px;position:relative}
.box li::before{content:"·";position:absolute;left:2px;color:#38bd94}
.stats{margin-top:34px;padding-top:20px;border-top:1px solid rgba(232,240,234,.13);display:flex;gap:34px;align-items:flex-end}
.stat .sv{font-family:Consolas,monospace;font-size:25px;font-weight:700;color:#f2f7f4;letter-spacing:-.5px}
.stat .sk{font-size:11.5px;letter-spacing:1px;color:rgba(232,240,234,.3);margin-top:4px;font-family:Consolas,monospace}
.foot{margin-top:15px;display:flex;justify-content:space-between;font-family:Consolas,monospace;font-size:12.5px;color:rgba(232,240,234,.34)}
"""

CSS_B = """
*{margin:0;padding:0;box-sizing:border-box}html,body{width:{W}px;height:{H}px}
body{background:radial-gradient(900px 500px at 88% 4%,rgba(214,196,160,.30),transparent 62%),linear-gradient(180deg,#f7f3ea 0%,#f2ece0 58%,#eee7d8 100%);color:#241f19;font-family:"Microsoft YaHei","PingFang SC","Segoe UI",sans-serif;overflow:hidden}
body::before{content:"";position:absolute;inset:0;pointer-events:none;opacity:.5;background-image:repeating-linear-gradient(0deg,rgba(120,100,70,.030) 0 1px,transparent 1px 4px),repeating-linear-gradient(90deg,rgba(120,100,70,.022) 0 1px,transparent 1px 5px)}
.wrap{position:relative;width:{W}px;height:{H}px;padding:42px 60px 30px;display:flex;flex-direction:column}
.masthead{display:flex;justify-content:space-between;align-items:center;border-bottom:3px double #241f19;padding-bottom:14px}
.mh-l{font-size:15px;letter-spacing:4.5px;color:#6b5f4e;font-weight:600;display:flex;align-items:center;gap:14px}
.brandmark{display:flex;align-items:center;gap:9px;color:#b0342a}
.brandmark .wmark{font-size:17px;font-weight:700;letter-spacing:.8px;color:#241f19;white-space:nowrap}
.brandmark .wmark .hi{color:#b0342a;font-weight:800;letter-spacing:1.2px}
.mh-r{font-size:13px;letter-spacing:3px;color:#6b5f4e;border:1px solid rgba(36,31,25,.3);padding:5px 13px;border-radius:2px}
.kicker{font-size:13px;letter-spacing:5.5px;color:#b0342a;font-weight:700;margin-top:30px;margin-bottom:14px}
.titlerow{display:flex;gap:22px;align-items:flex-end}
.rankbox{flex:0 0 auto;width:86px;height:86px;border:1px solid rgba(176,52,42,.45);background:rgba(176,52,42,.05);border-radius:2px;display:flex;flex-direction:column;align-items:center;justify-content:center}
.rnum{font-family:Georgia,"Songti SC",serif;font-size:44px;font-weight:700;line-height:1;color:#b0342a}
.rof{font-family:Georgia,serif;font-size:13px;letter-spacing:1px;color:#9b8d79;margin-top:5px}
.repo{font-family:Georgia,serif;font-size:15px;color:#9b8d79;letter-spacing:.4px}
.repo b{color:#6b5f4e;font-weight:600}
h1{margin-top:4px;font-family:Georgia,"Songti SC","SimSun","Times New Roman",serif;font-size:54px;line-height:1.12;font-weight:700;letter-spacing:1px;color:#1c1813}
.pos{margin-top:20px;font-family:Georgia,"Songti SC",serif;font-size:26px;font-weight:700;line-height:1.45;color:#b0342a}
.rule{margin-top:18px;height:1px;background:rgba(36,31,25,.28);position:relative}
.rule::after{content:"";position:absolute;left:0;top:-3px;width:54px;height:7px;background:#b0342a}
.kws{margin-top:18px;display:flex;gap:9px;flex-wrap:wrap}
.kw{font-size:15px;color:#6b5f4e;border:1px solid rgba(176,52,42,.45);border-radius:2px;padding:6px 14px}
.sec{margin-top:30px}
.sect{font-size:13.5px;letter-spacing:4.4px;color:#b0342a;font-weight:700;margin-bottom:13px;display:flex;align-items:center;gap:9px}
.sect::after{content:"";flex:1;height:1px;background:rgba(36,31,25,.2)}
.cap{display:flex;gap:12px;margin-bottom:16px;align-items:flex-start}
.cn{font-family:Georgia,serif;font-size:15px;font-weight:700;color:#b0342a;border:1px solid rgba(176,52,42,.4);border-radius:2px;padding:4px 8px;line-height:1.3}
.ctt{font-family:Georgia,"Songti SC",serif;font-size:19px;font-weight:700;color:#1c1813;line-height:1.4}
.cd{font-size:15px;color:#6b5f4e;line-height:1.55;margin-top:3px}
.code{background:rgba(36,31,25,.04);border:1px solid rgba(36,31,25,.17);border-radius:2px;padding:14px 16px;margin-bottom:11px}
.cbl{font-family:Consolas,monospace;font-size:12px;letter-spacing:1.4px;color:#9b8d79;margin-bottom:9px}
.cl{display:flex;gap:10px;font-family:Consolas,"Courier New",monospace;font-size:15.5px;line-height:1.72}
.ln{color:rgba(36,31,25,.28);min-width:18px;text-align:right}
.ct{color:#3b332a}
.note{font-size:14.5px;color:#6b5f4e;line-height:1.55;margin-top:4px}
.two{display:grid;grid-template-columns:1fr 1fr;gap:14px}
.box{border-radius:2px;padding:15px 17px;border:1px solid rgba(36,31,25,.16)}
.box.y{background:rgba(176,52,42,.055);border-color:rgba(176,52,42,.32)}
.box.n{background:rgba(36,31,25,.03)}
.bt{font-size:15px;font-weight:700;margin-bottom:9px;display:flex;align-items:center;gap:7px}
.box.y .bt{color:#b0342a}.box.n .bt{color:#6b5f4e}
.box ul{list-style:none}.box li{font-size:14.5px;line-height:1.72;color:#6b5f4e;padding-left:14px;position:relative}
.box li::before{content:"·";position:absolute;left:2px;color:#b0342a}
.stats{margin-top:34px;padding-top:19px;border-top:1px solid rgba(36,31,25,.16);display:flex;gap:34px;align-items:flex-end}
.stat .sv{font-family:Georgia,serif;font-size:26px;font-weight:700;color:#1c1813}
.stat .sk{font-size:11.5px;letter-spacing:1.2px;color:#9b8d79;margin-top:4px;font-family:Consolas,monospace}
.foot{margin-top:15px;display:flex;justify-content:space-between;font-family:Consolas,monospace;font-size:12px;color:#9b8d79}
"""

CSS_C = """
*{margin:0;padding:0;box-sizing:border-box}html,body{width:{W}px;height:{H}px}
body{background:radial-gradient(1100px 620px at 14% -6%,rgba(99,102,241,.36),transparent 60%),radial-gradient(900px 560px at 96% 14%,rgba(14,165,233,.24),transparent 62%),radial-gradient(800px 700px at 50% 112%,rgba(168,85,247,.20),transparent 60%),linear-gradient(168deg,#0f172a 0%,#141a35 52%,#0b1120 100%);color:#eef2ff;font-family:"Microsoft YaHei","PingFang SC","Segoe UI",system-ui,sans-serif;overflow:hidden}
.wrap{position:relative;width:{W}px;height:{H}px;padding:44px 48px 38px;display:flex;flex-direction:column}
.top{display:flex;justify-content:space-between;align-items:center}
.brandmark{display:flex;align-items:center;gap:9px;color:#a5b4fc}
.brandmark .wmark{font-size:16px;font-weight:700;letter-spacing:.6px;color:rgba(255,255,255,.94);white-space:nowrap}
.brandmark .wmark .hi{color:#a5b4fc;font-weight:800;letter-spacing:1px}
.pills{display:flex;gap:8px;align-items:center}
.form{font-size:12px;letter-spacing:2.4px;color:#a5b4fc;border:1px solid rgba(165,180,252,.42);border-radius:999px;padding:5px 14px}
.hg{font-size:12px;letter-spacing:1.6px;color:rgba(238,242,255,.62);border:1px solid rgba(238,242,255,.16);border-radius:999px;padding:5px 12px}
.titlerow{display:flex;gap:20px;align-items:center;margin-top:28px}
.rankbox{flex:0 0 auto;width:86px;height:86px;border-radius:50%;border:2px solid rgba(129,140,248,.55);background:rgba(129,140,248,.1);display:flex;flex-direction:column;align-items:center;justify-content:center}
.rnum{font-family:Consolas,monospace;font-size:38px;font-weight:800;line-height:1;color:#67e8f9}
.rof{font-family:Consolas,monospace;font-size:11.5px;letter-spacing:1.4px;color:rgba(238,242,255,.45);margin-top:4px}
.repo{font-family:Consolas,monospace;font-size:14px;color:rgba(238,242,255,.45);letter-spacing:.4px}
.repo b{color:rgba(238,242,255,.7);font-weight:600}
h1{margin-top:4px;font-size:52px;line-height:1.12;font-weight:800;letter-spacing:-1.2px;color:#fff;text-shadow:0 4px 30px rgba(0,0,0,.3)}
.pos{margin-top:18px;font-size:25px;font-weight:700;line-height:1.45;background:linear-gradient(96deg,#a5b4fc 0%,#67e8f9 48%,#c4b5fd 100%);-webkit-background-clip:text;background-clip:text;color:transparent}
.kws{margin-top:18px;display:flex;gap:9px;flex-wrap:wrap}
.kw{font-size:15px;color:rgba(238,242,255,.75);background:rgba(129,140,248,.14);border:1px solid rgba(129,140,248,.3);border-radius:999px;padding:7px 15px}
.sec{margin-top:30px}
.sect{font-size:12.5px;letter-spacing:2.4px;color:rgba(238,242,255,.55);font-weight:600;margin-bottom:14px;display:flex;align-items:center;gap:9px}
.sect::after{content:"";flex:1;height:1px;background:rgba(238,242,255,.12)}
.cap{display:flex;gap:12px;margin-bottom:17px;align-items:flex-start}
.cn{font-family:Consolas,monospace;font-size:14.5px;font-weight:700;color:#67e8f9;background:rgba(129,140,248,.16);border-radius:8px;padding:6px 9px;line-height:1.25}
.ctt{font-size:19px;font-weight:700;color:#fff;line-height:1.4}
.cd{font-size:15px;color:rgba(238,242,255,.56);line-height:1.55;margin-top:3px}
.code{background:rgba(255,255,255,.06);border:1px solid rgba(255,255,255,.12);border-radius:16px;padding:15px 17px;margin-bottom:12px}
.cbl{font-size:12px;letter-spacing:1.6px;color:rgba(238,242,255,.46);margin-bottom:9px}
.cl{display:flex;gap:10px;font-family:Consolas,"Courier New",monospace;font-size:15.5px;line-height:1.72}
.ln{color:rgba(238,242,255,.26);min-width:18px;text-align:right}
.ct{color:#dbe4ff}
.note{font-size:14.5px;color:rgba(238,242,255,.5);line-height:1.55;margin-top:4px}
.two{display:grid;grid-template-columns:1fr 1fr;gap:14px}
.box{background:linear-gradient(160deg,rgba(255,255,255,.10),rgba(255,255,255,.04));border:1px solid rgba(255,255,255,.12);border-radius:14px;padding:15px 18px}
.box.n{background:rgba(255,255,255,.04)}
.bt{font-size:15px;font-weight:700;margin-bottom:9px;display:flex;align-items:center;gap:7px}
.box.y .bt{color:#67e8f9}.box.n .bt{color:rgba(238,242,255,.62)}
.box ul{list-style:none}.box li{font-size:14.5px;line-height:1.72;color:rgba(238,242,255,.64);padding-left:14px;position:relative}
.box li::before{content:"·";position:absolute;left:2px;color:#67e8f9}
.stats{margin-top:32px;display:grid;grid-template-columns:repeat(5,1fr);gap:14px}
.stat{background:linear-gradient(160deg,rgba(255,255,255,.10),rgba(255,255,255,.04));border:1px solid rgba(255,255,255,.12);border-radius:14px;padding:15px 17px}
.stat .sv{font-size:26px;font-weight:800;color:#fff;letter-spacing:-.6px}
.stat .sk{font-size:11.5px;letter-spacing:1.6px;color:rgba(238,242,255,.46);margin-top:4px}
.foot{margin-top:16px;display:flex;justify-content:space-between;font-size:12px;color:rgba(238,242,255,.34);font-family:Consolas,monospace}
"""

THEMES = {
    "dark":   dict(name="暗色终端",   css=CSS_A, head="chrome"),
    "cream":  dict(name="纸面编辑部", css=CSS_B, head="masthead"),
    "indigo": dict(name="现代卡片",   css=CSS_C, head="card"),
}


def esc(s):
    return html.escape(str(s or ""))


def code_block(code, label=""):
    lines = code.strip("\n").split("\n")
    body = "\n".join(
        '<div class="cl"><span class="ln">%d</span><span class="ct">%s</span></div>' % (i + 1, esc(l))
        for i, l in enumerate(lines))
    lb = '<div class="cbl">%s</div>' % esc(label) if label else ""
    return '<div class="code">%s%s</div>' % (lb, body)


def brand_html(d):
    brand = RP.logo_html(size=26)
    b = d.get("brand", "刘大象Lab")
    if "大象" in b:
        pre, post = b.split("大象", 1)
        mark = '%s<span class="hi">大象</span>%s' % (esc(pre), esc(post))
    elif "AI" in b:
        pre, post = b.split("AI", 1)
        mark = '%s<span class="hi">AI</span>%s' % (esc(pre), esc(post))
    else:
        mark = esc(b)
    return brand.replace('<span class="wmark">大象<span class="hi">AI</span> Lab</span>',
                          '<span class="wmark">%s</span>' % mark)


def card(d, total, theme, W=1080, H=1440):
    T = THEMES[theme]
    css = T["css"].replace("{W}", str(W)).replace("{H}", str(H))
    brand = brand_html(d)
    hosts = "".join('<span class="hg">%s</span>' % esc(h) for h in d["hosts"])
    kw = "".join('<span class="kw">%s</span>' % esc(k) for k in d["keywords"])
    caps = "".join(
        '<div class="cap"><div class="cn">%02d</div><div><div class="ctt">%s</div>'
        '<div class="cd">%s</div></div></div>' % (i + 1, esc(c["t"]), esc(c["d"]))
        for i, c in enumerate(d["capabilities"]))
    stats = "".join(
        '<div class="stat"><div class="sv">%s</div><div class="sk">%s</div></div>'
        % (esc(s["v"]), esc(s["k"])) for s in d["stats"])
    yes = "".join("<li>%s</li>" % esc(x) for x in d["fit_for"])
    no = "".join("<li>%s</li>" % esc(x) for x in d["not_for"])

    if T["head"] == "chrome":
        head = ('<div class="chrome"><div class="dot d1"></div><div class="dot d2"></div>'
                '<div class="dot d3"></div>'
                '<div class="path">~/skills/<b>%s</b>.md</div>'
                '<div class="brandmark">%s</div></div>'
                '<div class="eyebrow"><div class="l">GitHub · %s</div>'
                '<div class="r">TOP %d / %d</div></div>'
                % (esc(d["name"]), brand, esc(d["form"]), d["rank"], total))
    elif T["head"] == "masthead":
        head = ('<div class="masthead"><div class="mh-l"><div class="brandmark">%s</div>'
                '<span>GITHUB · %s</span></div>'
                '<div class="mh-r">NO.%d / %d</div></div>'
                '<div class="kicker">PROJECT %02d · 单项目速览</div>'
                % (brand, esc(d["form"]), d["rank"], total, d["rank"]))
    else:
        head = ('<div class="top"><div class="brandmark">%s</div>'
                '<div class="pills"><span class="form">%s</span>%s</div></div>'
                % (brand, esc(d["form"]), hosts))

    rule = '<div class="rule"></div>' if theme == "cream" else ""
    side = '<div class="side"></div>' if theme == "dark" else ""

    return ('<!DOCTYPE html><html lang="zh-CN"><head><meta charset="utf-8"><style>%s</style></head>\n'
            '<body><div class="wrap">%s\n%s\n'
            '<div class="titlerow">\n'
            '<div class="rankbox"><div class="rnum">%d</div><div class="rof">/ %d</div></div>\n'
            '<div><div class="repo">%s/<b>%s</b></div>\n'
            '<h1>%s</h1></div></div>\n'
            '<div class="pos">%s</div>\n%s\n<div class="kws">%s</div>\n\n'
            '<div class="sec"><div class="sect">它替你做什么</div>%s</div>\n'
            '<div class="sec"><div class="sect">怎么装</div>%s</div>\n'
            '<div class="sec"><div class="sect">上手第一手</div>%s\n'
            '<div class="note">%s</div></div>\n'
            '<div class="sec"><div class="sect">适合谁</div>\n<div class="two">\n'
            '<div class="box y"><div class="bt">✓ 适合</div><ul>%s</ul></div>\n'
            '<div class="box n"><div class="bt">✗ 不适合</div><ul>%s</ul></div>\n'
            '</div></div>\n\n'
            '<div class="stats">%s</div>\n'
            '<div class="foot"><span>%s</span><span>%s</span></div>\n'
            '</div></body></html>'
            % (css, side, head, d["rank"], total, esc(d["owner"]), esc(d["name"]),
               esc(d["title"]), esc(d["positioning"]), rule, kw, caps,
               code_block(d["install"], d.get("install_label", "Terminal")),
               code_block(d["usage"], d.get("usage_label", "用法")),
               esc(d["usage_note"]), yes, no, stats,
               esc(d["foot_left"]), esc(d["foot_right"])))


def render(cards, outdir, width=1080, height=1440, scale=2):
    os.makedirs(outdir, exist_ok=True)
    outs = []
    total = len(cards)
    for theme in THEMES:
        for d in cards:
            html = card(d, total, theme, width, height)
            base = os.path.join(outdir, theme, "%02d-%s" % (d["rank"], d["name"]))
            os.makedirs(os.path.dirname(base), exist_ok=True)
            with open(base + ".html", "w", encoding="utf-8") as f:
                f.write(html)
            RP.render_png(base + ".html", base + ".png", width, height, scale)
            outs.append(base + ".png")
            print("  ok %-7s %s.png" % (theme, os.path.basename(base)))
    return outs


# ---------------- CLI ----------------
def _sample_cards():
    return [{
        "rank": 1, "name": "demo-skill", "owner": "someone", "title": "demo-skill",
        "form": "SKILL", "hosts": ["Claude Code"],
        "positioning": "一句话说明它替用户做什么",
        "keywords": ["关键词一", "关键词二"],
        "capabilities": [
            {"t": "能力一", "d": "说明一"},
            {"t": "能力二", "d": "说明二"},
            {"t": "能力三", "d": "说明三"},
        ],
        "install": "npx skills add someone/demo-skill",
        "usage": "/demo   # 触发",
        "usage_note": "输出：一份结果。",
        "fit_for": ["适合的人"], "not_for": ["不适合的人"],
        "stats": [{"v": "1.2k", "k": "STAR"}, {"v": "MIT", "k": "许可证"},
                  {"v": "12-30", "k": "最后更新"}],
        "foot_left": "github.com/someone/demo-skill",
        "foot_right": "数据快照 2026-12-30",
    }]


def main():
    import argparse
    import json as _json
    ap = argparse.ArgumentParser(description="单项目介绍卡渲染（三套配色，画布 1080x1440）")
    ap.add_argument("--data", help="卡片数据 JSON（列表）")
    ap.add_argument("--outdir", default="./output/cards", help="输出目录")
    ap.add_argument("--themes", default="", help="只出指定配色，逗号分隔 dark,cream,indigo")
    ap.add_argument("--width", type=int, default=1080)
    ap.add_argument("--height", type=int, default=1440)
    ap.add_argument("--scale", type=int, default=2)
    args = ap.parse_args()

    if args.data:
        with open(args.data, encoding="utf-8") as f:
            cards = _json.load(f)
    else:
        cards = _sample_cards()
    if args.themes:
        keep = {t.strip() for t in args.themes.split(",") if t.strip()}
        THEMES = {k: v for k, v in list(globals()["THEMES"].items()) if k in keep}
    outs = render(cards, args.outdir, args.width, args.height, args.scale)
    print(f"\n✓ 完成 {len(outs)} 张")


if __name__ == "__main__":
    main()

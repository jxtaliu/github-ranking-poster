# -*- coding: utf-8 -*-
"""把一句自然语言解析成抓取 + 渲染所需的参数。

这是「一句话 -> 出图」的入口：用户说的那句话先过这里，
拆成 query / limit / template / 画幅 / 标题等结构化参数。

用法：
  python parse_intent.py "做一张 GitHub 上最火的十个 Skill 的图"
  python parse_intent.py "抓取 claude 相关的热门仓库，做竖版海报" --json
"""
import argparse
import json
import re

# ---------------- 数量词 ----------------
CN_NUM = {
    "一": 1, "两": 2, "二": 2, "三": 3, "四": 4, "五": 5,
    "六": 6, "七": 7, "八": 8, "九": 9, "十": 10,
}

TEMPLATES = {
    "a": "暗色终端风",
    "b": "纸面编辑部风",
    "c": "现代卡片数据风",
}

STYLE_WORDS = {
    "暗色": "a", "深色": "a", "终端": "a", "科技": "a", "程序员": "a", "代码": "a", "代码风": "a",
    "纸质": "b", "纸面": "b", "编辑部": "b", "杂志": "b", "书刊": "b", "文艺": "b", "复古": "b", "衬线": "b",
    "卡片": "c", "现代": "c", "渐变": "c", "数据风": "c", "科技蓝": "c", "仪表盘": "c", "玻璃": "c",
}

ASPECT_WORDS = {
    "竖版": (1080, 1440), "竖屏": (1080, 1440), "3:4": (1080, 1440),
    "横版": (1920, 1080), "横屏": (1920, 1080), "16:9": (1920, 1080),
    "方形": (1080, 1080), "正方形": (1080, 1080), "1:1": (1080, 1080),
}

# 语气词 / 风格词 / 画幅词 —— 抽取 query 时要剔除
STOPWORDS = [
    "做", "画", "生成", "出", "来", "整", "搞", "弄", "帮我", "帮忙", "请",
    "一张", "一个", "一幅", "副", "张", "个", "份", "套", "一下", "一张儿",
    "的", "图", "海报", "海报图", "排行", "排名", "榜单", "列表", "图集",
    "最", "火", "热门", "受欢迎", "高星", "star", "top", "前", "相关", "关于",
    "风格", "样式", "的图", "效果", "感觉",
]
# 风格/画幅描述词（也需从 query 中剔除）
STYLE_TOKENS = list(STYLE_WORDS.keys()) + [
    "竖版", "竖屏", "横版", "横屏", "方形", "正方形", "风格的", "风格",
    "卡片风格", "编辑器风格",
]


def parse_limit(text):
    """抽取数量：'十个' / '10个' / 'top 10' / '前 5'"""
    m = re.search(r"(\d+)\s*(?:个|名|款|条|种|位)?", text)
    if m:
        n = int(m.group(1))
        if 3 <= n <= 30:
            return n
    m = re.search(r"top\s*(\d+)", text, re.I)
    if m:
        n = int(m.group(1))
        if 3 <= n <= 30:
            return n
    m = re.search(r"前\s*([一二三四五六七八九十\d]+)", text)
    if m:
        s = m.group(1)
        if s.isdigit():
            n = int(s)
        else:
            n = CN_NUM.get(s, 0)
            if s == "十":
                n = 10
        if 3 <= n <= 30:
            return n
    # 中文数字个数，如「十个」「二十个」
    m = re.search(r"([一二三四五六七八九十]+)个", text)
    if m:
        s = m.group(1)
        n = CN_NUM.get(s, 10 if s == "十" else 0)
        if 3 <= n <= 30:
            return n
    return 10


def parse_template(text):
    for k, v in STYLE_WORDS.items():
        if k in text:
            return v
    # 显式指定 a/b/c
    m = re.search(r"模板\s*([abc])\b", text, re.I)
    if m:
        return m.group(1).lower()
    return None


def parse_aspect(text):
    for k, v in ASPECT_WORDS.items():
        if k.lower() in text.lower():
            return v
    # 「横向的」「竖着的」等口语表达
    if re.search(r"横向|横着|宽幅|宽屏", text):
        return (1920, 1080)
    if re.search(r"竖向|竖着|长图", text):
        return (1080, 1440)
    return None


def _clean_query(q):
    """从候选关键词里剔除语气词与风格词。"""
    q = q.strip(" 　的,，。.:：-—_")
    # 去掉风格/画幅短语
    for tok in sorted(STYLE_TOKENS, key=len, reverse=True):
        q = q.replace(tok, " ")
    # 去掉语气词（按长度倒序，避免"一个"被"个"先吃掉）
    for sw in sorted(STOPWORDS, key=len, reverse=True):
        q = q.replace(sw, " ")
    # 去掉残留的纯数字（数量词已被 limit 单独处理）
    q = re.sub(r"\b\d+\b", " ", q)
    q = re.sub(r"\s+", " ", q).strip(" 　,，。.")
    return q


def parse_query(text):
    """抽取搜索关键词。"""
    # 1. 显式引号 —— 最可靠
    m = re.search(r"[「\"'“](.+?)[」\"'”]", text)
    if m:
        q = _clean_query(m.group(1))
        if q:
            return q
    # 2. 「GitHub 上的 xxx」/「关于 xxx 的」
    m = re.search(r"(?:上的|关于|跟|和)\s*([^的，。,\.]{2,24}?)\s*(?:的|相关|排行|榜单|top|前)", text, re.I)
    if m:
        q = _clean_query(m.group(1))
        if q:
            return q
    # 3. 「xxx 排行/榜单/top N」—— 取「排行/榜单/top」之前那段
    m = re.search(r"([A-Za-z一-鿿][\w\s\-.+#]{1,30}?)\s*(?:排行|榜单|top\s*\d*|前\s*\d+)", text, re.I)
    if m:
        q = _clean_query(m.group(1))
        if q:
            return q
    # 4. 「最火的 xxx」/「最火的十个 xxx」
    m = re.search(r"最(?:火|热门|受欢迎|高星)\s*(?:的\s*)?(?:[一二三四五六七八九十\d]+\s*个?\s*)?([^的，。,\.]{2,24}?)(?=的|图|海报|榜|排行|榜单|，|,|$)", text)
    if m:
        q = _clean_query(m.group(1))
        if q:
            return q
    # 5. 兜底：英文词组
    m = re.search(r"\b([a-zA-Z][a-zA-Z0-9\-_+]{2,}(?:\s+[a-zA-Z][a-zA-Z0-9\-_+]{2,}){0,2})\b", text)
    if m:
        return m.group(1).strip()
    return "GitHub 热门"


def parse_title(text, limit):
    """从话里提取标题关键词，否则留空由调用方给默认标题。"""
    m = re.search(r"标题(?:是|叫|为|写|用|叫作)?\s*[「\"'“”]?\s*([^「」\"'“”，。,\.]{2,20})", text)
    if m:
        t = m.group(1).strip()
        if t:
            return t, ""
    # 「做一张 xxx 的图」-> xxx 作为标题（排除画幅/风格词）
    m = re.search(r"做(?:一张|个|幅)?\s*([^的]{2,20}?)\s*的?\s*(?:图|海报|榜单|排行)", text)
    if m:
        t = m.group(1).strip()
        # 剔除纯风格/画幅词
        if t and len(t) >= 2 and not any(tok in t for tok in STYLE_TOKENS):
            return t, ""
    return "", ""


def parse(text):
    text = text.strip()
    limit = parse_limit(text)
    template = parse_template(text)
    aspect = parse_aspect(text)
    query = parse_query(text)
    t1, t2 = parse_title(text, limit)

    result = {
        "query": query,
        "limit": limit,
        "template": template,
        "width": aspect[0] if aspect else 1080,
        "height": aspect[1] if aspect else 1440,
        "title_hint": t1,
        "raw": text,
        "confidence": "high" if (template or aspect or t1) else "medium",
    }
    return result


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("text", help="用户的一句话")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()
    r = parse(args.text)
    if args.json:
        print(json.dumps(r, ensure_ascii=False, indent=2))
    else:
        for k, v in r.items():
            print(f"{k:12}: {v}")
        if r["template"]:
            print(f"{'':12}  -> 模板 {r['template']}（{TEMPLATES[r['template']]}）")


if __name__ == "__main__":
    main()

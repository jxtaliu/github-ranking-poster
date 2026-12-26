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

# ---------------- 主题榜识别 ----------------
# 「X 相关的仓库」「X 生态的项目」这类需求，要用主题过滤而不是关键词搜。
#
# 策略说明：不同主题在 GitHub 上的标签质量差别很大，不能一刀切用 topic：
#   - topic 干净的（claude、rust、react…）用 topic 搜索 + must-mention 过滤
#   - topic 被污染的（cursor 被泛化成「AI 编辑器」）改用关键词搜 in:name/description
#   - 主题本身就是某个产品（cursor、vscode）用 product 策略，直接搜名字
#
# 格式：主题 -> (搜索策略, 搜索词, 必须提及的关键词, 中文标签)
THEME_REGISTRY = {
    # —— topic 质量好的：走 topic + must-mention ——
    "claude":      ("topic", "topic:claude",      ["claude", "anthropic"], "Claude"),
    "anthropic":   ("topic", "topic:anthropic",   ["anthropic", "claude"], "Anthropic"),
    "openai":      ("topic", "topic:openai",      ["openai"], "OpenAI"),
    "chatgpt":     ("topic", "topic:chatgpt",     ["chatgpt", "openai"], "ChatGPT"),
    "langchain":   ("topic", "topic:langchain",   ["langchain"], "LangChain"),
    "llm":         ("topic", "topic:llm",         ["llm", "language model"], "LLM"),
    "rag":         ("topic", "topic:rag",         ["rag", "retrieval"], "RAG"),
    "agents":      ("topic", "topic:ai-agents",   ["agent"], "Agent"),
    "mcp":         ("topic", "topic:mcp",         ["mcp", "model context protocol"], "MCP"),
    "neovim":      ("topic", "topic:neovim",      ["neovim", "nvim"], "Neovim"),
    "rust":        ("topic", "topic:rust",        ["rust"], "Rust"),
    "python":      ("topic", "topic:python",      ["python"], "Python"),
    "golang":      ("topic", "topic:go",          ["golang"], "Go"),
    "typescript":  ("topic", "topic:typescript",  ["typescript"], "TypeScript"),
    "react":       ("topic", "topic:react",       ["react"], "React"),
    "vue":         ("topic", "topic:vue",         ["vue"], "Vue"),
    "svelte":      ("topic", "topic:svelte",      ["svelte"], "Svelte"),
    "remix":       ("topic", "topic:remix",       ["remix"], "Remix"),
    "fastapi":     ("topic", "topic:fastapi",     ["fastapi"], "FastAPI"),
    "flask":       ("topic", "topic:flask",       ["flask"], "Flask"),
    "tailwind":    ("topic", "topic:tailwindcss", ["tailwind"], "Tailwind CSS"),
    "electron":    ("topic", "topic:electron",    ["electron"], "Electron"),
    "prompt":      ("topic", "topic:prompt-engineering", ["prompt"], "提示词工程"),
    "docker":      ("topic", "topic:docker",      ["docker"], "Docker"),
    "kubernetes":  ("topic", "topic:kubernetes",  ["kubernetes", "k8s"], "Kubernetes"),
    "postgres":    ("topic", "topic:postgresql",  ["postgres"], "PostgreSQL"),
    "tensorflow":  ("topic", "topic:tensorflow",  ["tensorflow"], "TensorFlow"),
    "pytorch":     ("topic", "topic:pytorch",     ["pytorch"], "PyTorch"),
    "playwright":  ("topic", "topic:playwright",  ["playwright"], "Playwright"),
    "supabase":    ("topic", "topic:supabase",    ["supabase"], "Supabase"),
    "vercel":      ("topic", "topic:vercel",      ["vercel"], "Vercel"),
    "nextjs":      ("topic", "topic:nextjs",      ["next.js", "nextjs"], "Next.js"),
    # —— 注意：有些知名产品故意不收录 ——
    # cursor：Cursor 编辑器是闭源商业产品，GitHub 上没有官方仓库。
    #   搜 "cursor" 命中的是「光标」语义（vim-multiple-cursors）和各种第三方集成，
    #   topic:cursor 也被泛化成「AI 编辑器」。做这种榜单只会给出误导性结果，故不收录。
    # vscode：VS Code 本体是闭源的 microsoft/vscode（仓库里只有构建脚本），
    #   按描述过滤会把一堆第三方插件顶上来，同样误导，故不收录。
}

# 制作类领域（PPT/海报/视频/图片/网页/文档/图表）—— 要用 domain-skill 口径
DOMAIN_THEMES = {
    "ppt": ("ppt", "幻灯片", "演示文稿", "pptx", "slide"),
    "poster": ("poster", "海报", "flyer", "banner"),
    "video": ("视频", "video", "短片"),
    "image": ("图片", "图像", "image"),
    "website": ("网页", "网站", "website", "webpage"),
    "document": ("文档", "document", "docx"),
    "chart": ("图表", "可视化", "chart", "dataviz"),
    "audio": ("音频", "声音", "语音", "配音", "music", "podcast", "sound",
              "tts", "audio", "voice", "speech"),
}


def detect_domain(text, query):
    """识别「XX 制作类」需求。

    典型说法：
      - 「10 个最火的 PPT 制作 Skill」—— 要 Skill 形态
      - 「最火的10大制作音频项目」—— 只要是该项目领域的开源项目

    识别到后：若话里提到 skill/技能，走 domain-skill 口径（还要 Skill 形态）；
    只说「项目/工具/库」，则走通用 repo 口径（不要求 Skill 形态）。
    """
    blob = (text + " " + (query or "")).lower()
    skill_word = any(k in blob for k in ("skill", "skills", "技能"))
    # 「项目/工具/库/应用」表示不限定 Skill 形态
    loose = any(k in blob for k in ("项目", "工具", "库", "应用", "仓库",
                                    "project", "tool", "library", "app"))
    if not (skill_word or loose):
        return None
    for dom, keys in DOMAIN_THEMES.items():
        for k in keys:
            if k in blob:
                return {"domain": dom, "skill_only": skill_word and not loose,
                        "label": {
                            "ppt": "PPT 制作", "poster": "海报制作",
                            "video": "视频制作", "image": "图片制作",
                            "website": "网页制作", "document": "文档制作",
                            "chart": "图表制作", "audio": "音频制作"}[dom]}
    return None


# 中文别名 -> 主题键。用户说中文时也能命中主题表。
THEME_ALIASES = {
    "提示词": "prompt", "提示工程": "prompt", "prompt": "prompt",
    "大模型": "llm", "语言模型": "llm",
    "智能体": "agents", "代理": "agents",
    "码农": "vscode", "编辑器": "vscode",
    "脚手架": "remix", "全栈": "remix",
    "容器": "docker", "云原生": "kubernetes",
    "数据库": "postgres",
    "爬虫": "playwright", "浏览器自动化": "playwright",
    "深度学习": "pytorch", "机器学习": "pytorch",
    "前端框架": "react", "组件库": "react",
    "桌面应用": "electron", "跨平台": "electron",
    "命令行": "neovim", "终端": "neovim",
    "原子样式": "tailwind",
    "类型检查": "typescript", "类型系统": "typescript",
}


def _match_theme_key(q):
    """在 query 里找主题键，支持中文别名。返回 (key, 命中长度) 或 (None, 0)。"""
    best = None
    best_len = 0
    # 先查主题表本身（取最长匹配）
    for key in sorted(THEME_REGISTRY.keys(), key=len, reverse=True):
        if key in q and len(key) > best_len:
            best, best_len = key, len(key)
    # 再查中文别名
    for alias, key in sorted(THEME_ALIASES.items(), key=lambda kv: len(kv[0]), reverse=True):
        if alias in q and len(alias) > best_len and key in THEME_REGISTRY:
            best, best_len = key, len(alias)
    return best, best_len


# 判定「这是主题榜需求」的信号词
THEME_INTENT_WORDS = ["相关", "生态", "有关", "主题", "相关项目", "相关仓库", "相关工具"]


def detect_theme(text, query):
    """识别主题榜意图。

    返回 dict: {topic, must_mention, label} 或 None。

    判定逻辑：
      1. query 里的词能命中 THEME_REGISTRY 的某个主题键
      2. 且句子里出现「相关/生态」这类主题意图词，或 query 本身就是纯主题词
    """
    q = (query or "").lower().strip()
    # 命中主题表或中文别名（取最长匹配，避免 claude 抢 anthropic）
    hit, _ = _match_theme_key(q)
    if not hit:
        return None
    # 是否为主题意图
    low = text.lower()
    intent = any(w in low for w in THEME_INTENT_WORDS)
    # query 几乎就是主题词本身时也算主题榜（"最火的 claude 项目" -> query="claude 项目"）
    # 中文别名场景：query 里含别名 + 少量修饰词也算
    alias_hit = any(a in q for a, k in THEME_ALIASES.items() if k == hit)
    pure = (q == hit or q == THEME_REGISTRY[hit][3].lower()
            or re.fullmatch(rf"{re.escape(hit)}\s*\S{{0,4}}", q) is not None
            or (alias_hit and len(q) <= len(hit) + 6))
    if not (intent or pure):
        return None
    # 「X 库 / X 框架」这类要走 library 口径，不走主题榜。
    # 要求 query 以库/框架类词结尾 —— "react 生态的库"说的是生态，不是库清单。
    if re.search(r"(库|框架|library|framework|package|sdk)s?$", q, re.I):
        return None
    strategy, search, must, label = THEME_REGISTRY[hit]
    return {"key": hit, "strategy": strategy, "topic": search,
            "must_mention": must, "label": label}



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
    theme = detect_theme(text, query)
    domain_theme = detect_domain(text, query)

    # query 抽取失败时，用主题表反查（中文主题词常被 query 正则漏掉）
    if not theme:
        hit, _ = _match_theme_key(text.lower())
        if hit:
            strategy, search, must, label = THEME_REGISTRY[hit]
            # 库/框架类需求要走 library 口径，不走主题榜。
            # 判定：query 末尾是「库/框架」类词，或 query 含 library/framework。
            # 「react 生态的库」说的是生态不是库清单，所以要求 query 以库/框架结尾。
            lib_tail = re.search(r"(库|框架|library|framework|package|sdk)s?$",
                                 (query or "").lower(), re.I)
            if not lib_tail:
                if any(w in text for w in THEME_INTENT_WORDS) or \
                   re.search(rf"{re.escape(hit)}", text, re.I):
                    theme = {"key": hit, "strategy": strategy, "topic": search,
                             "must_mention": must, "label": label}
                    # 注意：不要覆盖 query —— 原 query 可能是更精确的
                    # 组合词（如 "python 机器学习库"），主流程会按 theme 自行取 topic。

    result = {
        "query": query,
        "limit": limit,
        "template": template,
        "width": aspect[0] if aspect else 1080,
        "height": aspect[1] if aspect else 1440,
        "title_hint": t1,
        "raw": text,
        "confidence": "high" if (template or aspect or t1) else "medium",
        # 主题榜信息（有值时应改用 topic 搜索 + must-mention 过滤）
        "theme": theme["key"] if theme else "",
        "theme_topic": theme["topic"] if theme else "",
        "theme_must_mention": ",".join(theme["must_mention"]) if theme else "",
        "theme_label": theme["label"] if theme else "",
        # 制作类主题（PPT/海报/视频…）
        "domain": domain_theme["domain"] if domain_theme else "",
        "domain_label": domain_theme["label"] if domain_theme else "",
        "domain_skill_only": domain_theme.get("skill_only", True) if domain_theme else False,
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

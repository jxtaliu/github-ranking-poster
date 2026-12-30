# -*- coding: utf-8 -*-
"""补写单项目介绍卡的中文文案。

三种模式（不绑定任何一家服务）：

  llm      直接调 OpenAI 兼容接口批量生成
           --backend llm --base-url https://api.example.com/v1 --model xxx
           （凭据取 OPENAI_API_KEY / --api-key 环境变量）

  prompts  导出待填提示词（Markdown），拿到任意 LLM / 对话里跑，
           把返回的 JSON 存成 responses.json 后用 merge 模式回填
           --backend prompts --out prompts.md

  merge    把 responses.json 里的文案合并回 cards.json，并做字段校验
           --backend merge --responses responses.json --out cards_filled.json

被补写的字段（cards.json 里以【待补】开头的）：
  positioning      一句话定位（≤24 字，必须带用户角色）
  capabilities     它替你做什么（3 条：t=小标题，d=一句话说明）
  fit_for          适合谁（2 条）
  not_for          不适合谁（2 条）
  usage            上手第一手（一条真实命令）
  usage_note       输出是什么
"""
import argparse
import json
import os
import re
import sys

TODO = "【待补】"

PROMPT_TMPL = """你正在为一张「开源项目介绍卡」写中文文案。读者是**想用这个项目的开发者**，
目标是让他 5 秒内看懂「这是什么、我用得上吗、怎么装上、第一步怎么走」。

项目：{name}（仓库 {repo}）
{desc_line}
形态：{form}　适配：{hosts}
能力关键词：{keywords}
{readme_hint}

请只输出一个 JSON 对象（不要 markdown 代码块），字段如下：
{{
  "positioning": "≤24 字的一句话定位，必须包含用户角色，形如「给 X 做 Y 的 Z」",
  "capabilities": [
    {{"t": "小标题，可用命令名开头（≤16 字）", "d": "一句话说明它具体做什么（≤40 字）"}},
    {{"t": "...", "d": "..."}},
    {{"t": "...", "d": "..."}}
  ],
  "fit_for": ["适合的人（具体到场景）", "..."],
  "not_for": ["不适合的人（具体到场景）", "..."],
  "usage": "上手第一手：一条真实可执行的命令或提示词",
  "usage_note": "输出是什么（一句话）"
}}

要求：
- 全部中文，除命令本身
- 不吹嘘、不写营销词、不确定的地方不要编
- not_for 要写得具体（比 fit_for 更有用）
{extra}
"""


def get_readme_hint(repo, limit=1200):
    """尝试读 README 摘要（需要 token；失败就跳过）。"""
    try:
        import base64
        import subprocess
        import urllib.request
        token = ""
        for k in ("GITHUB_TOKEN", "GH_TOKEN"):
            v = os.environ.get(k)
            if v:
                token = v.strip()
                break
        if not token:
            r = subprocess.run(["gh", "auth", "token"], capture_output=True, text=True, timeout=15)
            token = (r.stdout or "").strip()
        if not token:
            return ""
        req = urllib.request.Request(
            "https://api.github.com/repos/%s/readme" % repo,
            headers={"Authorization": "Bearer " + token,
                     "Accept": "application/vnd.github+json",
                     "User-Agent": "github-ranking-poster"})
        with urllib.request.urlopen(req, timeout=40) as resp:
            data = json.loads(resp.read().decode())
        text = base64.b64decode(data["content"]).decode("utf-8", "replace")
        text = re.sub(r"```.*?```", " ", text, flags=re.S)
        text = re.sub(r"[#*`>|]", " ", text)
        text = re.sub(r"\s+", " ", text).strip()
        return text[:limit]
    except Exception:
        return ""


def build_prompt(card, readme_hint=""):
    return PROMPT_TMPL.format(
        name=card.get("name", ""), repo=card.get("foot_left", "").replace("github.com/", ""),
        desc_line=("项目自述：" + card.get("_desc_en", "")) if card.get("_desc_en") else "",
        form=card.get("form", ""), hosts="、".join(card.get("hosts", []) or []) or "—",
        keywords="、".join(card.get("keywords", []) or []) or "—",
        readme_hint=("README 摘要：" + readme_hint) if readme_hint else "",
        extra=("安装命令（README 原文）：\n" + card.get("install", "")) if card.get("install") and not card.get("install", "").startswith(TODO) else "",
    )


def call_llm(prompt, base_url, model, api_key, timeout=90):
    import urllib.request
    body = json.dumps({
        "model": model,
        "messages": [{"role": "user", "content": prompt}],
        "temperature": 0.4,
    }).encode()
    req = urllib.request.Request(
        base_url.rstrip("/") + "/chat/completions", data=body,
        headers={"Authorization": "Bearer " + api_key,
                 "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        data = json.loads(r.read().decode())
    return data["choices"][0]["message"]["content"]


def parse_json(text):
    """从模型返回里抠出 JSON（容忍 ``` 包裹和前后杂句）。"""
    if not text:
        return None
    t = text.strip()
    t = re.sub(r"^```(?:json)?\s*|\s*```$", "", t, flags=re.S).strip()
    try:
        return json.loads(t)
    except Exception:
        pass
    m = re.search(r"\{.*\}", t, re.S)
    if m:
        try:
            return json.loads(m.group(0))
        except Exception:
            return None
    return None


def apply_answer(card, ans):
    """把模型返回的文案合并进卡片；只覆盖仍是【待补】的字段。"""
    changed = []
    if not isinstance(ans, dict):
        return changed
    pos = ans.get("positioning")
    if pos and str(card.get("positioning", "")).startswith(TODO):
        card["positioning"] = str(pos).strip()
        changed.append("positioning")
    caps = ans.get("capabilities")
    if isinstance(caps, list) and caps:
        for i, c in enumerate(caps[:3]):
            if not isinstance(c, dict):
                continue
            while len(card["capabilities"]) <= i:
                card["capabilities"].append({"t": TODO, "d": TODO})
            tgt = card["capabilities"][i]
            if str(tgt.get("t", "")).startswith(TODO) and c.get("t"):
                tgt["t"] = str(c["t"]).strip()
                changed.append(f"capabilities[{i}].t")
            if str(tgt.get("d", "")).startswith(TODO) and c.get("d"):
                tgt["d"] = str(c["d"]).strip()
                changed.append(f"capabilities[{i}].d")
    for key in ("fit_for", "not_for"):
        vals = ans.get(key)
        if isinstance(vals, list) and vals:
            cur = card.get(key) or []
            for i, v in enumerate(vals[:2]):
                while len(cur) <= i:
                    cur.append(TODO)
                if str(cur[i]).startswith(TODO):
                    cur[i] = str(v).strip()
                    changed.append(f"{key}[{i}]")
            card[key] = cur
    for key in ("usage", "usage_note"):
        v = ans.get(key)
        if v and str(card.get(key, "")).startswith(TODO):
            card[key] = str(v).strip()
            changed.append(key)
    return changed


def count_todo(cards):
    n = 0
    for c in cards:
        if str(c.get("positioning", "")).startswith(TODO):
            n += 1
        for x in c.get("capabilities", []):
            if str(x.get("t", "")).startswith(TODO) or str(x.get("d", "")).startswith(TODO):
                n += 1
        for key in ("fit_for", "not_for"):
            n += sum(1 for v in c.get(key, []) if str(v).startswith(TODO))
        for key in ("usage", "usage_note", "install"):
            if str(c.get(key, "")).startswith(TODO):
                n += 1
    return n


def main():
    ap = argparse.ArgumentParser(description="补写介绍卡中文文案")
    ap.add_argument("--cards", required=True, help="cards.json（骨架）")
    ap.add_argument("--out", required=True, help="输出")
    ap.add_argument("--backend", default="prompts", choices=["llm", "prompts", "merge"])
    ap.add_argument("--responses", help="merge 模式：模型返回的 JSON（列表或 {repo: {...}}）")
    ap.add_argument("--base-url", default=os.environ.get("OPENAI_BASE_URL", "https://api.openai.com/v1"))
    ap.add_argument("--model", default=os.environ.get("OPENAI_MODEL", "gpt-4o-mini"))
    ap.add_argument("--api-key", default=os.environ.get("OPENAI_API_KEY", ""))
    ap.add_argument("--readme", action="store_true", help="附上 README 摘要作为上下文")
    args = ap.parse_args()

    with open(args.cards, encoding="utf-8") as f:
        cards = json.load(f)

    if args.backend == "prompts":
        blocks = ["# 介绍卡文案待填清单\n",
                  "每个项目一段提示词，复制到任意 LLM / 对话里跑，"
                  "把返回的 JSON 汇总成 `responses.json`（数组或 {\"repo\": {...}}）后用 merge 回填。\n"]
        for c in cards:
            hint = get_readme_hint(c["foot_left"].replace("github.com/", "")) if args.readme else ""
            blocks.append("## %d. %s\n\n```\n%s\n```\n" % (
                c["rank"], c["foot_left"], build_prompt(c, hint)))
        with open(args.out, "w", encoding="utf-8", newline="\n") as f:
            f.write("\n".join(blocks))
        print(f"✓ 导出 {len(cards)} 段提示词 -> {args.out}")
        print("  把 LLM 返回的 JSON 存成 responses.json，再跑 --backend merge 回填")
        return

    if args.backend == "llm":
        if not args.api_key:
            raise SystemExit("需要 --api-key 或环境变量 OPENAI_API_KEY")
        for c in cards:
            hint = get_readme_hint(c["foot_left"].replace("github.com/", "")) if args.readme else ""
            ans = parse_json(call_llm(build_prompt(c, hint), args.base_url, args.model, args.api_key))
            if not ans:
                print("  ! %s 未取到 JSON，跳过" % c["foot_left"])
                continue
            changed = apply_answer(c, ans)
            print("  ✓ %-42s 补写 %d 处" % (c["foot_left"], len(changed)))
    else:  # merge
        if not args.responses:
            raise SystemExit("merge 模式需要 --responses")
        with open(args.responses, encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, dict):
            table = data
        else:
            table = {c["foot_left"].replace("github.com/", ""): a for c, a in zip(cards, data)}
        for c in cards:
            key = c["foot_left"].replace("github.com/", "")
            ans = table.get(key) or table.get(c["name"]) or table.get(str(c["rank"]))
            if not ans:
                continue
            changed = apply_answer(c, ans)
            if changed:
                print("  ✓ %-42s 合并 %d 处" % (c["foot_left"], len(changed)))

    with open(args.out, "w", encoding="utf-8", newline="\n") as f:
        json.dump(cards, f, ensure_ascii=False, indent=2)
    left = count_todo(cards)
    print(f"✓ 写出 -> {args.out}（剩余待补 {left} 处）")


if __name__ == "__main__":
    main()

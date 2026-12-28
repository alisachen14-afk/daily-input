import json
import os
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path
import requests
import xml.etree.ElementTree as ET

def fetch_bbc_6min_episodes(limit=15):
    rss_url = "https://podcasts.files.bbci.co.uk/p02pc9tn.rss"
    try:
        r = requests.get(rss_url, timeout=20)
        r.raise_for_status()
        root = ET.fromstring(r.content)
        episodes = []
        for item in root.findall("./channel/item")[:limit]:
            title = (item.findtext("title") or "").strip()
            link = (item.findtext("link") or "").strip()
            pub_date = (item.findtext("pubDate") or "").strip()[:16]
            desc = (item.findtext("description") or "").strip()[:180]
            if title and link:
                episodes.append(f"- 期名: {title} | 日期: {pub_date} | 链接: {link} | 简介: {desc}")
        return "\n".join(episodes)
    except Exception as e:
        print("抓取 BBC RSS 失败，将使用默认模式:", e)
        return ""

DATA_FILE = Path("data.json")
API_KEY = os.environ.get("GEMINI_API_KEY", "").strip()
MANUAL_SESSION = os.environ.get("MANUAL_SESSION", "auto").strip().lower()

if not API_KEY:
    raise RuntimeError("缺少环境变量 GEMINI_API_KEY，请在 GitHub Secrets 中配置。")

# 使用北京时间 (UTC+8) 确定日期和时段
BJT = timezone(timedelta(hours=8))
now_bjt = datetime.now(BJT)
today_str = now_bjt.strftime("%Y-%m-%d")

if MANUAL_SESSION in ("morning", "noon", "evening"):
    session = MANUAL_SESSION
else:
    hour = now_bjt.hour
    if 5 <= hour < 11:
        session = "morning"
    elif 11 <= hour < 17:
        session = "noon"
    else:
        session = "evening"

# 读取现有数据
if DATA_FILE.exists():
    existing = json.loads(DATA_FILE.read_text(encoding="utf-8") or "[]")
else:
    existing = []

existing_terms = [item.get("term", "") for item in existing]
recent_avoid = ", ".join(existing_terms[-120:])
next_id = max([int(item.get("id", 0)) for item in existing], default=100) + 1

bbc_list = fetch_bbc_6min_episodes(15)
prompt = f"""
请你作为资深雅思教研编辑，为 {today_str} 的 {session} 时段生成 34 条高质量英文表达与句式：
- 17 条 category 为 "speaking"（适合雅思口语 Part 1-3 自然输出）
- 17 条 category 为 "writing"（适合雅思写作 Task 2 冲击 7.5+）

要求：
1. 必须源自 The Economist、BBC、The Guardian、NYT、FT、The Atlantic 或 NPR、BBC 6 Minute English、Freakonomics 等权威外媒/播客语境。
2. 字段要求：
   - term: 核心英文表达或短语
   - subtitle: 简洁中文释义
   - category: "speaking" 或 "writing"
   - source: 必须包含**具体刊物/节目名称 + 期名/日期**（如为 BBC 6 Minute English，格式为 "BBC 6 Minute English · 《期名》"）
   - sourceCode: 2位大写字母缩写（如 BB、TE、TG、NY、FT、NR）
   - sourceUrl: 如为 BBC 6 Minute English，必须原样使用下方真实节目列表中对应的单期链接（不要只填主站）；其他刊物若无单篇精确 URL 可留空
   - 对于来自 BBC 6 Minute English 的表达，必须从以下真实节目列表中挑选并原样填入对应的期名和链接：
{bbc_list}
   - duration: 如 "0:30"
   - quoteMain: 含 <mark>...</mark> 高亮核心表达的英文原句
   - examples: 数组，必须包含 1 条**权威词典**（Oxford / Cambridge / Collins / Longman / Merriam-Webster）针对该表达或其核心词汇的例句，格式为 {{"text": "...", "src": "Cambridge Dictionary"}}
   - note: 简洁中文用法点拨
   - logicChain: 仅当 category 为 "writing" 时必填，用 "前提/原因 → 中间机制 → 最终结果" 的形式写出一条雅思 Task 2 因果推导链（对应教育/科技/文化/政府/职场/环保/人口/犯罪八大话题）；若为 "speaking" 则留空字符串 ""
   - writingSentence: 仅当 category 为 "writing" 时必填，写出 1 句把该 term 自然嵌进上述 logicChain 的 6.5–7.5 分雅思写作完整示范句；若为 "speaking" 则留空字符串 ""
   - saved: false
3. 严禁与以下近期已收录表达重复：{recent_avoid}

请只输出合法的 JSON 数组（不要包含 Markdown 代码块或任何多余文字），每个元素格式如下：
{{
  "term": "a blessing in disguise",
  "subtitle": "因祸得福",
  "category": "speaking",
  "source": "BBC 6 Minute English · 2026-10-15",
  "sourceCode": "BB",
  "sourceUrl": "https://www.bbc.co.uk/learningenglish/english/features/6-minute-english",
  "duration": "0:30",
  "quoteMain": "Missing the train turned out to be <mark>a blessing in disguise</mark>.",
  "examples": [
      {{"text": "例句 1（日常或口语语境）", "src": "Cambridge Dictionary"}},
      {{"text": "例句 2（学术或写作语境）", "src": "Oxford Learner's Dictionary"}},
      {{"text": "例句 3（外媒或雅思高分语境）", "src": "The Economist"}}
    ],
  "note": "Part 2 讲述行程小意外却带来惊喜时的经典收尾习语。",
  "logicChain": "原因/背景 → 中间机制 → 最终结果（话题：教育/科技/环保等）",
    "writingSentence": "一句把该表达自然嵌进上述逻辑链的雅思写作完整示范句。",
  "saved": false
}}
"""

# 1. 自动查询当前 API Key 可用的模型列表
list_url = f"https://generativelanguage.googleapis.com/v1beta/models?key={API_KEY}"
list_resp = requests.get(list_url, timeout=30)
if list_resp.status_code != 200:
    print("查询模型列表失败:", list_resp.status_code, list_resp.text)
    list_resp.raise_for_status()

available_models = []
for m in list_resp.json().get("models", []):
    methods = m.get("supportedGenerationMethods", [])
    if "generateContent" in methods:
        available_models.append(m["name"])  # 形如 "models/gemini-..."

print("当前 Key 支持的模型有:", available_models)

if not available_models:
    raise RuntimeError("该 API Key 没有返回任何支持 generateContent 的模型。")

# 过滤掉语音、TTS、画图、转录等非纯文本生成模型
exclude_words = ("tts", "audio", "image", "imagen", "veo", "transcribe", "computer-use", "embedding", "antigravity")
text_models = [m for m in available_models if not any(w in m.lower() for w in exclude_words)]
if not text_models:
    raise RuntimeError(f"没有找到可用的文本生成模型，完整列表为: {available_models}")

# 优先选带 gemini 和 flash 的文本模型，其次任意 gemini 文本模型，否则第一个文本模型
chosen_model = next(
    (m for m in text_models if "gemini" in m.lower() and "flash" in m.lower()),
    next((m for m in text_models if "gemini" in m.lower()), text_models[0])
)
print("本次自动选用的模型:", chosen_model)

# 2. 按顺序尝试可用的文本模型，遇到 503/429 自动切换下一个
payload = {
    "contents": [{"parts": [{"text": prompt}]}],
    "generationConfig": {
        "temperature": 0.8,
        "responseMimeType": "application/json"
    }
}

resp = None
for model in text_models:
    url = f"https://generativelanguage.googleapis.com/v1beta/{model}:generateContent?key={API_KEY}"
    print(f"正在尝试模型: {model}")
    try:
        r = requests.post(url, json=payload, timeout=240)
    except requests.exceptions.RequestException as e:
        print(f"模型 {model} 请求超时或出错，自动尝试下一个: {e}")
        continue
    if r.status_code == 200:
        resp = r
        print(f"模型 {model} 调用成功！")
        break
    print(f"模型 {model} 失败 ({r.status_code}): {r.text[:200]}")

if resp is None:
    raise RuntimeError("所有可用文本模型都暂时不可用或报错，请稍后重试。")

raw_text = resp.json()["candidates"][0]["content"]["parts"][0]["text"].strip()
raw_text = re.sub(r"^```(?:json)?\s*", "", raw_text)
raw_text = re.sub(r"\s*```$", "", raw_text)
raw_text = raw_text.strip()
if raw_text.startswith("```"):
    raw_text = raw_text.split("\n", 1)[1].rsplit("```", 1)[0].strip()
if not raw_text:
    raise ValueError("模型返回了空内容")
print("模型返回开头预览:", raw_text[:200])
new_items = json.loads(raw_text)
if not isinstance(new_items, list):
    raise ValueError("模型返回的不是 JSON 数组。")

existing_keys = {f"{x.get('date')}|{x.get('term', '').lower()}" for x in existing}
added_count = 0

for item in new_items:
    term = str(item.get("term", "")).strip()
    if not term:
        continue
    key = f"{today_str}|{term.lower()}"
    if key in existing_keys:
        continue
    item["id"] = next_id
    next_id += 1
    item["date"] = today_str
    item["session"] = session
    item.setdefault("saved", False)
    existing.append(item)
    existing_keys.add(key)
    added_count += 1

DATA_FILE.write_text(json.dumps(existing, ensure_ascii=False, indent=2), encoding="utf-8")
print(f"[{today_str} {session}] 成功追加 {added_count} 条新表达，当前总计 {len(existing)} 条。")

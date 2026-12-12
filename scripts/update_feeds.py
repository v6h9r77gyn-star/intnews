#!/usr/bin/env python3
"""INTnews 데이터 수집기.

sbhnews.com 을 부르지 않고, 1차 출처에서 직접 모은다.

* 한국어 언론사 RSS (연합뉴스·BBC 코리아·한겨레·경향신문·SBS·매일경제·노컷뉴스)
* 외신 RSS (BBC World·알자지라·가디언·NPR) — 제목·요약은 한국어로 옮긴다
* 공공 데이터: USGS 지진, CISA KEV, ForexFatory 경제 캘린더, BLS 소비자물가
* 시장 지표: CNBC 시세·차트, CoinGecko 암호화폐
* 생활비: Numbeo 도시 지수

결과는 data/*.json 정적 파일로 떨어뜨린다.
"""

from __future__ import annotations

import hashlib
import html
import json
import os
import re
import sys
import time
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo
from email.utils import parsedate_to_datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from gazetteer import AMBIGUOUS, CITIES, COUNTRIES  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
DATA.mkdir(parents=True, exist_ok=True)

KST = timezone(timedelta(hours=9))
UA = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36"
    ),
    "Accept": "application/rss+xml,application/xml,application/json,text/xml,*/*",
    "Accept-Language": "ko-KR,ko;q=0.9,en;q=0.8",
}

CATEGORIES = [
    {"id": "conflict", "label": "분쟁·군사", "color": "#e63946"},
    {"id": "diplomacy", "label": "외교·국제", "color": "#4a90e2"},
    {"id": "economy", "label": "경제·금융", "color": "#f4c430"},
    {"id": "disaster", "label": "재해·재난", "color": "#f97316"},
    {"id": "sports", "label": "스포츠", "color": "#22c55e"},
    {"id": "general", "label": "일반", "color": "#64748b"},
]
CAT_LABEL = {c["id"]: c["label"] for c in CATEGORIES}

# ──────────────────────────────────────────────────────────────
# 수집원
# ──────────────────────────────────────────────────────────────
FEEDS_KO = [
    {"name": "연합뉴스", "url": "https://www.yna.co.kr/rss/international.xml", "home": "https://www.yna.co.kr/international/all", "beat": "world", "limit": 60},
    {"name": "연합뉴스", "url": "https://www.yna.co.kr/rss/politics.xml", "home": "https://www.yna.co.kr/politics/all", "beat": "politics", "limit": 30},
    {"name": "연합뉴스", "url": "https://www.yna.co.kr/rss/economy.xml", "home": "https://www.yna.co.kr/economy/all", "beat": "economy", "limit": 30},
    {"name": "BBC 코리아", "url": "https://feeds.bbci.co.uk/korean/rss.xml", "home": "https://www.bbc.com/korean", "beat": "world", "limit": 20},
    {"name": "한겨레", "url": "https://www.hani.co.kr/rss/international/", "home": "https://www.hani.co.kr/arti/international", "beat": "world", "limit": 30},
    {"name": "경향신문", "url": "https://www.khan.co.kr/rss/rssdata/kh_world.xml", "home": "https://www.khan.co.kr/international", "beat": "world", "limit": 30},
    {"name": "SBS", "url": "https://news.sbs.co.kr/news/SectionRssFeed.do?sectionId=01", "home": "https://news.sbs.co.kr/news/newsMain.do", "beat": "general", "limit": 25},
    {"name": "매일경제", "url": "https://www.mk.co.kr/rss/30000001/", "home": "https://www.mk.co.kr/", "beat": "economy", "limit": 25},
    {"name": "노컷뉴스", "url": "https://rss.nocutnews.co.kr/nocutnews.xml", "home": "https://www.nocutnews.co.kr/", "beat": "general", "limit": 20},
]

FEEDS_EN = [
    {"name": "BBC", "url": "https://feeds.bbci.co.uk/news/world/rss.xml", "home": "https://www.bbc.com/news/world", "beat": "world", "limit": 14},
    {"name": "알자지라", "url": "https://www.aljazeera.com/xml/rss/all.xml", "home": "https://www.aljazeera.com/", "beat": "world", "limit": 14},
    {"name": "가디언", "url": "https://www.theguardian.com/world/rss", "home": "https://www.theguardian.com/world", "beat": "world", "limit": 12},
    {"name": "NPR", "url": "https://feeds.npr.org/1004/rss.xml", "home": "https://www.npr.org/sections/world/", "beat": "world", "limit": 8},
]

CNBC_SYMBOLS = [
    (".KS11", "코스피", "index"),
    (".SPX", "S&P 500", "index"),
    (".IXIC", "나스닥", "index"),
    ("KRW=", "달러/원", "fx"),
    ("EUR=", "유로/달러", "fx"),
    ("JPY=", "달러/엔", "fx"),
    ("@CL.1", "WTI", "commodity"),
    ("@GC.1", "금", "commodity"),
    ("@HG.1", "구리", "commodity"),
    ("US10Y", "미국 10년", "yield"),
    ("KR10Y", "한국 10년", "yield"),
    (".DXY", "달러지수", "index"),
]

TICKER_KEYS = [".KS11", ".SPX", ".IXIC", "KRW=", "EUR=", "@CL.1", "@GC.1", "US10Y", "BTC"]

STOPWORDS = set(
    """그리고 그러나 하지만 또한 오늘 어제 내일 이번 지난 관련 대한 위해 통해 있는 없는 있다 없다
    것들 것 이 그 저 등 및 수 등등 밝혀 따르면 대통령 정부 기자 뉴스 속보 종합 단독 영상 그래픽
    인터뷰 사진 세계 국제 한국 미국 일본 중국 러시아 우리 이들 그들 이날 지금 현재 최근 예정
    가능 상황 문제 경우 사실 발표 계획 논란 주장 입장 관계 시장 오전 오후 오늘의 무단 전재 배포
    대규모 의원 추진 관련 예정 확인 공개 대표 이번 첫 최초 단독 종합 속보 특보 긴급
    중인 위한 통해 대해 따른 이라며 라고 하며 지난해 올해 내년 같은 다른 모든 각각
    """.split()
)

KEYWORDS = {
    "conflict": """전쟁 공격 미사일 폭격 군사 군대 분쟁 충돌 휴전 침공 무장 테러 폭발 총격 드론 핵
        항공모함 나토 NATO 반군 쿠데타 점령 포격 교전 병력 전투 함정 전투기 탄도 요격 긴장 무기
        살해 피살 유혈 진압 폭동 소요 공습 폭탄 피격 학살 무력 점거 봉쇄 포성""".split(),
    "diplomacy": """외교 정상회담 회담 조약 협상 제재 유엔 EU 정상 방문 선언 대사 영사 외무 외교부
        국무부 정상회의 G20 G7 아세안 수교 단교 영사관 백악관 청와대 대통령실 국가원수
        총리 장관 외교장관 국방장관 정상급 양자 다자 정상 선언문 공동성명""".split(),
    "economy": """금리 증시 환율 물가 경제 무역 수출 수입 관세 투자 반도체 기업 주가 유가 인플레
        GDP 성장률 실업 고용 소비 부동산 은행 금융 채권 주식 펀드 예산 세금 재정 통상 산업 제조
        반도체 배터리 자동차 조선 원전 에너지 감세 증세 급등 급락 폭등 폭락""".split(),
    "disaster": """지진 태풍 홍수 산불 폭설 폭우 화재 재난 사고 붕괴 쓰나미 가뭄 폭염 한파 감염
        전염병 복구 실종 구조 대피 경보 주의보 태풍 경로 지진해일 화산 폭발
        대설 강추위 영하 한파 폭풍 우박 가뭄 홍수 산사태""".split(),
    "sports": """경기 선수 리그 월드컵 올림픽 골 야구 축구 농구 배구 골프 테니스 챔피언 메달 감독
        구단 대표팀 승리 패배 무승부""".split(),
}

TOPIC_TAGS = """휴전 제재 관세 선거 회담 정상회담 탄핵 금리 물가 환율 반도체 지진 태풍 폭설
    홍수 산불 폭발 총격 테러 미사일 드론 핵 인플레 예산 국회 계엄 파업 시위 재판 판결
    검찰 경찰 구속 기소 소송 합의 협상 투표 개표 총선 대선 지방선거
    감세 증세 예산안 국방비 방위비 에너지 원전 반도체 수출 통상 관세율
    정전 협정 평화협정 파병 철수 증원 훈련 합동훈련
    대피 구조 실종 사상 부상 피해 복구
    증시 폭등 폭락 급등 급락 환율개입 기준금리""".split()

LEADERS = """트럼프 푸틴 시진핑 젤렌스키 네타냐후 하메네이 김정은 이재명 윤석열 조희대 마크롱
    메르츠 스타머 모디 에르도안 사울레우 오르반 피치다나르 시세누안 토카예프 미르지요예프
    마크 카니 트뤼도 셰인바움 룰라 밀레이 페트로 보우소나루 하리스 해리스 바이든
    그로시 타야니 구테흐스 폰데어라이엔 라가르드 파월 우에다""".split()


def log(msg):
    print(msg, file=sys.stderr, flush=True)


# ──────────────────────────────────────────────────────────────
# HTTP
# ──────────────────────────────────────────────────────────────
def http_get(url, timeout=18, headers=None, data=None, retries=2):
    last = None
    for attempt in range(retries + 1):
        try:
            h = dict(UA)
            if headers:
                h.update(headers)
            req = urllib.request.Request(url, data=data, headers=h)
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.read()
        except Exception as exc:  # noqa: BLE001
            last = exc
            if attempt < retries:
                time.sleep(1.2 * (attempt + 1))
    raise last


def fetch_json(url, timeout=18):
    raw = http_get(url, timeout=timeout)
    return json.loads(raw.decode("utf-8", "replace"))


# ──────────────────────────────────────────────────────────────
# 텍스트 정리
# ──────────────────────────────────────────────────────────────
TAG_RE = re.compile(r"<[^>]+>")
WIRE_PREFIX = re.compile(r"^\s*[（(]?[가-힣]{2,12}\s*[=＝]\s*[^)]{0,20}[)）]?\s*[가-힣]{2,5}\s*(?:기자|특파원|통신원)\s*[=＝]\s*")


def dehtml(text):
    if not text:
        return ""
    t = re.sub(r"(?is)<(script|style).*?</\1>", " ", str(text))
    t = TAG_RE.sub(" ", t)
    t = html.unescape(t)
    t = t.replace("\u200b", "").replace("\xa0", " ")
    return re.sub(r"\s+", " ", t).strip()


def clean_wire(text):
    t = dehtml(text)
    t = WIRE_PREFIX.sub("", t)
    t = re.sub(r"\([^)]{0,16}=[^)]{0,16}\)\s*[^=]{0,20}(?:기자|특파원|통신원)\s*=\s*", "", t)
    t = re.sub(r"^[（(][^)）]{2,20}[)）]\s*", "", t)
    t = re.sub(r"^[\s▶▲◆■●△▽※*]+", "", t)
    t = re.sub(r"\s*(무단 전재|재배포 금지|AI 학습 및 활용 금지).*$", "", t)
    return t.strip()


def sentences(text):
    parts = re.split(r"(?<=[.!?。])\s+|\n+", text)
    return [p.strip() for p in parts if len(p.strip()) > 8]


def make_summary(text, limit=190):
    t = clean_wire(text)
    if len(t) <= limit:
        return t
    out = ""
    for s in sentences(t):
        if len(out) + len(s) + 1 > limit:
            break
        out += (" " if out else "") + s
    if not out:
        out = t[:limit].rsplit(" ", 1)[0] + "…"
    return out


def parse_date(raw):
    if not raw:
        return None
    raw = raw.strip()
    try:
        dt = parsedate_to_datetime(raw)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc)
    except Exception:  # noqa: BLE001
        pass
    for fmt in ("%Y-%m-%dT%H:%M:%S%z", "%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M:%SZ", "%Y-%m-%d"):
        try:
            dt = datetime.strptime(raw, fmt)
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=KST if fmt == "%Y-%m-%d %H:%M:%S" else timezone.utc)
            return dt.astimezone(timezone.utc)
        except Exception:  # noqa: BLE001
            continue
    return None


def iso(dt):
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def now_utc():
    return datetime.now(timezone.utc)


# ──────────────────────────────────────────────────────────────
# 번역 (외신 → 한국어). 실패하면 원문 유지.
# ──────────────────────────────────────────────────────────────
CACHE_PATH = DATA / "translation-cache.json"


def load_cache():
    try:
        return json.loads(CACHE_PATH.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return {}


def save_cache(cache):
    if len(cache) > 4000:
        items = sorted(cache.items(), key=lambda kv: kv[1].get("t", 0), reverse=True)[:3500]
        cache = dict(items)
    CACHE_PATH.write_text(json.dumps(cache, ensure_ascii=False), encoding="utf-8")


def translate_batch(texts, cache):
    """여러 줄을 한 번에 옮긴다. 캐시에 있으면 그대로 쓴다."""
    out = []
    todo = []
    for t in texts:
        key = hashlib.sha1(t.encode("utf-8")).hexdigest()
        hit = cache.get(key)
        if hit:
            out.append(hit["ko"])
        else:
            out.append(None)
            todo.append((key, t))

    if todo:
        lines = [t.replace("\n", " ") for _, t in todo]
        # 너무 길면 나눠 보낸다
        chunks, cur, size = [], [], 0
        for ln in lines:
            if size + len(ln) > 3500 and cur:
                chunks.append(cur)
                cur, size = [], 0
            cur.append(ln)
            size += len(ln) + 1
        if cur:
            chunks.append(cur)

        translated = []
        for chunk in chunks:
            body = urllib.parse.urlencode(
                {"q": "\n".join(chunk), "sl": "en", "tl": "ko", "client": "gtx", "dt": "t"}
            ).encode()
            try:
                raw = http_get(
                    "https://translate.googleapis.com/translate_a/single",
                    data=body,
                    headers={"Content-Type": "application/x-www-form-urlencoded;charset=UTF-8"},
                    timeout=20,
                    retries=1,
                )
                data = json.loads(raw.decode("utf-8", "replace"))
                joined = "".join(seg[0] for seg in data[0] if seg and seg[0])
                parts = joined.split("\n") if len(chunk) > 1 else [joined]
                if len(parts) != len(chunk):
                    parts = [joined] + [""] * (len(chunk) - 1)
                translated.extend(parts)
            except Exception as exc:  # noqa: BLE001
                log(f"  ! 번역 실패: {exc}")
                translated.extend([""] * len(chunk))

        for (key, src), ko in zip(todo, translated):
            if ko and ko.strip():
                cache[key] = {"ko": ko.strip(), "t": int(time.time())}
        # 결과 재조립
        idx = 0
        for i, v in enumerate(out):
            if v is None:
                out[i] = cache.get(todo[idx][0], {}).get("ko", todo[idx][1])
                idx += 1
    return out


# ──────────────────────────────────────────────────────────────
# RSS
# ──────────────────────────────────────────────────────────────
def parse_rss(raw, feed):
    try:
        root = ET.fromstring(raw)
    except ET.ParseError:
        text = raw.decode("utf-8", "replace")
        text = re.sub(r"&(?!(amp|lt|gt|quot|apos|#)\w*;)", "&amp;", text)
        root = ET.fromstring(text.encode("utf-8"))

    items = []
    for node in root.iter():
        tag = node.tag.split("}")[-1]
        if tag not in ("item", "entry"):
            continue
        get = lambda n: (node.findtext(n) or "").strip()  # noqa: E731
        title = ""
        link = ""
        desc = ""
        date = ""
        for child in node:
            name = child.tag.split("}")[-1]
            if name == "title" and not title:
                title = (child.text or "").strip()
            elif name == "link" and not link:
                link = (child.text or child.get("href") or "").strip()
            elif name in ("description", "summary", "encoded", "content") and not desc:
                desc = child.text or ""
            elif name in ("pubDate", "published", "updated", "date") and not date:
                date = (child.text or "").strip()
        if not title or not link:
            continue
        items.append(
            {
                "title": dehtml(title),
                "link": link,
                "desc": dehtml(desc),
                "date": parse_date(date) or now_utc(),
                "source": feed["name"],
                "home": feed["home"],
                "beat": feed["beat"],
                "lang": "en" if feed in FEEDS_EN else "ko",
            }
        )
    return items[: feed.get("limit", 40)]


def fetch_feed(feed):
    try:
        raw = http_get(feed["url"], timeout=15)
        items = parse_rss(raw, feed)
        log(f"  · {feed['name']:<10} {len(items):>3}건")
        return items
    except Exception as exc:  # noqa: BLE001
        log(f"  ! {feed['name']} 실패: {exc}")
        return []


# ──────────────────────────────────────────────────────────────
# 분류·태그·지명
# ──────────────────────────────────────────────────────────────
FOLLOW_BLOCK = {"핵": ("심", "가족"), "골": ("프",), "눈": ("물", "길"), "말": ("리", "투")}


def has_kw(w, text):
    if len(w) <= 2:
        if w.isascii():
            return re.search(r"(?<![A-Za-z])" + re.escape(w) + r"(?![A-Za-z])", text) is not None
        for m in re.finditer(re.escape(w), text):
            i = m.start()
            if i > 0 and "가" <= text[i - 1] <= "힣":
                continue
            tail = text[i + len(w):i + len(w) + 2]
            if any(tail.startswith(b) for b in FOLLOW_BLOCK.get(w, ())):
                continue
            return True
        return False
    return w in text


def classify(text, beat):
    scores = {}
    for cat, words in KEYWORDS.items():
        s = 0
        for w in words:
            if has_kw(w, text):
                s += 2 if len(w) >= 3 else 1
        scores[cat] = s
    if beat == "economy":
        scores["economy"] += 1
    if beat == "world" and scores["diplomacy"] > 0:
        scores["diplomacy"] += 1
    zones = ("가자", "이스라엘", "우크라이나", "러시아", "시리아", "예멘", "레바논", "이란", "수단", "미얀마")
    acts = ("공격", "폭격", "사망", "피격", "충돌", "전투", "미사일", "드론", "공습", "사상", "교전", "포격")
    if any(z in text for z in zones) and any(x in text for x in acts):
        scores["conflict"] += 3
    # 확실한 신호가 있는 분야를 먼저 본다
    for strong, need in (("disaster", 3), ("conflict", 2), ("sports", 3), ("economy", 3), ("diplomacy", 4)):
        if scores[strong] >= need:
            return strong
    best = max(scores, key=scores.get)
    if scores[best] < 2:
        return "general"
    return best


def _matches(name, cand, text):
    if not cand or cand not in text:
        return False
    if cand in AMBIGUOUS:
        cues = AMBIGUOUS[cand]
        if not any(c in text for c in cues):
            return False
    if cand == "인도" and "인도네시아" in text and "인도" not in text.replace("인도네시아", ""):
        return False
    return True


def find_places(text):
    found = []
    for name, lat, lng, alias in CITIES:
        for cand in [name] + alias:
            if _matches(name, cand, text):
                found.append((name, lat, lng, len(cand), text.find(cand)))
                break
    for name, lat, lng, alias in COUNTRIES:
        if any(p[0] == name for p in found):
            continue
        for cand in [name] + alias:
            if _matches(name, cand, text):
                found.append((name, lat, lng, len(cand), text.find(cand)))
                break
    return found


def location_of(text):
    places = find_places(text)
    if not places:
        return None, None, None
    places.sort(key=lambda p: (p[4], -p[3]))
    top = places[0]
    return top[0], top[1], top[2]


def extract_tags(title, desc, cat):
    tags = []
    text = title + " " + desc
    places = find_places(text)
    for p in places:
        if p[0] not in tags:
            tags.append(p[0])
    for w in TOPIC_TAGS:
        if has_kw(w, title) and w not in tags:
            tags.append(w)
    for w in LEADERS:
        if w in text and w not in tags:
            tags.append(w)
    if len(tags) < 3:
        for w in TOPIC_TAGS:
            if has_kw(w, text) and w not in tags:
                tags.append(w)
    return tags[:6]


def slugify(title, source, dt):
    base = "".join(ch for ch in title if ch.isalnum())[:24]
    h = hashlib.sha1((source + title).encode("utf-8")).hexdigest()[:6]
    return f"{dt.astimezone(KST).strftime('%Y%m%d-%H%M')}-{h}-{base or 'news'}"


# ──────────────────────────────────────────────────────────────
# 기사 조립
# ──────────────────────────────────────────────────────────────
def build_articles():
    log("[1/6] 뉴스 수집")
    ko_items, en_items = [], []
    with ThreadPoolExecutor(max_workers=8) as ex:
        for items in ex.map(fetch_feed, FEEDS_KO):
            ko_items.extend(items)
        for items in ex.map(fetch_feed, FEEDS_EN):
            en_items.extend(items)

    cache = load_cache()
    if en_items:
        log(f"  · 외신 {len(en_items)}건 한국어 변환")
        lines = []
        for it in en_items:
            lines.append(it["title"])
            lines.append(make_summary(it["desc"], 240) or it["title"])
        translated = translate_batch(lines, cache)
        for i, it in enumerate(en_items):
            it["title_ko"] = translated[i * 2] or it["title"]
            it["desc_ko"] = translated[i * 2 + 1] or it["desc"]
        save_cache(cache)

    all_items = ko_items + en_items
    cutoff = now_utc() - timedelta(days=4)
    seen_titles, seen_links = set(), set()
    articles = []

    for it in all_items:
        if it["date"] < cutoff:
            continue
        title = it.get("title_ko") or it["title"]
        title = re.sub(r"\s*-\s*(연합뉴스|BBC|알자지라|가디언|NPR)$", "", title).strip()
        title_key = re.sub(r"[^가-힣A-Za-z0-9]", "", title)[:40]
        link_key = re.sub(r"[?&](utm_[^&]+|at_[^&]+)", "", it["link"])
        if title_key in seen_titles or link_key in seen_links:
            continue
        seen_titles.add(title_key)
        seen_links.add(link_key)

        body_src = it.get("desc_ko") if it["lang"] == "en" else it["desc"]
        body = clean_wire(body_src)
        text = title + " " + body
        cat = classify(text, it["beat"])
        if it["lang"] == "en":
            # 외신은 세계면 우선
            if cat == "general":
                cat = "diplomacy"
        place, lat, lng = location_of(text)
        tags = extract_tags(title, body, cat)
        summary = make_summary(body, 190)
        sents = [p for p in re.split(r"(?<=[.!?。])\s+", body) if len(p) > 12][:6]
        if len(sents) >= 3:
            paras = [" ".join(sents[i:i + 2]) for i in range(0, len(sents), 2)]
        elif sents:
            paras = [" ".join(sents)]
        else:
            paras = [body] if body else []
        breaking = bool(re.search(r"속보|긴급|특보|breaking", title, re.I)) or (
            it["date"] > now_utc() - timedelta(minutes=50)
            and cat in ("conflict", "disaster")
            and bool(re.search(r"사망|폭발|공격|지진|사고|피격|사상", text))
        )
        slug = slugify(title, it["source"], it["date"])
        articles.append(
            {
                "slug": slug,
                "title": title,
                "summary": summary,
                "paragraphs": paras,
                "cat": cat,
                "catLabel": CAT_LABEL[cat],
                "breaking": breaking,
                "tags": tags,
                "publishedAt": iso(it["date"]),
                "locationName": place or "",
                "lat": lat,
                "lng": lng,
                "source": it["source"],
                "sourceUrl": it["home"],
                "link": it["link"],
                "lang": it["lang"],
                "cover": False,
            }
        )

    articles.sort(key=lambda a: a["publishedAt"], reverse=True)

    def grams(t):
        t = re.sub(r"[^가-힣A-Za-z0-9]", "", t)
        return {t[i:i + 2] for i in range(len(t) - 1)}

    kept = []
    for a in articles:
        ga = grams(a["title"])
        dup = False
        for b in kept[:90]:
            gb = grams(b["title"])
            if not ga or not gb:
                continue
            if len(ga & gb) / len(ga | gb) >= 0.55:
                dup = True
                break
        if not dup:
            kept.append(a)
    articles = kept[:420]
    enrich_summaries(articles)
    filled = sum(1 for a in articles if not a["summary"])
    log(f"  · 기사 {len(articles)}건 정리 (요약 없음 {filled}건)")
    return articles


# ──────────────────────────────────────────────────────────────
# 지진 (USGS)
# ──────────────────────────────────────────────────────────────

def enrich_summaries(articles, limit=24):
    """RSS 설명이 빈 기사는 원문 페이지의 og:description 으로 요약을 채운다."""
    try:
        cache = json.loads(SUMMARY_CACHE.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        cache = {}
    todo = []
    for a in articles:
        if a["summary"] or a["lang"] != "ko":
            continue
        hit = cache.get(a["link"])
        if hit:
            a["summary"] = hit
            a["paragraphs"] = [hit]
        elif len(todo) < limit:
            todo.append(a)

    def one(a):
        try:
            page = http_get(a["link"], timeout=9, retries=0).decode("utf-8", "replace")
            for pat in (
                r'<meta[^>]+property=["\']og:description["\'][^>]+content=["\']([^"\']+)["\']',
                r'<meta[^>]+content=["\']([^"\']+)["\'][^>]+property=["\']og:description["\']',
                r'<meta[^>]+name=["\']description["\'][^>]+content=["\']([^"\']+)["\']',
            ):
                m = re.search(pat, page, re.I)
                if m:
                    text = clean_wire(html.unescape(m.group(1)))
                    if len(text) > 20:
                        return a, text
        except Exception:  # noqa: BLE001
            return None
        return None

    if todo:
        with ThreadPoolExecutor(max_workers=4) as ex:
            for res in ex.map(one, todo):
                if not res:
                    continue
                a, text = res
                cache[a["link"]] = text
                a["summary"] = text
                a["paragraphs"] = [text]
        try:
            SUMMARY_CACHE.write_text(json.dumps(cache, ensure_ascii=False), encoding="utf-8")
        except Exception:  # noqa: BLE001
            pass


def build_quakes():
    log("[2/6] 지진·재난 데이터")
    out = []
    try:
        data = fetch_json("https://earthquake.usgs.gov/earthquakes/feed/v1.0/summary/4.5_day.geojson", timeout=20)
        for f in data.get("features", []):
            p = f.get("properties", {})
            g = f.get("geometry", {}).get("coordinates", [None, None, None])
            mag = p.get("mag")
            if not mag or g[0] is None:
                continue
            place = p.get("place") or ""
            out.append(
                {
                    "id": f.get("id"),
                    "mag": round(float(mag), 1),
                    "place": place,
                    "lat": round(float(g[1]), 4),
                    "lng": round(float(g[0]), 4),
                    "time": datetime.fromtimestamp(p.get("time", 0) / 1000, timezone.utc),
                    "url": p.get("url") or "",
                }
            )
    except Exception as exc:  # noqa: BLE001
        log(f"  ! USGS 실패: {exc}")
    log(f"  · 규모 4.5 이상 지진 {len(out)}건")
    return out


def build_kev():
    """CISA KEV 신규 등재 취약점 (사이버 안보)."""
    try:
        data = fetch_json("https://www.cisa.gov/sites/default/files/feeds/known_exploited_vulnerabilities.json", timeout=25)
        rows = data.get("vulnerabilities", [])[-3:]
        return [
            {
                "title": f"CISA, {r.get('cveID')} 취약점 악용 확인",
                "summary": f"{r.get('vendorProject')} {r.get('product')} — {r.get('vulnerabilityName')}",
                "date": parse_date(r.get("dateAdded")) or now_utc(),
                "link": "https://www.cisa.gov/known-exploited-vulnerabilities-catalog",
            }
            for r in rows
        ]
    except Exception as exc:  # noqa: BLE001
        log(f"  ! CISA 실패: {exc}")
        return []


# ──────────────────────────────────────────────────────────────
# 시장 데이터
# ──────────────────────────────────────────────────────────────
def cnbc_quotes():
    syms = "|".join(s for s, _, _ in CNBC_SYMBOLS)
    url = (
        "https://quote.cnbc.com/quote-html-webservice/restQuote/symbolType/symbol?symbols="
        + urllib.parse.quote(syms, safe="")
        + "&requestMethod=itv&noform=1&partnerId=2&fund=1&exthrs=1&output=json&events=1"
    )
    data = fetch_json(url, timeout=20)
    rows = data.get("FormattedQuoteResult", {}).get("FormattedQuote", [])
    return {r.get("symbol"): r for r in rows if r.get("last")}


def spark_for(symbol):
    try:
        url = (
            "https://ts-api.cnbc.com/harmony/app/charts/1D.json?symbol="
            + urllib.parse.quote(symbol)
            + "&chartType=line&locale=en-US&timezone=EST&lang=en-US"
        )
        data = fetch_json(url, timeout=12)
        bars = data.get("barData", {}).get("priceBars", [])
        closes = [float(b["close"]) for b in bars if b.get("close")]
        if len(closes) > 24:
            step = len(closes) / 24
            closes = [round(closes[int(i * step)], 4) for i in range(24)]
        return closes
    except Exception:  # noqa: BLE001
        return []


def num(val):
    if val is None:
        return None
    s = str(val).replace(",", "").replace("%", "").replace("+", "").strip()
    try:
        return float(s)
    except ValueError:
        return None


def build_market():
    log("[3/6] 시장 지표")
    quotes = {}
    try:
        quotes = cnbc_quotes()
    except Exception as exc:  # noqa: BLE001
        log(f"  ! CNBC 시세 실패: {exc}")

    crypto = {}
    try:
        cg = fetch_json(
            "https://api.coingecko.com/api/v3/simple/price?ids=bitcoin,ethereum&vs_currencies=usd&include_24hr_change=true",
            timeout=15,
        )
        crypto = cg
    except Exception as exc:  # noqa: BLE001
        log(f"  ! CoinGecko 실패: {exc}")

    with ThreadPoolExecutor(max_workers=6) as ex:
        sparks = dict(zip([s for s, _, _ in CNBC_SYMBOLS], ex.map(spark_for, [s for s, _, _ in CNBC_SYMBOLS])))

    tickers = []
    for symbol, label, kind in CNBC_SYMBOLS:
        q = quotes.get(symbol)
        if not q:
            continue
        price = num(q.get("last"))
        if price is None:
            continue
        change = num(q.get("change"))
        pct = num(q.get("change_pct"))
        state = q.get("curmktstatus") or ""
        tickers.append(
            {
                "label": label,
                "symbol": symbol,
                "type": kind,
                "price": price,
                "change": change,
                "changePct": pct,
                "state": state,
                "spark": sparks.get(symbol) or [],
                "asOf": q.get("last_time") or "",
            }
        )

    if crypto.get("bitcoin"):
        b = crypto["bitcoin"]
        tickers.append(
            {
                "label": "비트코인",
                "symbol": "BTC",
                "type": "crypto",
                "price": b.get("usd"),
                "changePct": b.get("usd_24h_change"),
                "change": None,
                "state": "24H",
                "spark": [],
                "asOf": iso(now_utc()),
            }
        )

    order = {k: i for i, k in enumerate(TICKER_KEYS)}
    tickers.sort(key=lambda t: order.get(t["symbol"], 99))

    # 핵심 지표 카드
    macro_rows = []
    pick = [
        ("미국 10년물", "US10Y", "%"),
        ("한국 10년물", "KR10Y", "%"),
        ("달러지수", ".DXY", ""),
        ("WTI 유가", "@CL.1", "$"),
        ("금", "@GC.1", "$"),
        ("달러/원", "KRW=", ""),
    ]
    for label, sym, unit in pick:
        q = quotes.get(sym)
        if not q:
            continue
        macro_rows.append(
            {
                "label": label,
                "unit": unit,
                "price": num(q.get("last")),
                "changePct": num(q.get("change_pct")),
                "asOf": (q.get("last_time") or "")[:16].replace("T", " "),
            }
        )

    if crypto.get("bitcoin"):
        macro_rows.append(
            {
                "label": "비트코인",
                "unit": "$",
                "price": crypto["bitcoin"].get("usd"),
                "changePct": crypto["bitcoin"].get("usd_24h_change"),
                "asOf": iso(now_utc()),
            }
        )

    # 미국 CPI (BLS)
    try:
        year = now_utc().year
        d = fetch_json(
            f"https://api.bls.gov/publicAPI/v2/timeseries/data/CUUR0000SA0?startyear={year-1}&endyear={year}",
            timeout=25,
        )
        series = d["Results"]["series"][0]["data"]
        vals = {}
        for row in series:
            try:
                m = int(row["period"][1:])
                vals[(int(row["year"]), m)] = float(row["value"])
            except (ValueError, TypeError):
                continue
        latest_key = max(vals)
        prev_key = (latest_key[0] - 1, latest_key[1])
        if prev_key in vals:
            yoy = (vals[latest_key] / vals[prev_key] - 1) * 100
            macro_rows.insert(
                2,
                {
                    "label": "미국 소비자물가",
                    "unit": "%",
                    "price": round(yoy, 2),
                    "changePct": None,
                    "asOf": f"{latest_key[0]}-{latest_key[1]:02d}",
                },
            )
    except Exception as exc:  # noqa: BLE001
        log(f"  ! BLS 실패: {exc}")

    log(f"  · 전광판 {len(tickers)}개 · 지표 {len(macro_rows)}개")
    return {"market": tickers, "macro": macro_rows}


# ──────────────────────────────────────────────────────────────
# 경제 캘린더
# ──────────────────────────────────────────────────────────────
FLAG = {
    "USD": "🇺🇸", "EUR": "🇪🇺", "GBP": "🇬🇧", "JPY": "🇯🇵", "KRW": "🇰🇷", "CNY": "🇨🇳",
    "AUD": "🇦🇺", "CAD": "🇨🇦", "CHF": "🇨🇭", "NZD": "🇳🇿", "INR": "🇮🇳", "BRL": "🇧🇷",
    "MXN": "🇲🇽", "ZAR": "🇿🇦", "TRY": "🇹🇷", "RUB": "🇷🇺", "SGD": "🇸🇬", "HKD": "🇭🇰",
}
IMPACT = {"High": 3, "Medium": 2, "Low": 1}

COUNTRY_MAP = {
    "United States": ("🇺🇸", "미국", "USD"), "United Kingdom": ("🇬🇧", "영국", "GBP"),
    "Japan": ("🇯🇵", "일본", "JPY"), "China": ("🇨🇳", "중국", "CNY"),
    "Euro Zone": ("🇪🇺", "유로존", "EUR"), "Eurozone": ("🇪🇺", "유로존", "EUR"),
    "Germany": ("🇩🇪", "독일", "EUR"), "France": ("🇫🇷", "프랑스", "EUR"),
    "Italy": ("🇮🇹", "이탈리아", "EUR"), "Spain": ("🇪🇸", "스페인", "EUR"),
    "Netherlands": ("🇳🇱", "네덜란드", "EUR"), "Canada": ("🇨🇦", "캐나다", "CAD"),
    "Australia": ("🇦🇺", "호주", "AUD"), "New Zealand": ("🇳🇿", "뉴질랜드", "NZD"),
    "Switzerland": ("🇨🇭", "스위스", "CHF"), "South Korea": ("🇰🇷", "한국", "KRW"),
    "Korea": ("🇰🇷", "한국", "KRW"), "India": ("🇮🇳", "인도", "INR"),
    "Brazil": ("🇧🇷", "브라질", "BRL"), "Mexico": ("🇲🇽", "멕시코", "MXN"),
    "Sweden": ("🇸🇪", "스웨덴", "SEK"), "Norway": ("🇳🇴", "노르웨이", "NOK"),
    "Singapore": ("🇸🇬", "싱가포르", "SGD"), "Hong Kong": ("🇭🇰", "홍콩", "HKD"),
    "Turkey": ("🇹🇷", "튀르키예", "TRY"), "South Africa": ("🇿🇦", "남아프리카공화국", "ZAR"),
    "Russia": ("🇷🇺", "러시아", "RUB"), "Indonesia": ("🇮🇩", "인도네시아", "IDR"),
    "Thailand": ("🇹🇭", "태국", "THB"), "Philippines": ("🇵🇭", "필리핀", "PHP"),
    "Malaysia": ("🇲🇾", "말레이시아", "MYR"), "Vietnam": ("🇻🇳", "베트남", "VND"),
    "Saudi Arabia": ("🇸🇦", "사우디아라비아", "SAR"), "Israel": ("🇮🇱", "이스라엘", "ILS"),
    "Argentina": ("🇦🇷", "아르헨티나", "ARS"), "Chile": ("🇨🇱", "칠레", "CLP"),
    "Colombia": ("🇨🇴", "콜롬비아", "COP"), "Poland": ("🇵🇱", "폴란드", "PLN"),
}

HIGH_IMPACT = ["cpi", "gdp", "rate decision", "interest rate", "nonfarm", "non-farm", "payroll", "fomc",
               "unemployment rate", "retail sales", "pmi", "policy rate", "inflation", "ppi", "trade balance"]


def nasdaq_calendar():
    """Nasdaq 경제 캘린더 (ForexFactory 가 막힐 때)."""
    today = datetime.now(KST).date()
    out = []
    days = [today + timedelta(days=i) for i in range(9)]

    def one(day):
        try:
            url = f"https://api.nasdaq.com/api/calendar/economicevents?date={day.isoformat()}"
            d = fetch_json(url, timeout=25)
            data = d.get("data") or {}
            rows = data.get("events") or data.get("rows") or []
            return day, rows
        except Exception as exc:  # noqa: BLE001
            log(f"  ! Nasdaq {day} 실패: {exc}")
            return day, []

    with ThreadPoolExecutor(max_workers=4) as ex:
        for day, rows in ex.map(one, days):
            for r in rows:
                name = dehtml(r.get("eventName") or "")
                if not name:
                    continue
                flag, cname, code = COUNTRY_MAP.get(r.get("country") or "", ("🌐", r.get("country") or "", ""))
                gmt = (r.get("gmt") or "").strip()
                if not re.match(r"^\d{2}:\d{2}$", gmt):
                    continue
                hh, mm = map(int, gmt.split(":"))
                try:
                    local = datetime(day.year, day.month, day.day, hh, mm, tzinfo=ZoneInfo("America/New_York")).astimezone(KST)
                except Exception:  # noqa: BLE001
                    local = datetime(day.year, day.month, day.day, hh, mm, tzinfo=timezone.utc) + timedelta(hours=14)
                low = name.lower()
                imp = 3 if any(k in low for k in HIGH_IMPACT) else (2 if any(
                    k in low for k in ("housing", "confidence", "orders", "production", "sales", "claims")) else 1)
                out.append(
                    {
                        "date": local.strftime("%Y-%m-%d"),
                        "time": local.strftime("%H:%M"),
                        "title": name,
                        "country": code,
                        "flag": flag,
                        "cname": cname,
                        "importance": imp,
                        "forecast": (dehtml(r.get("consensus") or "") or "").strip(),
                        "previous": (dehtml(r.get("previous") or "") or "").strip(),
                    }
                )
    return out


SUMMARY_CACHE = DATA / "summary-cache.json"

CAL_PATH = DATA / "calendar-cache.json"


def build_calendar():
    log("[4/6] 경제 캘린더")
    rows = []
    source = "forexfactory"
    try:
        rows = fetch_json("https://nfs.faireconomy.media/ff_calendar_thisweek.json", timeout=20)
        CAL_PATH.write_text(json.dumps(rows, ensure_ascii=False), encoding="utf-8")
    except Exception as exc:  # noqa: BLE001
        log(f"  ! ForexFactory 실패: {exc}")
        rows = []

    picked = []
    today = datetime.now(KST).date()
    horizon = today + timedelta(days=10)
    if rows:
        seen = set()
        for r in rows:
            dt = parse_date(r.get("date"))
            if not dt:
                continue
            local = dt.astimezone(KST)
            if local.date() < today - timedelta(days=4) or local.date() > horizon:
                continue
            key = (r.get("title"), local.strftime("%Y%m%d%H"))
            if key in seen:
                continue
            seen.add(key)
            picked.append(
                {
                    "date": local.strftime("%Y-%m-%d"),
                    "time": local.strftime("%H:%M"),
                    "title": dehtml(r.get("title") or ""),
                    "country": r.get("country") or "",
                    "flag": FLAG.get(r.get("country"), "🌐"),
                    "importance": IMPACT.get(r.get("impact"), 1),
                    "forecast": (r.get("forecast") or "").strip(),
                    "previous": (r.get("previous") or "").strip(),
                }
            )
    # ForexFactory 이번 주 파일에는 앞으로의 일정이 없으므로 나스닥으로 다음 주를 채운다
    upcoming = nasdaq_calendar()
    have = {(p["date"], p["time"][:2]) for p in picked}
    for ev in upcoming:
        if (ev["date"], ev["time"][:2]) in have:
            continue
        picked.append(ev)
    source = f"{source}+nasdaq" if rows else "nasdaq"

    todayk = datetime.now(KST).date()

    def keep(p):
        try:
            d = datetime.strptime(p["date"], "%Y-%m-%d").date()
        except ValueError:
            return False
        if d <= todayk + timedelta(days=3):
            return True
        if d > todayk + timedelta(days=10):
            return False
        return p["importance"] >= 3

    picked = [p for p in picked if keep(p)]
    picked.sort(key=lambda x: (x["date"], x["time"]))
    picked = picked[:260]

    # 제목이 영어면 한국어로
    cache = load_cache()
    titles = [p["title"] for p in picked]
    if titles:
        ko = translate_batch(titles, cache)
        for p, k in zip(picked, ko):
            if k:
                p["title_ko"] = k
        save_cache(cache)
    uniq, seen2 = [], set()
    for p in picked:
        p["title"] = p.pop("title_ko", p["title"])
        if p.get("flag") and not p["title"].startswith(p["flag"]):
            p["title"] = f"{p['flag']} {p['title']}"
        key = (p["date"], p["time"], p["title"])
        if key in seen2:
            continue
        seen2.add(key)
        uniq.append(p)
    picked = uniq
    log(f"  · 일정 {len(picked)}건 ({source})")
    return picked


# ──────────────────────────────────────────────────────────────
# 생활비 (Numbeo)
# ──────────────────────────────────────────────────────────────
CITY_KO = {
    "Seoul": "서울", "New York": "뉴욕", "Tokyo": "도쿄", "London": "런던", "Paris": "파리",
    "Berlin": "베를린", "Singapore": "싱가포르", "Hong Kong": "홍콩", "Dubai": "두바이",
    "Sydney": "시드니", "Toronto": "토론토", "Bangkok": "방콕", "Taipei": "타이베이",
    "Beijing": "베이징", "Shanghai": "상하이", "Moscow": "모스크바", "Istanbul": "이스탄불",
    "Los Angeles": "로스앤젤레스", "Chicago": "시카고", "Madrid": "마드리드", "Rome": "로마",
}
COUNTRY_KO = {
    "South Korea": "대한민국", "United States": "미국", "Japan": "일본", "United Kingdom": "영국",
    "France": "프랑스", "Germany": "독일", "Singapore": "싱가포르", "China": "중국",
    "United Arab Emirates": "아랍에미리트", "Australia": "호주", "Canada": "캐나다",
    "Thailand": "태국", "Taiwan": "대만", "Russia": "러시아", "Turkey": "튀르키예",
    "Spain": "스페인", "Italy": "이탈리아",
}


def build_insight(articles):
    log("[5/6] 인사이트")
    cities = []
    url = "https://www.numbeo.com/cost-of-living/rankings_current.jsp"
    try:
        page = http_get(url, timeout=25).decode("utf-8", "replace")
        rows = re.findall(r"<tr[^>]*>(.*?)</tr>", page, re.S)
        parsed = {}
        for row in rows:
            m = re.search(
                r'<td class="cityOrCountryInIndicesTable"><a[^>]*>([^<]+)</a></td>(.*)',
                row,
                re.S,
            )
            if not m:
                continue
            city_full = html.unescape(m.group(1)).strip()
            nums = [re.sub(r"<[^>]+>", "", c).strip() for c in re.findall(r"<td[^>]*>(.*?)</td>", m.group(2), re.S)]
            nums = [n for n in nums if re.match(r"^-?\d+(\.\d+)?$", n)]
            if len(nums) < 6:
                continue
            parts = [x.strip() for x in city_full.split(",")]
            city, country = parts[0], parts[-1]
            parsed.setdefault(city, (
                nums[0],  # 생활비
                nums[1],  # 임대료
                nums[5],  # 구매력
                country,
            ))
        order = ["Seoul", "New York", "Tokyo", "London", "Paris", "Berlin", "Singapore", "Hong Kong", "Dubai", "Sydney", "Toronto", "Bangkok"]
        for name in order:
            if name in parsed:
                cost, rent, power, country = parsed[name]
                cities.append(
                    {
                        "name": CITY_KO.get(name, name),
                        "country": COUNTRY_KO.get(country, country),
                        "cost": cost,
                        "rent": rent,
                        "power": power,
                    }
                )
        m = re.search(r"(\d{4})[-.](\d{2})[-.](\d{2})", page)
        as_of = f"{m.group(1)}년 {int(m.group(2))}월 {int(m.group(3))}일" if m else ""
        if not as_of:
            as_of = datetime.now(KST).strftime("%Y년 %m월 %d일")
    except Exception as exc:  # noqa: BLE001
        log(f"  ! Numbeo 실패: {exc} — 저장한 값 사용")
        try:
            cached = json.loads((DATA / "numbeo-cache.json").read_text(encoding="utf-8"))
            cities = cached.get("cities", [])
            as_of = cached.get("asOf") or datetime.now(KST).strftime("%Y년 %m월 %d일")
        except Exception:  # noqa: BLE001
            as_of = datetime.now(KST).strftime("%Y년 %m월 %d일")

    topics = []
    for i, cat in enumerate(CATEGORIES):
        items = [a for a in articles if a["cat"] == cat["id"]][:24]
        if not items:
            continue
        words = {}
        for a in items:
            for t in a["tags"]:
                words[t] = words.get(t, 0) + 1
        top = [w for w, _ in sorted(words.items(), key=lambda kv: -kv[1])[:6]]
        topics.append(
            {
                "n": i + 1,
                "title": cat["label"],
                "desc": f"최근 수집 기사 {len(items)}건 · 핵심 키워드 {', '.join(top[:4]) if top else '—'}",
                "features": [a["title"] for a in items[:3]],
                "path": f"#/search?q={urllib.parse.quote(cat['label'])}",
                "cat": cat["id"],
            }
        )
    log(f"  · 도시 {len(cities)}곳 · 주제 {len(topics)}개")
    return {"cities": cities, "asOf": as_of, "topics": topics, "source": "Numbeo"}


# ──────────────────────────────────────────────────────────────
# 트렌드·연속 보도·홈
# ──────────────────────────────────────────────────────────────
def build_trends(articles):
    prev_path = DATA / "trends.json"
    prev = {}
    try:
        prev = json.loads(prev_path.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        prev = {}

    def count(window_hours):
        cutoff = now_utc() - timedelta(hours=window_hours)
        freq = {}
        for a in articles:
            if parse_date(a["publishedAt"]) < cutoff:
                continue
            for w in set(re.findall(r"[가-힣]{2,6}", a["title"])):
                if w in STOPWORDS or len(w) < 2:
                    continue
                freq[w] = freq.get(w, 0) + 1
        return freq

    def top(freq, n=10):
        items = sorted(freq.items(), key=lambda kv: (-kv[1], kv[0]))
        items = [(w, c) for w, c in items if c >= 2][:n]
        return items

    realtime = top(count(3))
    daily = top(count(24))

    prev_daily = {i["keyword"]: i for i in (prev.get("daily", {}) or {}).get("items", [])}
    prev_rank = {k: idx + 1 for idx, k in enumerate(prev_daily)}
    daily_items = []
    for idx, (kw, score) in enumerate(daily):
        item = {"keyword": kw, "score": score * 7}
        if kw in prev_rank:
            delta = prev_rank[kw] - (idx + 1)
            if delta > 0:
                item["rankChange"] = delta
        else:
            item["isNew"] = True
        daily_items.append(item)

    return {
        "updatedAt": iso(now_utc()),
        "realtime": {"window": "3h", "items": [{"keyword": k, "score": v * 8} for k, v in realtime]},
        "daily": {"items": daily_items},
    }


def build_stories(articles):
    cutoff = now_utc() - timedelta(hours=72)
    country_names = {c[0] for c in COUNTRIES} | {c[0] for c in CITIES}
    topic_buckets, country_buckets = {}, {}
    names = {}
    for a in articles:
        if parse_date(a["publishedAt"]) < cutoff:
            continue
        if not a["tags"]:
            continue
        topic = next((t for t in a["tags"] if t in TOPIC_TAGS), None)
        country = next((t for t in a["tags"] if t in country_names), None)
        if topic:
            key = topic
            label = " · ".join(x for x in (country, topic) if x) or topic
            topic_buckets.setdefault(key, []).append(a)
            names.setdefault(key, {})
            names[key][label] = names[key].get(label, 0) + 1
        elif country:
            country_buckets.setdefault(country, []).append(a)

    stories = []

    def push(key, items):
        if len(items) < 3:
            return False
        items = sorted(items, key=lambda a: a["publishedAt"], reverse=True)
        label = max(names.get(key, {key: 1}).items(), key=lambda kv: kv[1])[0]
        stories.append(
            {
                "slug": re.sub(r"[^가-힣A-Za-z0-9]", "", key)[:20] or "story",
                "title": label,
                "summary": items[0]["summary"],
                "count": len(items),
                "latestTitle": items[0]["title"],
                "latestSlug": items[0]["slug"],
                "publishedAt": items[0]["publishedAt"],
                "recent": [
                    {"title": i["title"], "slug": i["slug"], "publishedAt": i["publishedAt"]}
                    for i in items[:4]
                ],
                "cover": False,
            }
        )
        return True

    for key, items in sorted(topic_buckets.items(), key=lambda kv: -len(kv[1])):
        if len(stories) >= 8:
            break
        push(key, items)
    if len(stories) < 5:
        for key, items in sorted(country_buckets.items(), key=lambda kv: -len(kv[1])):
            if len(stories) >= 8:
                break
            if any(st["title"].split(" · ")[0] == key for st in stories):
                continue
            push(key, items)
    return stories


def build_map_events(articles, quakes):
    events = []
    cutoff = now_utc() - timedelta(hours=72)
    per_place = {}
    for a in articles:
        if a.get("lat") is None or parse_date(a["publishedAt"]) < cutoff:
            continue
        place = a.get("locationName") or "기타"
        per_place[place] = per_place.get(place, 0) + 1
        if per_place[place] > 8:
            continue
        events.append(
            {
                "lat": a["lat"],
                "lng": a["lng"],
                "title": a["title"],
                "cat": a["cat"],
                "breaking": a["breaking"],
                "slug": a["slug"],
                "place": place,
                "source": a["source"],
                "radius": 90,
            }
        )

    for q in quakes:
        events.append(
            {
                "lat": q["lat"],
                "lng": q["lng"],
                "title": f"규모 {q['mag']} 지진 · {q['place'] or '해역'}",
                "cat": "disaster",
                "breaking": q["mag"] >= 6,
                "slug": "",
                "place": q["place"] or "",
                "source": "USGS",
                "radius": 120,
                "url": q["url"],
            }
        )

    events.sort(key=lambda e: (not e["breaking"], e["cat"]))
    return events[:170]


def build_sources(articles):
    counts = {}
    for a in articles:
        counts.setdefault((a["source"], a["sourceUrl"]), 0)
        counts[(a["source"], a["sourceUrl"])] += 1
    rows = [
        {"name": name, "url": url, "count": n}
        for (name, url), n in sorted(counts.items(), key=lambda kv: -kv[1])
    ]
    return rows


def slim(a):
    return {k: v for k, v in a.items() if k != "paragraphs"}


def main():
    t0 = time.time()
    articles = build_articles()
    quakes = build_quakes()
    kev = build_kev()
    market = build_market()
    calendar = build_calendar()
    insight = build_insight(articles)
    trends = build_trends(articles)
    stories = build_stories(articles)
    map_events = build_map_events(articles, quakes)
    sources = build_sources(articles)

    # CISA KEV 는 일반 기사로 넣는다
    cache = load_cache()
    if kev:
        titles = translate_batch([k["title"] for k in kev], cache)
        for k, t in zip(kev, titles):
            if t:
                k["title"] = t
    for k in kev:
        art = {
            "slug": slugify(k["title"], "CISA", k["date"]),
            "title": k["title"],
            "summary": k["summary"],
            "paragraphs": [k["summary"]],
            "cat": "general",
            "catLabel": CAT_LABEL["general"],
            "breaking": False,
            "tags": ["사이버", "취약점", "CISA"],
            "publishedAt": iso(k["date"]),
            "locationName": "미국",
            "lat": 38.9,
            "lng": -77.03,
            "source": "CISA",
            "sourceUrl": "https://www.cisa.gov/known-exploited-vulnerabilities-catalog",
            "link": k["link"],
            "lang": "en",
            "cover": False,
        }
        articles.insert(0, art)
    articles.sort(key=lambda a: a["publishedAt"], reverse=True)

    # 홈
    now = now_utc()
    breaking = [a for a in articles if a["breaking"] and parse_date(a["publishedAt"]) > now - timedelta(hours=6)]
    if len(breaking) < 4:
        breaking += [a for a in articles if a["cat"] in ("conflict", "disaster")][: 4 - len(breaking)]
    breaking = breaking[:8]

    cat_weight = {"conflict": 4, "diplomacy": 3, "economy": 2, "disaster": 3, "sports": 1, "general": 0}

    def score(a):
        s = cat_weight.get(a["cat"], 0)
        if a["breaking"]:
            s += 3
        loc = a["locationName"] or ""
        if loc and loc not in ("서울", "대한민국", "부산", "인천", "대구", "광주", "대전"):
            s += 2
        if len(a["title"]) < 14:
            s -= 2
        return s

    pool = [a for a in articles if a["cat"] != "sports"]
    domestic = ("서울", "대한민국", "부산", "인천", "대구", "광주", "대전", "울산", "수원")
    ranked = sorted(pool, key=lambda a: (score(a), a["publishedAt"]), reverse=True)
    intl = [a for a in ranked if a["locationName"] and a["locationName"] not in domestic]
    featured = []
    used_countries = {}
    for a in intl:
        if len(featured) >= 6:
            break
        country = a["locationName"] or "-"
        if used_countries.get(country, 0) >= 1 and len(featured) < 5:
            continue
        featured.append(a)
        used_countries[country] = used_countries.get(country, 0) + 1
    for a in ranked:
        if len(featured) >= 6:
            break
        if a not in featured:
            featured.append(a)

    themes = []
    weak = {"경찰", "구속", "기소", "소송", "재판", "판결", "피해", "사상", "부상", "구조", "복구",
            "대피", "실종", "검찰", "국회", "정부", "대통령", "선거", "투표", "개표"}

    def add_theme(t):
        if not t or t in weak or len(t) > 12 or t in themes:
            return
        if any(x != t and x.startswith(t + " · ") for x in themes):
            return
        themes.append(t)

    for st in stories:
        add_theme(st["title"])
    for a in articles[:90]:
        for t in a["tags"]:
            add_theme(t)
            if len(themes) >= 12:
                break
        if len(themes) >= 12:
            break
    themes = themes[:12]

    home = {
        "generatedAt": iso(now),
        "breaking": [{"title": a["title"], "slug": a["slug"], "publishedAt": a["publishedAt"], "source": a["source"]} for a in breaking],
        "featured": [slim(a) for a in featured[:6]],
        "feed": {"items": [slim(a) for a in articles[:12]], "nextCursor": 12},
        "stories": stories,
        "trends": trends,
        "market": market["market"],
        "mapEvents": map_events,
        "themes": themes,
        "categories": CATEGORIES,
    }

    (DATA / "feed.json").write_text(
        json.dumps({"generatedAt": iso(now), "articles": articles}, ensure_ascii=False),
        encoding="utf-8",
    )
    (DATA / "home.json").write_text(json.dumps(home, ensure_ascii=False), encoding="utf-8")
    (DATA / "market.json").write_text(
        json.dumps({**market, "calendar": calendar, "updatedAt": iso(now)}, ensure_ascii=False),
        encoding="utf-8",
    )
    (DATA / "map-events.json").write_text(json.dumps(map_events, ensure_ascii=False), encoding="utf-8")
    (DATA / "insight.json").write_text(json.dumps(insight, ensure_ascii=False), encoding="utf-8")
    (DATA / "trends.json").write_text(json.dumps(trends, ensure_ascii=False), encoding="utf-8")
    (DATA / "sources.json").write_text(json.dumps(sources, ensure_ascii=False), encoding="utf-8")

    # 캘린더는 market.json 에만 두고, 별도 '시장 신호' 목록도 만든다
    nowk = datetime.now(KST)
    def _future(c):
        try:
            return datetime.strptime(c["date"] + " " + c["time"], "%Y-%m-%d %H:%M").replace(tzinfo=KST) >= nowk - timedelta(hours=2)
        except Exception:  # noqa: BLE001
            return False
    pri = {"USD": 0, "EUR": 1, "KRW": 2, "CNY": 3, "JPY": 4}
    signals = sorted(
        [c for c in calendar if c["importance"] >= 3 and _future(c)],
        key=lambda c: (pri.get(c.get("country"), 9), c["date"], c["time"]),
    )[:6]
    mj = json.loads((DATA / "market.json").read_text(encoding="utf-8"))
    mj["signals"] = [
        {
            "title": c["title"],
            "summary": " · ".join(x for x in [f"예상 {c['forecast']}" if c["forecast"] else "", f"이전 {c['previous']}" if c["previous"] else ""] if x) or "주요 발표 예정",
            "status": "confirmed",
            "publishedAt": f"{c['date']}T{c['time']}:00+09:00",
            "country": c["country"],
        }
        for c in signals
    ]
    (DATA / "market.json").write_text(json.dumps(mj, ensure_ascii=False), encoding="utf-8")

    log(
        f"완료: 기사 {len(articles)} · 지도 {len(map_events)} · 지진 {len(quakes)} · "
        f"일정 {len(calendar)} · {time.time() - t0:.1f}s"
    )


if __name__ == "__main__":
    main()

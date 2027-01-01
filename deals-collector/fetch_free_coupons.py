#!/usr/bin/env python3
"""전 분야 무료쿠폰·0원 딜 실시간 수집기 — plus/free-deals/

매일 새벽 자동 수집(sync_static_pages.py → sync_free_coupons)에서 불린다.
공개적으로 HTTP 200으로 안정적으로 읽히는 소스만 쓴다(2026-12-18 확인):
  · Google 뉴스 검색 RSS (hl=ko&gl=KR) — 키워드 40개
  · 뽐뿌·알구몬·클리앙·올리브영·CGV·세븐일레븐 등은 403/타임아웃이라 쓰지 않는다.

하는 일
  1) 키워드별 RSS 수집 → 제목 정리 → 광고·산업기사·오래된 기사 제거 → 중복 제거
  2) 카페·음료 / 배달·외식 / 편의점·마트 / 영화·문화 / 쇼핑·뷰티 / 앱·포인트 / 생활·기타 분류
  3) Google 뉴스 링크를 원문 언론사 주소로 풀어 둔다(googlenewsdecoder, 실패하면 그대로 둠)
  4) **쿠폰을 실제로 받을 수 있는 공식 링크를 붙인다** (coupon_hubs.py)
     · 기사 본문에 걸린 pf.kakao.com(톡채널)·구글폼·브랜드 공식 도메인 링크를 먼저 찾고
     · 없으면 제목의 브랜드로 브랜드 공식 쿠폰·이벤트 페이지를 붙인다
     · 둘 다 없는 기사는 **버린다** — 뉴스 기사만 있는 항목은 이제 싣지 않는다
  5) 맨 위에 '클릭 한 번에 받는 쿠폰'(공식 앱·이벤트 큐레이션) 블록을 함께 그린다
  6) plus/free-deals/free-coupons-data.js 로 저장
  7) plus/free-deals/index.html 의 <!-- FREE-COUPONS:START --> ~ END 블록을 다시 그린다

실행
  python3 deals-collector/fetch_free_coupons.py            # 수집 + 페이지 반영
  python3 deals-collector/fetch_free_coupons.py --dry-run  # 수집만, 파일은 안 건드림
  python3 deals-collector/fetch_free_coupons.py --days 3 --limit 36 --no-decode
"""

from __future__ import annotations

import argparse
import difflib
import json
import re
import sys
import time
import unicodedata
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from html import escape
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import coupon_hubs  # noqa: E402  (같은 폴더 — 브랜드별 공식 쿠폰 링크 표)

ROOT = Path(__file__).resolve().parent.parent
PAGE = ROOT / "plus" / "free-deals" / "index.html"
DATA_JS = ROOT / "plus" / "free-deals" / "free-coupons-data.js"
URL_CACHE = Path(__file__).resolve().parent / "free_coupon_url_cache.json"

KST = timezone(timedelta(hours=9))
UA = ("Mozilla/5.0 (Linux; Android 13; SM-S918N) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/120.0 Mobile Safari/537.36")
START = "<!-- FREE-COUPONS:START -->"
END = "<!-- FREE-COUPONS:END -->"
FOLD = 6          # 처음에 보여 줄 카드 수 (나머지는 '더 보기')

# ── 수집 키워드 (query, 카테고리 힌트) ────────────────────────────────
QUERIES = [
    ("무료 쿠폰", None),
    ("쿠폰 증정", None),
    ("선착순 무료 증정", None),
    ("0원 특가", None),
    ("무료 이벤트 응모", None),
    ("무료 증정 이벤트", None),
    ("카페 쿠폰 증정", "cafe"),
    ("커피 쿠폰 이벤트", "cafe"),
    ("배달 쿠폰 할인", "delivery"),
    ("패스트푸드 쿠폰", "delivery"),
    ("편의점 1+1 행사", "cvs"),
    ("마트 할인 행사", "cvs"),
    ("올리브영 세일 쿠폰", "beauty"),
    ("무신사 쿠폰", "beauty"),
    ("영화 무료 관람 이벤트", "culture"),
    ("전시 무료 관람", "culture"),
    ("행운퀴즈 정답", "point"),
    ("앱테크 포인트 적립", "point"),
    ("통신사 멤버십 혜택", "point"),
    ("무료 이모티콘", "point"),
    ("쿠폰 받아가세요", None),
    ("오늘의 쿠폰", None),
    ("쿠폰 할인 이벤트", None),
    ("무료 배달 이벤트", "delivery"),
    ("편의점 할인 행사", "cvs"),
    ("이마트 행사", "cvs"),
    ("GS25 행사", "cvs"),
    ("스타벅스 이벤트", "cafe"),
    ("CGV 이벤트", "culture"),
    ("무료 관람", "culture"),
    ("기프티콘 증정", "point"),
    ("뷰티 쿠폰", "beauty"),
    ("앱 쿠폰 할인", "point"),
    ("무료 체험 이벤트", None),
    # 2026-12-18 추가 — 뉴스 대신 실제로 쿠폰을 받는 기사가 더 걸리게
    ("앱 쿠폰 증정", None),
    ("쿠폰 다운로드 이벤트", None),
    ("선착순 쿠폰", None),
    ("무료 쿠폰 배포", None),
    ("1+1 쿠폰 이벤트", None),
    ("브랜드 쿠폰 이벤트", None),
]

CATS = [
    ("cafe", "☕ 카페·음료"),
    ("delivery", "🍔 배달·외식"),
    ("cvs", "🏪 편의점·마트"),
    ("culture", "🎬 영화·문화"),
    ("beauty", "🛍 쇼핑·뷰티"),
    ("point", "📱 앱·포인트"),
    ("life", "🎁 생활·기타"),
]
CAT_LABEL = dict(CATS)

# ── 거르기 규칙 ──────────────────────────────────────────────────────
# 제목에 혜택 말이 얼마나 또렷한지로 점수를 매긴다. '이벤트'만 있는 기사
# (화보·칼럼·행사 스케치)는 혜택이 아니라서 뺀다.
SCORE = [
    (r"쿠폰", 3), (r"증정", 3), (r"무료", 2), (r"(?<!\d)0원", 3),
    (r"1\+1|2\+1|반값|무상|사은품", 2), (r"선착순", 1), (r"응모|나눔", 1),
    (r"배포|지급", 1), (r"적립|포인트|리워드|기프티콘", 1), (r"할인|세일", 1),
]
MIN_SCORE = 3
# 제목에 이 말이 하나도 없으면 쿠폰·증정 기사로 보지 않는다(단순 행사·세일 기사 줄이기)
STRONG = re.compile(r"쿠폰|증정|무료|(?<!\d)0원|선착순|1\+1|2\+1|기프티콘|이모티콘|무료배포", re.I)
# 혜택이 아니라 산업·정치·사건 기사
BLOCK = ("주가", "증시", "코스피", "코스닥", "환율", "금리", "부동산", "아파트",
         "선거", "국회", "검찰", "경찰", "구속", "기소", "재판", "사고", "사망",
         "부고", "화재", "폭행", "음주", "마약", "영업이익", "실적", "매출",
         "전망", "분석", "칼럼", "논평", "인사", "임명", "로또", "복권",
         "당첨번호", "전쟁", "격화", "공방", "판도", "면담", "공정위", "논란",
         "고발", "소송", "파업", "태풍", "지진", "한파주의보",
         # 혜택이 아닌 가격·부동산·기획 기사
         "인하", "인상", "분양", "청약", "도시개발", "입주", "화보", "트렌드워치",
         "팩트체크", "사설", "기고", "기자회견", "판매량", "돌파", "출시",
         # 의료·테크·기획 기사
         "비급여", "수술", "골종양", "치료", "임상", "봇", "비상", "쓸어담",
         "굴러들어와", "설 자리", "인수", "투자 유치",
         # 도박·성인 스팸
         "슬롯", "고스톱", "카지노", "바카라", "토토", "파친코", "야동", "성인",
         # 사행성(애드센스·사이트 기준) — 로또·복권과 같이 뺀다
         "경마", "마사회", "렛츠런", "경정", "스포츠토토",
         # 게임 아이템·PC 부품 딜은 '무료쿠폰'과 결이 달라 뺀다
         "게임", "RTX", "그래픽카드", "데스크탑", "노트북", "스팀", "콘솔",
         # 마케팅 칼럼·업계 분석
         "이탈 고객", "본전", "효과 있나요", "써보니",
         # 2026-12-18 추가: 쿠폰과 무관한 기사·칼럼(사용자 지적)
         "비법", "꿀팁", "현금화", "ai비서", "버드", "고향사랑", "기부제", "기부하면",
         "체험기", "구독하면", "공모", "당첨자", "낱말", "가로세로", "특전", "굿즈",
         "무대인사", "n차", "포토카드", "웨딩", "레시피", "맛집", "후기", "실적",
         "기부", "수다 한 스푼", "칼럼", "토크")
# 광고·낚시성 매체
BAD_SOURCE = ("네이버 프리미엄콘텐츠", "naver blog", "blog naver", "simply wall st",
              "미주중앙일보", "다나와", "jablíčkář", "patron times", "패트론타임스",
              "vietnam.vn", "sortiraparis", "brunch.co.kr", "jumpball", "게임스.gg")

BRANDS = [
    # 카페·음료
    ("스타벅스", "cafe"), ("메가커피", "cafe"), ("메가mgc", "cafe"), ("컴포즈", "cafe"),
    ("이디야", "cafe"), ("투썸", "cafe"), ("파리바게뜨", "cafe"), ("뚜레쥬르", "cafe"),
    ("던킨", "cafe"), ("배스킨", "cafe"), ("크리스피", "cafe"), ("빽다방", "cafe"),
    ("커피", "cafe"), ("카페", "cafe"), ("디저트", "cafe"), ("베이커리", "cafe"),
    # 배달·외식
    ("배달의민족", "delivery"), ("배민", "delivery"), ("쿠팡이츠", "delivery"),
    ("요기요", "delivery"), ("땡겨요", "delivery"), ("배달", "delivery"),
    ("치킨", "delivery"), ("피자", "delivery"), ("버거킹", "delivery"),
    ("맥도날드", "delivery"), ("롯데리아", "delivery"), ("kfc", "delivery"),
    ("노브랜드버거", "delivery"), ("교촌", "delivery"), ("bhc", "delivery"), ("bbq", "delivery"),
    ("외식", "delivery"), ("프랜차이즈", "delivery"), ("식당", "delivery"),
    ("레스토랑", "delivery"), ("뷔페", "delivery"), ("초밥", "delivery"),
    # 편의점·마트
    ("gs25", "cvs"), ("cu", "cvs"), ("세븐일레븐", "cvs"), ("이마트24", "cvs"),
    ("이마트", "cvs"), ("롯데마트", "cvs"), ("홈플러스", "cvs"), ("코스트코", "cvs"),
    ("하나로마트", "cvs"), ("농협", "cvs"), ("마트", "cvs"), ("전단", "cvs"),
    # 영화·문화
    ("cgv", "culture"), ("메가박스", "culture"), ("롯데시네마", "culture"),
    ("영화", "culture"), ("극장", "culture"), ("공연", "culture"), ("전시", "culture"),
    ("뮤지컬", "culture"), ("콘서트", "culture"), ("미술관", "culture"),
    ("박물관", "culture"), ("도서", "culture"), ("독서", "culture"),
    ("놀이공원", "culture"), ("테마파크", "culture"), ("에버랜드", "culture"), ("롯데월드", "culture"),
    # 쇼핑·뷰티
    ("올리브영", "beauty"), ("무신사", "beauty"), ("다이소", "beauty"),
    ("화장품", "beauty"), ("뷰티", "beauty"), ("백화점", "beauty"), ("아울렛", "beauty"),
    ("무신사", "beauty"), ("유니클로", "beauty"), ("이커머스", "beauty"),
    ("쇼핑", "beauty"), ("패션", "beauty"), ("세일", "beauty"), ("의류", "beauty"),
    # 앱·포인트
    ("토스", "point"), ("네이버페이", "point"), ("카카오페이", "point"), ("페이코", "point"),
    ("행운퀴즈", "point"), ("퀴즈", "point"), ("앱테크", "point"), ("포인트", "point"),
    ("적립", "point"), ("리워드", "point"), ("캐시백", "point"), ("멤버십", "point"),
    ("통신사", "point"), ("sk텔레콤", "point"), ("kt", "point"), ("유플러스", "point"),
    ("이모티콘", "point"), ("카카오톡", "point"), ("앱", "point"),
]


# ── 유틸 ────────────────────────────────────────────────────────────
def norm(s: str) -> str:
    s = unicodedata.normalize("NFKC", s or "").lower()
    return re.sub(r"[^0-9a-z가-힣]", "", s)


def strip_source(title: str, source: str) -> str:
    t = (title or "").strip()
    for tail in (f" - {source}", f" - {source} ", " - "):
        if tail and t.endswith(tail.rstrip()):
            t = t[: -len(tail)].rstrip(" -")
            break
    # '… [ 신아일보 강동완 기자 ]' 같은 꼬리 제거
    # ID·보도자료·기자 꼬리 제거
    t = re.sub(r"^\s*\[(보도자료|자료|포토|영상)\]\s*", "", t)
    t = re.sub(r"\[\s*[^\[\]]{0,20}기자\s*\]\s*$", "", t)
    t = re.sub(r"\s*:\s*(naver|blog naver|네이버 블로그)\s*$", "", t, flags=re.I)
    return re.sub(r"\s+", " ", t).strip(" -–—|")


def kst(dt: datetime) -> datetime:
    return dt.astimezone(KST)


def fmt_when(dt: datetime) -> str:
    return f"{dt.month}월 {dt.day}일 {dt.hour:02d}:{dt.minute:02d}"


def ago_text(dt: datetime, now: datetime) -> str:
    """'N일 전'은 경과 시간을 24시간으로 나눈 값이 아니라 KST 날짜 차이로 센다.
    (예: 12/25 13:27 → 12/28 04:21 은 2일 14시간이지만 '3일 전'이 맞다 — 예전엔 2일 전으로 1일 모자랐다.)"""
    dt = dt.astimezone(KST)
    now = now.astimezone(KST)
    gap = now - dt
    mins = int(gap.total_seconds() // 60)
    if mins < 60:
        return f"{max(mins, 1)}분 전"
    days = (now.date() - dt.date()).days
    if days <= 0:
        return f"{mins // 60}시간 전"
    return f"{days}일 전"


def http_get(url: str, timeout: int = 20, tries: int = 2) -> bytes:
    last = None
    for i in range(tries):
        try:
            req = urllib.request.Request(url, headers={
                "User-Agent": UA,
                "Accept": "application/rss+xml,application/xml,text/xml,*/*",
                "Accept-Language": "ko-KR,ko;q=0.9",
            })
            with urllib.request.urlopen(req, timeout=timeout) as r:
                if r.status != 200:
                    raise RuntimeError(f"HTTP {r.status}")
                return r.read()
        except Exception as e:  # noqa: BLE001
            last = e
            if i + 1 < tries:
                time.sleep(1.2)
    raise RuntimeError(f"{url} → {last}")


def rss_items(query: str, days: int) -> list[dict]:
    q = query if re.search(r"when:\d+d", query) else f"{query} when:{days}d"
    url = ("https://news.google.com/rss/search?q=" + urllib.parse.quote(q)
           + "&hl=ko&gl=KR&ceid=KR:ko")
    raw = http_get(url)
    root = ET.fromstring(raw)
    out = []
    for it in root.findall("./channel/item"):
        title = it.findtext("title") or ""
        link = it.findtext("link") or ""
        pub = it.findtext("pubDate") or ""
        src_el = it.find("source")
        source = (src_el.text if src_el is not None else "") or ""
        try:
            dt = kst(parsedate_to_datetime(pub))
        except Exception:  # noqa: BLE001
            continue
        if not title or not link:
            continue
        out.append({"title": title, "link": link, "published": dt, "source": source})
    return out


def has_word(low: str, word: str) -> bool:
    """짧은 영문 브랜드(cu·kt·cgv)는 단어 경계로만 잡는다('custom' 오검출 방지)."""
    if re.fullmatch(r"[a-z0-9]{1,4}", word):
        return re.search(rf"(?<![a-z0-9]){re.escape(word)}(?![a-z0-9])", low) is not None
    return word in low


def classify(title: str, hint: str | None) -> str:
    low = title.lower()
    hits: dict[str, int] = {}
    for word, cat in BRANDS:
        if has_word(low, word):
            hits[cat] = hits.get(cat, 0) + 1
    if not hits:
        return hint or "life"
    best = max(hits.values())
    tied = [c for c, n in hits.items() if n == best]
    if hint and hint in tied:
        return hint
    for key, _ in CATS:  # 카테고리 순서대로 첫 번째
        if key in tied:
            return key
    return tied[0]


def brand_of(title: str) -> str:
    low = title.lower()
    for word, _ in BRANDS:
        if len(word) >= 3 and has_word(low, word):
            return word
    return ""


BAD_HOST = ("sortiraparis", "vietnam.vn", "unite.ai", "brunch.co.kr",
            "jumpball", "games.gg", "theleader.co.kr", "wowtoday.co.kr",
            "openads", "mbiz.heraldcorp",
            ".com.br", ".vn/", ".ru/", "casino", "slot")


def benefit_score(title: str) -> int:
    low = title.lower()
    return sum(w for pat, w in SCORE if re.search(pat, low, re.I))


def keep(title: str, source: str) -> bool:
    low = title.lower()
    src = (source or "").lower()
    if any(b in low for b in BLOCK):
        return False
    if " vs " in f" {low} ":
        return False
    if any(b in src for b in BAD_SOURCE):
        return False
    if len(title) < 12:
        return False
    if re.match(r"\s*\[[^\]]{0,12}(시|군|구)\]", title):   # 지자체 기부·홍보 기사
        return False
    if not STRONG.search(title):      # 쿠폰·증정·무료 같은 말이 아예 없는 기사
        return False
    return benefit_score(title) >= MIN_SCORE


STOP = {"오늘", "관련", "진행", "개최", "위한", "대한", "통해", "까지", "부터",
        "단독", "종합", "속보", "영상", "포토", "뉴스", "기자", "우리", "이번",
        "내년", "올해", "연말", "모두", "이벤트", "혜택", "신규", "최대"}

# 같은 공식 쿠폰 페이지로 가는 두 번째 기사라도, 제목에 이 말들 말고 뚜렷한 단어가
# 2개 이상 겹치면 같은 사건을 다룬 중복 기사로 본다(예: '쿠팡플레이 슬픈 열대 0원', '배민 다회용기').
EVENT_GENERIC = {"쿠폰", "할인", "무료", "증정", "행사", "이벤트", "프로모션",
                 "혜택", "고객", "최대", "신규", "런칭", "오픈", "배포", "진행"}


JOSA = ("에서는", "에서도", "에게는", "으로는", "이라고", "라는", "이라는", "에서",
        "에게", "으로", "부터", "까지", "보다", "처럼", "라고", "들이", "들은",
        "을", "를", "이", "가", "은", "는", "의", "에", "도", "만", "와", "과",
        "로", "며", "고", "면", "야", "요")


def stem(w: str) -> str:
    for j in JOSA:
        if w.endswith(j) and len(w) - len(j) >= 2:
            return w[: -len(j)]
    return w


def tokens(title: str) -> set[str]:
    out = set()
    for w in re.split(r"[\s\[\]()'\"‘’“”「」·,~…\-–—|/]+", title.lower()):
        w = re.sub(r"[^0-9a-z가-힣%]", "", w)
        if len(w) >= 2 and not w.isdigit():
            w = stem(w)
            if w not in STOP and len(w) >= 2:
                out.add(w)
    return out


def is_dup(a: set[str], b: set[str]) -> bool:
    """같은 사건을 여러 매체가 쓴 기사(제목만 다른 경우)를 같은 것으로 본다."""
    if not a or not b:
        return False
    inter = len(a & b)
    short = min(len(a), len(b))
    if inter >= 3 and inter / short >= 0.55:
        return True
    # '위키트리, 리워드 오픈'처럼 짧은 제목은 두 단어만 겹쳐도 같은 기사로 본다
    return inter >= 2 and short <= 4


def dedupe(items: list[dict]) -> list[dict]:
    kept: list[dict] = []
    seen_links: set[str] = set()
    for it in items:
        key = it["link"].split("?")[0]
        if key in seen_links:
            continue
        n = norm(it["title"])[:70]
        tk = tokens(it["title"])
        dup = False
        for k in kept:
            if is_dup(tk, k["_tk"]) or difflib.SequenceMatcher(None, n, k["_n"]).ratio() > 0.86:
                dup = True
                break
        if dup:
            continue
        it["_n"] = n
        it["_tk"] = tk
        seen_links.add(key)
        kept.append(it)
    return kept


def load_cache() -> dict:
    try:
        return json.loads(URL_CACHE.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return {}


def save_cache(cache: dict) -> None:
    try:
        URL_CACHE.write_text(json.dumps(cache, ensure_ascii=False, indent=0),
                             encoding="utf-8")
    except Exception:  # noqa: BLE001
        pass


def decode_links(items: list[dict], enabled: bool = True) -> None:
    """Google 뉴스 링크를 원문 언론사 주소로 바꾼다. 실패하면 그대로 둔다."""
    cache = load_cache()
    if not enabled:
        for it in items:
            it["url"] = cache.get(it["link"], {}).get("url") or it["link"]
        return
    try:
        from googlenewsdecoder import gnewsdecoder  # type: ignore
    except Exception:  # noqa: BLE001
        print("  · googlenewsdecoder 없음 → Google 뉴스 링크로 둡니다")
        for it in items:
            it["url"] = cache.get(it["link"], {}).get("url") or it["link"]
        return

    fails = 0
    for it in items:
        hit = cache.get(it["link"])
        if hit and hit.get("url"):
            it["url"] = hit["url"]
            continue
        if fails >= 8:
            it["url"] = it["link"]
            continue
        try:
            res = gnewsdecoder(it["link"])
            url = (res or {}).get("decoded_url") if isinstance(res, dict) else None
            if url and url.startswith("http"):
                it["url"] = url
                cache[it["link"]] = {"url": url, "at": datetime.now(KST).isoformat(timespec="minutes")}
                fails = 0
            else:
                it["url"] = it["link"]
                fails += 1
        except Exception:  # noqa: BLE001
            it["url"] = it["link"]
            fails += 1
        time.sleep(0.15)
    save_cache(cache)


# ── 렌더 ────────────────────────────────────────────────────────────
def attach_coupon_links(items: list[dict], workers: int = 8) -> list[dict]:
    """각 항목에 '쿠폰 받으러 가기' 링크를 붙이고, 붙일 링크가 없는 항목은 버린다.

    ① 기사 본문에 걸린 공식 링크(pf.kakao.com 툭채널·구글폼·브랜드 도메인)
    ② 없으면 제목의 브랜드 → 브랜드 공식 쿠폰·이벤트 페이지(coupon_hubs.LINK_MAP)
    둘 다 없으면 그 기사는 쿠폰을 받을 수 있는 곳으로 이어지지 않으므로 실지 않는다.
    """

    def one(it: dict) -> dict | None:
        url = it.get("url") or ""
        it["coupon_url"], it["coupon_label"] = "", ""
        if url.startswith("http") and not coupon_hubs.is_press_host(coupon_hubs._host_of(url)):
            ent = coupon_hubs.OFFICIAL.get(coupon_hubs._host_of(url))
            if ent:
                it["coupon_url"], it["coupon_label"] = url, ent["name"] + " 공식"
        if not it["coupon_url"] and url.startswith("http"):
            try:
                raw = http_get(url, timeout=12, tries=1)
                hit = coupon_hubs.body_link(raw.decode("utf-8", "replace"), url, it["title"])
                if hit:
                    it["coupon_url"], it["coupon_label"] = hit[0], hit[1] + " 공식"
            except Exception:  # noqa: BLE001
                pass
        if not it["coupon_url"]:
            ent = coupon_hubs.pick_link(it["title"])
            if ent:
                it["coupon_url"], it["coupon_label"] = ent["url"], ent["name"]
                if ent["cat"] and not it.get("cat_locked"):
                    it["cat"] = ent["cat"]
        if not it["coupon_url"]:
            return None
        it["article_url"] = "" if it["coupon_url"] == url else url
        return it

    with ThreadPoolExecutor(max_workers=workers) as ex:
        return [r for r in ex.map(one, items) if r]


def render_hub() -> str:
    """맨 위 '클릭 한 번에 받는 쿠폰' — 공식 앱·이벤트 페이지 큐레이션."""
    emoji = {"통신사": "📶", "편의점": "🏪", "배달·외식": "🍔",
             "카페·영화": "☕", "쇼핑·페이": "🛒"}
    out = ['<div class="hub" id="couponHub">',
           '<p class="hub-lead">🎟️ <b>클릭 한 번에 받는 쿠폰</b> — 전부 각 사 공식 앱·이벤트 페이지입니다</p>']
    for g in coupon_hubs.GROUP_ORDER:
        rows = [e for e in coupon_hubs.LINK_MAP if e["hub"] and e["group"] == g]
        if not rows:
            continue
        out.append(f'<p class="hub-g">{emoji.get(g, "•")} {escape(g)}</p>')
        out.append('<div class="hub-grid">')
        for e in rows:
            ios = f' data-ios="{escape(e["ios"], quote=True)}"' if e.get("ios") else ""
            out.append(
                f'<a class="hub-a" href="{escape(e["url"], quote=True)}"{ios} '
                f'target="_blank" rel="noopener noreferrer">'
                f'<span class="hub-n"><b>{escape(e["name"])}</b><i>받기 ↗</i></span>'
                f'<small>{escape(e["what"])}</small></a>')
        out.append('</div>')
    out.append('</div>')
    return "".join(out)


def render(items: list[dict], meta: dict) -> str:
    counts = {"all": len(items)}
    for it in items:
        counts[it["cat"]] = counts.get(it["cat"], 0) + 1
    chips = [f'<button type="button" class="chip on" data-c="all" aria-pressed="true">전체 <b>{len(items)}</b></button>']
    for key, label in CATS:
        n = counts.get(key, 0)
        if not n:
            continue
        chips.append(f'<button type="button" class="chip" data-c="{key}" aria-pressed="false">'
                     f'{label} <b>{n}</b></button>')

    lis = []
    for it in items:
        dt = it["published"]
        news = ""
        if it.get("article_url"):
            news = (f'<a class="lv-news" href="{escape(it["article_url"], quote=True)}" '
                    f'target="_blank" rel="noopener noreferrer">소식 보기</a>')
        lis.append(
            f'<li class="lv" data-c="{it["cat"]}">'
            f'<div class="lv-card">'
            f'<a class="lv-main" href="{escape(it["coupon_url"], quote=True)}" '
            f'target="_blank" rel="noopener noreferrer"><span class="lv-t">{escape(it["title"])}</span></a>'
            f'<div class="lv-m"><a class="lv-go" href="{escape(it["coupon_url"], quote=True)}" '
            f'target="_blank" rel="noopener noreferrer">쿠폰 받으러 가기 ↗</a>'
            f'<span class="lv-src">{escape(it["coupon_label"] or it["source"] or "공식")}</span>'
            f'<time datetime="{dt.isoformat(timespec="minutes")}" title="{fmt_when(dt)}">'
            f'{ago_text(dt, meta["now"])}</time>'
            f'{news}</div>'
            f'</div></li>')

    stamp = fmt_when(meta["now"])
    # 2027-01-02: 목록은 최근 일주일 안에 올라온 소식을 최신순으로 담는다 —
    # '오늘 새로'라고 적으면 12/31·12/30 기사가 1/2 화면에 뜰 때 어긋나므로 실제 범위를 적는다.
    if items:
        oldest = min(it["published"] for it in items)
        span_days = max(1, (meta["now"].date() - oldest.date()).days + 1)
    else:
        span_days = 1
    span_txt = "오늘 올라온" if span_days <= 1 else f"최근 {span_days}일 사이에 올라온"
    return "\n".join([
        START,
        render_hub(),
        f'<p class="hub-note">👇 아래는 {span_txt} 쿠폰 소식입니다(최신순). 제목을 누르면 <b>쿠폰 받는 곳</b>으로,'
        f' 오른쪽 <b>소식 보기</b>를 누르면 기사로 갑니다.</p>',
        f'<div class="lv-chips chips" id="liveChips" role="group" aria-label="분야별로 걸러 보기">'
        + "".join(chips) + "</div>",
        f'<ul class="lv-list" id="liveList">{"".join(lis)}</ul>',
        f'<p class="lv-empty" id="liveEmpty" hidden>이 분야에 올라온 소식이 없습니다. 다른 칸을 눌러 보세요.</p>',
        f'<button type="button" class="lv-more" id="liveMore" data-fold="{FOLD}">'
        f'나머지 {max(len(items) - FOLD, 0)}건 더 보기</button>',
        f'<p class="lv-meta" id="liveMeta">📡 {stamp} 자동 수집 · {len(items)}건 · '
        f'Google 뉴스 검색 {meta["queries"]}개 키워드 · 제목을 누르면 공식 쿠폰 페이지로 갑니다</p>',
        END,
    ])


def write_data(items: list[dict], meta: dict) -> None:
    payload = {
        "updated_at": meta["now"].isoformat(timespec="minutes"),
        "count": len(items),
        "queries": meta["queries"],
        "items": [{
            "title": it["title"],
            "url": it["coupon_url"],
            "article_url": it.get("article_url", ""),
            "coupon": it.get("coupon_label", ""),
            "source": it["source"],
            "category": it["cat"],
            "published": it["published"].isoformat(timespec="minutes"),
        } for it in items],
    }
    body = ("/* 자동 생성 — deals-collector/fetch_free_coupons.py "
            f"({meta['now'].strftime('%Y-%m-%d %H:%M')} KST) */\n"
            "window.GGUL_FREE_COUPONS = "
            + json.dumps(payload, ensure_ascii=False, indent=1) + ";\n")
    DATA_JS.parent.mkdir(parents=True, exist_ok=True)
    DATA_JS.write_text(body, encoding="utf-8")


def inject(block: str, dry: bool) -> bool:
    if not PAGE.exists():
        print(f"  ! 페이지 없음: {PAGE}")
        return False
    page = PAGE.read_text(encoding="utf-8")
    i, j = page.find(START), page.find(END)
    if i < 0 or j < i:
        print("  ! FREE-COUPONS 마커를 찾지 못했습니다 (페이지에 마커가 있어야 합니다)")
        return False
    new = page[:i] + block + page[j + len(END):]
    if new == page:
        return False
    if not dry:
        PAGE.write_text(new, encoding="utf-8")
    return True


# ── 본체 ────────────────────────────────────────────────────────────
def collect(days: int = 7, limit: int = 45, decode: bool = True,
            per_cat: int = 8, per_brand: int = 2, per_link: int = 2,
            max_decode: int = 70) -> tuple[list[dict], dict]:
    now = datetime.now(KST)
    raw: list[dict] = []
    ok_queries = 0
    for q, hint in QUERIES:
        try:
            got = rss_items(q, days)
        except Exception as e:  # noqa: BLE001
            print(f"  · '{q}' 실패: {str(e)[:90]}")
            continue
        ok_queries += 1
        for it in got:
            if it["published"] > now + timedelta(hours=6):
                continue
            if now - it["published"] > timedelta(days=days):
                continue
            title = strip_source(it["title"], it["source"])
            if not keep(title, it["source"]):
                continue
            raw.append({
                "title": title,
                "link": it["link"],
                "source": it["source"],
                "published": it["published"],
                "cat": classify(title, hint),
            })
        time.sleep(0.6)

    items = dedupe(raw)
    items.sort(key=lambda x: x["published"], reverse=True)

    def draw(pool: list[dict], cat_cap: int, brand_cap: int, max_n: int,
             link_cap: int = 1) -> list[dict]:
        out: list[dict] = []
        cat_n: dict[str, int] = {}
        brand_n: dict[str, int] = {}
        link_n: dict[str, int] = {}
        link_tk: dict[str, list[set[str]]] = {}
        for it in pool:
            b = brand_of(it["title"])
            if cat_n.get(it["cat"], 0) >= cat_cap:
                continue
            if b and brand_n.get(b, 0) >= brand_cap:
                continue
            # 같은 쿠폰 페이지로 가는 항목이 목록을 다 채우지 않게(예: 배민·무신사 소식 5건)
            cu = it.get("coupon_url") or ""
            if cu and link_n.get(cu, 0) >= link_cap:
                continue
            # 같은 공식 페이지여도 앞 항목과 같은 사건 기사(제목에 뚜렷한 단어 2개 이상 겹침)는 빼고 넣는다
            tk = tokens(it["title"]) if cu else set()
            if cu and any(len((tk & t) - EVENT_GENERIC) >= 2 for t in link_tk.get(cu, [])):
                continue
            out.append(it)
            cat_n[it["cat"]] = cat_n.get(it["cat"], 0) + 1
            if cu:
                link_n[cu] = link_n.get(cu, 0) + 1
                link_tk.setdefault(cu, []).append(tk)
            if b:
                brand_n[b] = brand_n.get(b, 0) + 1
            if len(out) >= max_n:
                break
        return out

    # 1차로 넉넉히 고른 뒤 원문 주소를 풀고, 쓸 수 없는 매체를 걷어내고, 다시 고른다
    cand = draw(items, per_cat + 2, per_brand + 1, max_decode, link_cap=per_link)
    decode_links(cand, enabled=decode)
    cand = [it for it in cand
            if not any(h in (it.get("url") or "").lower() for h in BAD_HOST)]
    # 쿠폰을 실제로 받을 수 있는 공식 링크가 붙는 기사만 남긴다(뉴스 기사만 있는 항목은 뺀다)
    linked = attach_coupon_links(cand)
    picked = draw(linked, per_cat, per_brand, limit, link_cap=per_link)

    meta = {"now": now, "queries": ok_queries, "raw": len(raw), "deduped": len(items),
            "linked": len(linked)}
    return picked, meta


def load_existing_items(max_age_days: int = 10) -> list[dict]:
    """어제 화면(free-coupons-data.js)에 남아 있는 항목 중 너무 오래되지 않은 것.
    오늘 새로 긁은 소식이 적을 때 어제 목록을 통째로 버리지 않고 이어 쓰기 위한 것."""
    if not DATA_JS.exists():
        return []
    try:
        raw = DATA_JS.read_text(encoding="utf-8")
        raw = raw[raw.find("{"): raw.rfind("}") + 1]
        doc = json.loads(raw)
    except Exception:  # noqa: BLE001
        return []
    now = datetime.now(KST)
    out = []
    for it in doc.get("items") or []:
        try:
            pub = datetime.fromisoformat(it["published"]).astimezone(KST)
        except Exception:  # noqa: BLE001
            continue
        if (now.date() - pub.date()).days > max_age_days:
            continue
        if not it.get("url") or not it.get("title"):
            continue
        out.append({"title": it["title"], "url": it.get("article_url") or it["url"],
                    "coupon_url": it["url"], "coupon_label": it.get("coupon", ""),
                    "article_url": it.get("article_url", ""), "source": it.get("source", ""),
                    "published": pub, "cat": it.get("category") or "life"})
    return out


def merge_with_existing(items: list[dict], meta: dict, limit: int = 45) -> tuple[list[dict], dict]:
    """새 소식이 적은 날: 새 항목 뒤에 기존 항목(중복 제외, 오래된 것 제외)을 붙여 화면을 새로 그린다.
    타임스탬프와 'N일 전' 표시도 오늘 기준으로 다시 계산된다."""
    seen = {norm(it["title"])[:70] for it in items}
    seen_url = {it.get("coupon_url") for it in items}
    merged = list(items)
    for old in load_existing_items():
        k = norm(old["title"])[:70]
        if k in seen or (old.get("coupon_url") and old["coupon_url"] in seen_url):
            continue
        merged.append(old)
        seen.add(k)
        if len(merged) >= limit:
            break
    merged.sort(key=lambda x: x["published"], reverse=True)
    meta = dict(meta)
    meta["merged"] = len(merged) - len(items)
    return merged, meta


def refresh(dry: bool = False) -> tuple[bool, list[dict], dict]:
    """수집 → (적으면 기존 항목과 합치기) → 페이지·데이터 파일 갱신. 갱신 여부, 항목, meta 를 돌려준다."""
    items, meta = collect(days=7, limit=45, decode=True)
    if len(items) < 8:
        items, meta = merge_with_existing(items, meta)
    if len(items) < 3:
        return False, items, meta
    if not dry:
        inject(render(items, meta), dry=False)
        write_data(items, meta)
    return True, items, meta


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--days", type=int, default=7)
    ap.add_argument("--limit", type=int, default=45)
    ap.add_argument("--per-cat", type=int, default=8)
    ap.add_argument("--per-brand", type=int, default=2)
    ap.add_argument("--max-decode", type=int, default=70)
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--no-decode", action="store_true")
    ap.add_argument("--show", type=int, default=0, help="수집 결과를 N건까지 출력")
    args = ap.parse_args()

    print(f"무료쿠폰 수집 시작 · {datetime.now(KST):%Y-%m-%d %H:%M} KST · 키워드 {len(QUERIES)}개"
          + (" (미리보기)" if args.dry_run else ""))
    items, meta = collect(days=args.days, limit=args.limit,
                          decode=not args.no_decode,
                          per_cat=args.per_cat, per_brand=args.per_brand,
                          max_decode=args.max_decode)
    print(f"  · 원본 {meta['raw']}건 → 중복 제거 {meta['deduped']}건 → "
          f"공식 쿠폰 링크 {meta['linked']}건 → 담기 {len(items)}건"
          f" (성공 키워드 {meta['queries']}/{len(QUERIES)})")

    if args.show:
        for it in items[: args.show]:
            print(f"   [{it['cat']}] {it['published']:%m/%d %H:%M} {it['title'][:66]}")
            print(f"        쿠폰 {it['coupon_url'][:100]}")
            if it.get("article_url"):
                print(f"        소식 {it['article_url'][:100]}")

    if len(items) < 8:
        items, meta = merge_with_existing(items, meta)
        print(f"  · 새 소식이 8건 미만이라 기존 화면 항목 {meta.get('merged', 0)}건을 이어 붙였습니다")
    if len(items) < 3:
        print("  ! 담을 게 3건 미만입니다. 화면을 그대로 두고 끝냅니다.")
        return 2

    block = render(items, meta)
    changed = inject(block, args.dry_run)
    if not args.dry_run:
        write_data(items, meta)
        print(f"  · {DATA_JS.relative_to(ROOT)} 저장")
        print(f"  · {PAGE.relative_to(ROOT)} {'갱신' if changed else '변경 없음'}")
    else:
        print("  · 미리보기 — 파일은 건드리지 않았습니다")
    return 0


if __name__ == "__main__":
    sys.exit(main())

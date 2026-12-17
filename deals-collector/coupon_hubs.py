#!/usr/bin/env python3
"""브랜드 → 공식 쿠폰·이벤트 페이지 매핑 (2026-12-18)

`fetch_free_coupons.py` 가 뉴스 기사 링크 대신 **실제로 쿠폰을 받을 수 있는
공식 페이지·앱**을 고르는 데 쓴다.

  · HUBS       — 페이지 맨 위 '클릭 한 번에 받는 쿠폰' 블록에 그대로 그리는 큐레이션.
                 주소는 2026-12-18에 하나씩 열어 확인한 공식 도메인만 넣는다.
  · LINK_MAP   — 기사 제목에 브랜드가 나오면 붙일 공식 링크. HUBS 도 여기서 나온다.
  · pick_link  — 제목에서 브랜드를 찾아 공식 링크를 고른다.
  · body_link  — 기사 본문에 걸린 링크 중 공식 도메인(pf.kakao.com·구글폼·브랜드 도메인)을 뽑는다.

링크를 새로 넣을 때는 반드시 브라우저로 열어 (1) 공식 도메인인지 (2) 쿠폰·이벤트를
받을 수 있는 화면인지 확인한다. 확인하지 못한 브랜드는 넣지 않는다 — 틀린 링크는
뉴스 기사보다 나쁘다.
"""

from __future__ import annotations

import re
import urllib.request
from urllib.parse import urlparse

# ── 큐레이션 블록에 보여 줄 그룹 순서 ────────────────────────────────
GROUP_ORDER = [
    "통신사",
    "편의점",
    "배달·외식",
    "카페·영화",
    "쇼핑·페이",
]

PLAY = "https://play.google.com/store/apps/details?id="


def E(name, keys, url, what, group, hub=False, hosts=(), ios="", cat=""):
    """LINK_MAP 한 줄. hosts 를 비우면 url 의 도메인을 쓴다."""
    host = urlparse(url).netloc.lower().removeprefix("www.")
    return {
        "name": name,
        "keys": keys,
        "url": url,
        "what": what,
        "group": group,
        "hub": hub,
        "hosts": tuple(hosts) or (host,),
        "ios": ios,
        "cat": cat,
    }


LINK_MAP = [
    # ── 통신사 멤버십 ────────────────────────────────────────────────
    E("T 멤버십", ["t멤버십", "티멤버십", "skt", "sk텔레콤"], "https://sktmembership.tworld.co.kr/",
      "매달 무료·1+1 쿠폰", "통신사", hub=True, cat="point"),
    E("KT 멤버십", ["kt멤버십", "kt 멤버십", "kt"], "https://membership.kt.com/",
      "달.달.혜택 커피 1+1", "통신사", hub=True, cat="point"),
    E("U+ 혜택", ["유플러스", "lg유플러스", "lgu", "u+", "uplus"], "https://www.lguplus.com/benefit-event/ongoing",
      "PLUS WEEK·제휴 쿠폰", "통신사", hub=True, cat="point"),

    # ── 편의점 앱 쿠폰함 (쿠폰은 앱 안에서만 받을 수 있다) ──────────────
    E("포켓CU", ["포켓cu", "cu "], PLAY + "com.bgfcu.membership",
      "앱 하단 쿠폰", "편의점", hub=True, hosts=("cu.bgfretail.com", "bgfretail.com"),
      ios="https://apps.apple.com/kr/app/id573144133", cat="cvs"),
    E("우리동네GS", ["우리동네gs", "gs25"], PLAY + "com.gsr.gs25",
      "혜택 → 쿠폰함", "편의점", hub=True, hosts=("gs25.com", "gsretail.com"),
      ios="https://apps.apple.com/kr/app/id426644449", cat="cvs"),
    E("세븐일레븐", ["세븐일레븐", "7-eleven", "7eleven"], PLAY + "kr.co.kork7app",
      "앱 쿠폰 메뉴", "편의점", hub=True, hosts=("7-eleven.co.kr",),
      ios="https://apps.apple.com/kr/app/id1253773772", cat="cvs"),
    E("이마트24", ["이마트24"], PLAY + "kr.co.emart24.everse",
      "앱 쿠폰 메뉴", "편의점", hub=True, hosts=("emart24.co.kr",),
      ios="https://apps.apple.com/kr/app/id1636816705", cat="cvs"),

    # ── 마트 ────────────────────────────────────────────────────────
    E("이마트", ["이마트"], "https://www.emart.com/", "앱 전단·스탬프 쿠폰", "편의점", cat="cvs"),
    E("홈플러스", ["홈플러스"], "https://www.homeplus.co.kr/", "전단·멤버십 쿠폰", "편의점", cat="cvs"),
    E("롯데마트", ["롯데마트"], "https://www.lottemart.com/", "전단·제타 쿠폰", "편의점", cat="cvs"),

    # ── 배달·외식 ───────────────────────────────────────────────────
    E("배달의민족", ["배달의민족", "배민"], "https://www.baemin.com/", "쿠폰함·배민클럽", "배달·외식", hub=True, cat="delivery"),
    E("쿠팡이츠", ["쿠팡이츠"], "https://www.coupangeats.com/", "와우 무료배달·할인", "배달·외식", hub=True, cat="delivery"),
    E("요기요", ["요기요"], "https://www.yogiyo.co.kr/", "요기패스·할인쿠폰", "배달·외식", hub=True, cat="delivery"),
    E("bhc", ["bhc"], "https://www.bhc.co.kr/", "앱 쿠폰·출석 이벤트", "배달·외식", hub=True, cat="delivery"),
    E("BBQ", ["bbq"], "https://bbq.co.kr/", "앱 쿠폰·이벤트", "배달·외식", hub=False, cat="delivery"),
    E("교촌치킨", ["교촌"], "https://www.kyochon.com/", "앱 럭키박스 쿠폰", "배달·외식", hub=True, cat="delivery"),
    E("맥도날드", ["맥도날드", "mcdonald"], "https://www.mcdonalds.co.kr/", "앱 쿠폰·이벤트", "배달·외식", hub=False, cat="delivery"),
    E("버거킹", ["버거킹", "burgerking"], "https://www.burgerking.co.kr/", "앱 쿠폰·딜", "배달·외식", hub=False, cat="delivery"),
    E("KFC", ["kfc"], "https://www.kfckorea.com/", "앱 쿠폰·이벤트", "배달·외식", cat="delivery"),
    E("한솥도시락", ["한솥"], "https://www.hsd.co.kr/", "제휴·배달 할인", "배달·외식", cat="delivery"),
    E("도미노피자", ["도미노"], "https://web.dominos.co.kr/", "앱 쿠폰·할인", "배달·외식", cat="delivery"),
    E("피자헛", ["피자헛"], "https://www.pizzahut.co.kr/", "앱 쿠폰·이벤트", "배달·외식", cat="delivery"),

    # ── 카페 ───────────────────────────────────────────────────────
    E("스타벅스", ["스타벅스", "starbucks"], "https://www.starbucks.co.kr/", "이벤트·별 적립", "카페·영화", hub=True, cat="cafe"),
    E("메가MGC커피", ["메가커피", "메가mgc", "메가엠지씨"], "https://www.mega-mgccoffee.com/", "앱 쿠폰·스탬프", "카페·영화", hub=True, cat="cafe"),
    E("컴포즈커피", ["컴포즈"], "https://composecoffee.com/", "앱 쿠폰·이벤트", "카페·영화", hub=False, cat="cafe"),
    E("이디야커피", ["이디야"], "https://members.ediya.com/", "멤버스 쿠폰", "카페·영화", cat="cafe"),
    E("투썸플레이스", ["투썸"], "https://www.twosome.co.kr/", "앱 쿠폰·이벤트", "카페·영화", cat="cafe"),
    E("파리바게뜨", ["파리바게뜨"], "https://www.parisbaguette.com/", "앱 쿠폰·이벤트", "카페·영화", cat="cafe"),
    E("던킨", ["던킨"], "https://www.dunkindonuts.co.kr/", "앱 쿠폰·도넛 데이", "카페·영화", cat="cafe"),
    E("배스킨라빈스", ["배스킨", "베라"], "https://www.baskinrobbins.co.kr/", "앱 쿠폰·31데이", "카페·영화", cat="cafe"),
    E("공차", ["공차"], "https://www.gong-cha.co.kr/", "앱 쿠폰·이벤트", "카페·영화", cat="cafe"),
    E("굽네치킨", ["굽네"], "https://www.goobne.co.kr/", "앱 쿠폰·할인", "배달·외식", cat="delivery"),

    # ── 영화·문화 ───────────────────────────────────────────────────
    E("CGV", ["cgv"], "https://www.cgv.co.kr/", "이벤트·혜택", "카페·영화", hub=True, cat="culture"),
    E("쿠팡플레이", ["쿠팡플레이", "쿠플클럽"], "https://www.coupangplay.com/", "0원 영화·쿠플클럽", "카페·영화", hub=True, cat="culture"),
    E("카카오 이모티콘", ["이모티콘"], "https://e.kakao.com/", "무료 이모티콘 받기", "쇼핑·페이", hub=True, hosts=("e.kakao.com",), cat="point"),

    # ── 쇼핑·뷰티 ───────────────────────────────────────────────────
    E("올리브영", ["올리브영", "올영"], "https://www.oliveyoung.co.kr/", "올영데이·앱 쿠폰", "쇼핑·페이", hub=True, cat="beauty"),
    E("다이소", ["다이소"], "https://www.daisomall.co.kr/", "앱 쿠폰·이벤트", "쇼핑·페이", hub=True, cat="beauty"),
    E("무신사", ["무신사"], "https://www.musinsa.com/", "신규·등급 쿠폰", "쇼핑·페이", hub=True, cat="beauty"),
    E("컬리", ["컬리", "kurly"], "https://www.kurly.com/", "첫 구매 100원 딜", "쇼핑·페이", cat="beauty"),
    E("오늘의집", ["오늘의집"], "https://ohou.se/", "첫 구매 할인", "쇼핑·페이", cat="beauty"),

    # ── 페이·포인트 ─────────────────────────────────────────────────
    E("네이버페이", ["네이버페이"], "https://pay.naver.com/", "포인트·혜택", "쇼핑·페이", hub=False, cat="point"),
    E("토스", ["토스", "toss"], "https://toss.im/", "토스 혜택·포인트", "쇼핑·페이", hub=False, cat="point"),
    E("카카오페이", ["카카오페이"], "https://www.kakaopay.com/", "굿딜 100원 쿠폰", "쇼핑·페이", hub=True, cat="point"),
    E("OK캐쉬백", ["ok캐쉬백", "ok캐시백"], "https://www.okcashbag.com/", "오늘의 퀴즈·쿠폰", "쇼핑·페이", cat="point"),
    E("L.POINT", ["l.point", "lpoint", "엘포인트"], "https://www.lpoint.com/", "포인트·쿠폰", "쇼핑·페이", cat="point"),
]

# 본문 링크로 인정하는 '공식' 도메인 (브랜드 도메인은 LINK_MAP 에서 자동으로 더한다)
EXTRA_HOSTS = {
    "pf.kakao.com": ("카카오톡 채널", 95),
    "forms.gle": ("신청 폼", 92),
    "docs.google.com": ("신청 폼", 92),
    "naver.me": ("네이버 링크", 60),
    "toss.me": ("토스 링크", 60),
}

# 기사 본문에는 절대 공식 링크로 쓰지 않는 곳 (언론사·SNS·광고·CMS)
NEVER_HOSTS = (
    "google.com", "gstatic.com", "youtube.com", "youtu.be", "facebook.com", "instagram.com",
    "twitter.com", "x.com", "tistory.com", "naver.com", "daum.net", "kakao.com",
    "bit.ly", "ndsoft.co.kr", "w3.org", "schema.org", "jsdelivr.net", "cdnjs.com",
    "apps.apple.com", "play.google.com", "papago.naver.net", "error-report.com",
)

NEWS_HOST_HINT = re.compile(
    r"(news|일보|신문|경제|타임즈|타임스|데일리|투데이|저널|미디어|방송|뉴스|press|media|"
    r"journal|ilbo|economy|biz|herald|포스트|닷컴|today|review|시사|매거진|리포트|통신)", re.I)


def find_key(low: str, key: str) -> int:
    """제목에서 key 가 처음 나오는 자리. 짧은 영문 브랜드(cu·kt·cgv)는 단어 경계로만 잡는다."""
    k = key.strip().lower()
    if not k:
        return -1
    if re.fullmatch(r"[a-z0-9.+]{1,5}", k):
        m = re.search(rf"(?<![a-z0-9]){re.escape(k)}(?![a-z0-9])", low)
        return m.start() if m else -1
    return low.find(k)


def pick_link(title: str) -> dict | None:
    """제목에서 가장 먼저 나오는 브랜드를 골라 그 브랜드의 공식 링크를 돌려준다.

    같은 자리에서 걸리면 긴 이름('이마트24' > '이마트')을 고른다.
    """
    low = (title or "").lower()
    best_pos, best_len, best = -1, 0, None
    for ent in LINK_MAP:
        for k in ent["keys"]:
            p = find_key(low, k)
            if p < 0:
                continue
            if best is None or p < best_pos or (p == best_pos and len(k) > best_len):
                best_pos, best_len, best = p, len(k), ent
            break
    return best


def is_press_host(host: str) -> bool:
    h = host.lower()
    return any(h == n or h.endswith("." + n) for n in NEVER_HOSTS) or bool(NEWS_HOST_HINT.search(h))


# 파일·스크립트 주소는 링크로 쓰지 않는다
ASSET = re.compile(r"\.(?:js|css|png|jpe?g|gif|svg|ico|webp|json|xml|woff2?|map)(?:[?#]|$)", re.I)


def _host_of(url: str) -> str:
    try:
        return urlparse(url).netloc.lower().removeprefix("www.")
    except Exception:  # noqa: BLE001
        return ""


def _official_hosts() -> dict[str, dict]:
    """도메인 → LINK_MAP 항목 (본문 링크가 공식 도메인인지 볼 때 쓴다)."""
    out: dict[str, dict] = {}
    for ent in LINK_MAP:
        for h in ent["hosts"]:
            out[h] = ent
    return out


OFFICIAL = _official_hosts()


def body_link(html: str, base_url: str, title_hint: str = "") -> tuple[str, str] | None:
    """기사 본문 HTML 에서 공식 쿠폰·이벤트 링크를 하나 뽑는다.

    돌려주는 값: (url, '카카오톡 채널' 같은 짧은 설명)
    """
    if not html:
        return None
    base_host = _host_of(base_url)
    cands: list[tuple[int, str, str]] = []

    for m in re.finditer(r"""(?:href|src)\s*=\s*["']([^"'\s]+)["']""", html, re.I):
        raw = m.group(1).strip()
        if not raw.lower().startswith(("http://", "https://")):
            continue
        if ASSET.search(raw):
            continue
        host = _host_of(raw)
        if not host or host == base_host:
            continue

        # 1) 카카오톡 채널·구글폼 — 이벤트 참여로 바로 이어진다
        for ex, (label, score) in EXTRA_HOSTS.items():
            if host == ex or host.endswith("." + ex):
                if host == "kakao.com":
                    continue
                cands.append((score, raw, label))
                break
        # 2) 브랜드 공식 도메인
        ent = OFFICIAL.get(host)
        if ent:
            deep = 1 if urlparse(raw).path.strip("/") else 0
            cands.append((80 + deep * 5, raw, ent["name"]))
            continue
        for h, e2 in OFFICIAL.items():
            if host.endswith("." + h):
                cands.append((78, raw, e2["name"]))
                break

    if not cands:
        return None
    cands.sort(key=lambda c: (-c[0], len(c[1])))
    # 톡채널은 이름이 맞는지 확인하고 쓴다(포럼·광고 글에 붙은 다른 채널을 피한다)
    for score, url, label in cands:
        if _host_of(url) == "pf.kakao.com" and not channel_matches(url, title_hint):
            continue
        if score < 60:
            return None
        return url, label
    return None


KAKAO_CACHE: dict[str, str] = {}


def channel_matches(url: str, title: str) -> bool:
    """톡채널 페이지의 이름과 기사 제목이 같은 낱말을 쓰는지 본다."""
    if url in KAKAO_CACHE:
        name = KAKAO_CACHE[url]
    else:
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (Linux; Android 13)"})
            with urllib.request.urlopen(req, timeout=10) as r:
                page = r.read().decode("utf-8", "replace")
            m = re.search(r'property=["\']og:title["\']\s+content=["\']([^"\']+)', page) or re.search(
                r'<title>([^<]+)</title>', page)
            name = (m.group(1) if m else "").strip()
        except Exception:  # noqa: BLE001
            name = ""
        KAKAO_CACHE[url] = name
    if not name:
        return False
    stop = {"카카오톡", "채널", "카카오", "이벤트", "쿠폰", "공식", "증정", "무료", "선착순"}
    tn = {w for w in re.split(r"[^0-9a-z가-힣]+", (title or "").lower()) if len(w) >= 2} - stop
    cn = {w for w in re.split(r"[^0-9a-z가-힣]+", name.lower()) if len(w) >= 2} - stop
    return bool(tn & cn)

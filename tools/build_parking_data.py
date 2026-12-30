#!/usr/bin/env python3
"""꿀딜 무료주차 찾기 — 정적 데이터 만들기.

공식 공개 데이터 두 곳에서 받아 plus/parking-gas/data/*.json 으로 굽는다.

 1) 서울특별시 공영주차장 안내 정보 (data.seoul.go.kr OA-13122, CSV)
    유무료·토요일 무료·공휴일 무료·운영시간·좌표가 모두 있어 서울은 이쪽을 쓴다.
 2) 행정안전부 전국주차장정보표준데이터 (data.go.kr 15012896)
    7개 광역시·도(서울·경기·인천·부산·대구·대전·광주)를 이쪽에서 채운다.

  python3 tools/build_parking_data.py           # 내려받아 굽기
  python3 tools/build_parking_data.py --cached  # 이미 받아 둔 원본으로 다시 굽기

레코드는 배열이다(키 이름이 파일 크기를 두 배로 만든다):
  [0] 이름, [1] 주소, [2] 위도, [3] 경도, [4] 주차구획수,
  [5] 요금구분(0 무료·1 유료·2 혼합), [6..11] 평일/토/공휴일 여는시각·닫는시각(분, 없으면 -1),
  [12] 토요일 무료(1/0/-1 모름), [13] 공휴일 무료, [14] 야간(22시 이후)에도 무료,
  [15] 기본요금, [16] 기본시간(분), [17] 추가단위요금, [18] 추가단위시간(분), [19] 유형, [20] 출처(0 서울시·1 표준)
"""
import csv
import io
import json
import os
import re
import sys
import urllib.parse
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT_DIR = os.path.join(ROOT, "plus", "parking-gas", "data")
CACHE = os.path.join(ROOT, "_scratch", "parking-raw")

SEOUL_CSV = ("https://datafile.seoul.go.kr/bigfile/iot/sheet/csv/download.do"
             "?&srvType=S&infId=OA-13122&serviceKind=1")
STD_PK = "15012896"
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/126",
      "Referer": "https://www.data.go.kr/data/15012896/standard.do"}

REGIONS = {
    "seoul": "서울특별시",
    "gyeonggi": "경기도",
    "incheon": "인천광역시",
    "busan": "부산광역시",
    "daegu": "대구광역시",
    "daejeon": "대전광역시",
    "gwangju": "광주광역시",
}


def get(url, headers=None):
    req = urllib.request.Request(url, headers=headers or UA)
    with urllib.request.urlopen(req, timeout=180) as r:
        return r.read()


def fetch_seoul():
    path = os.path.join(CACHE, "seoul.csv")
    if not os.path.exists(path):
        os.makedirs(CACHE, exist_ok=True)
        open(path, "wb").write(get(SEOUL_CSV))
    return list(csv.DictReader(io.StringIO(open(path, "rb").read().decode("cp949"))))


def fetch_standard():
    os.makedirs(CACHE, exist_ok=True)
    col_path = os.path.join(CACHE, "cols.json")
    if not os.path.exists(col_path):
        open(col_path, "wb").write(get(
            "https://www.data.go.kr/download/columList.json?pk=%s&ext=CSV" % STD_PK))
    col = json.load(open(col_path))
    tv = col["tableVO"]
    rows = []
    for page in (1, 2, 3):
        path = os.path.join(CACHE, "std-%d.json" % page)
        if not os.path.exists(path):
            q = [("colNmList", c) for c in tv["colNmList"]]
            q += [("totalCount", str(col["totalCount"])), ("svcTableNm", tv["svcTableNm"]),
                  ("perPage", "10000"), ("page", str(page))]
            url = "https://www.data.go.kr/download/standard.json?" + urllib.parse.urlencode(q)
            open(path, "wb").write(get(url))
        part = json.load(open(path))
        if not part:
            break
        rows += part
    return rows


def hhmm(v):
    """'0900' / '09:00' / '2400' → 분 단위 정수. 없거나 0이면 -1."""
    v = (v or "").strip()
    if not v:
        return -1
    if ":" in v:
        h, _, m = v.partition(":")
        if not (h.strip().isdigit() and m.strip().isdigit()):
            return -1
        return min(1440, int(h) * 60 + int(m))
    if not v.isdigit():
        return -1
    n = int(v)
    return min(1440, (n // 100) * 60 + n % 100)


DAY_BITS = {"평일": 1, "토요일": 2, "공휴일": 4}


def oper_mask(oper_day, default=7):
    """'평일+토요일+공휴일' → 7, '평일+토요일' → 3"""
    if not oper_day:
        return default
    m = 0
    for k, bit in DAY_BITS.items():
        if k in oper_day:
            m |= bit
    return m or default


def span(o, c):
    """여는·닫는 시각을 (start, end) 분으로. 닫는 시각이 0이면 모름, 열기 시작과 같으면 하루 종일로 본다."""
    if o < 0 or c < 0:
        return -1, -1
    if c == 0:
        return -1, -1
    if c <= o:
        c = 1440
    return o, c


def num(v):
    v = (v or "").strip().replace(",", "")
    try:
        return int(float(v))
    except ValueError:
        return 0


def yn(v, free_true="무료", free_false="유료"):
    if v == free_true:
        return 1
    if v == free_false:
        return 0
    return -1


def fee_kind(label):
    label = (label or "").strip()
    if label == "무료":
        return 0
    if label == "혼합" or label == "유료+무료":
        return 2
    return 1


def night_free(kind, close_wd, close_sat, close_hol):
    """무료 주차장이 22시 이후까지 문을 여는가."""
    if kind != 0:
        return 0
    closes = [c for c in (close_wd, close_sat, close_hol) if c > 0]
    return 1 if closes and max(closes) >= 22 * 60 else 0


TOPS = ("서울특별시", "부산광역시", "대구광역시", "인천광역시", "광주광역시", "대전광역시",
        "울산광역시", "세종특별자치시", "경기도", "강원특별자치도", "충청북도", "충청남도",
        "전북특별자치도", "전라남도", "경상북도", "경상남도", "제주특별자치도",
        "전남광주통합특별시")
_GLUED_TOP = re.compile(
    r"^(" + "|".join(re.escape(t) for t in TOPS) + r")(.+)$")
# 시·도 다음 칸에서 '강남구영동대로106길' / '동두천시평화로'처럼 구·군·시와 도로명이
# 띄어쓰기 없이 붙어 있는 경우만 나눈다. 도로명 자체가 '동구릉로'처럼 구로 시작해도
# 구·시·군 앞 글자가 2글자 이상이어야 하므로(예: '강남'+'구') 잘못 나뉘지 않는다.
_GLUED_GU = re.compile(r"^([가-힣]{2,4}?(?:구|군|시))((?:[가-힣]+(?:로|길))[0-9가-힣]*)$")


def normalize_addr(addr):
    """주소 띄어쓰기가 빠진 곳을 살린다.
    '경기도동두천시평화로 2687' → '경기도 동두천시 평화로 2687'
    '서울특별시 강남구영동대로106길 33 주변' → '서울특별시 강남구 영동대로106길 33 주변'
    """
    a = re.sub(r"\s+", " ", (addr or "").strip())
    if not a:
        return a
    toks = a.split()
    if toks[0] not in TOPS:
        m = _GLUED_TOP.match(toks[0])
        if m:
            toks = [m.group(1), m.group(2)] + toks[1:]
    if len(toks) > 1 and not toks[1].endswith(("구", "군", "시")):
        m = _GLUED_GU.match(toks[1])
        if m:
            toks = [toks[0], m.group(1), m.group(2)] + toks[2:]
    return " ".join(toks)


def sigungu(addr):
    """'경기도 성남시 분당구 …' → '성남시 분당구', '부산광역시 해운대구 …' → '해운대구'."""
    toks = normalize_addr(addr).split()
    out = []
    for t in toks[1:4]:
        if not t.endswith(("구", "군", "시")) or len(t) < 2:
            break
        if t.endswith(("광역시", "특별시")):
            continue
        out.append(t)
        if t.endswith(("구", "군")):
            break
    return " ".join(out) if out else (toks[1] if len(toks) > 1 else "")


def rec_seoul(r):
    addr = normalize_addr("서울특별시 " + (r["주소"] or "").strip())
    kind = fee_kind(r["유무료구분명"])
    wd_o, wd_c = span(hhmm(r["평일 운영 시작시각(HHMM)"]), hhmm(r["평일 운영 종료시각(HHMM)"]))
    sa_o, sa_c = span(hhmm(r["주말 운영 시작시각(HHMM)"]), hhmm(r["주말 운영 종료시각(HHMM)"]))
    hl_o, hl_c = span(hhmm(r["공휴일 운영 시작시각(HHMM)"]), hhmm(r["공휴일 운영 종료시각(HHMM)"]))
    free_sat = yn(r.get("토요일 유,무료 구분명"))
    free_hol = yn(r.get("공휴일 유,무료 구분명"))
    if kind == 0:                      # 요금 자체가 무료면 토·공휴일도 무료
        free_sat = free_hol = 1
    mask = 1
    if sa_o >= 0:
        mask |= 2
    if hl_o >= 0:
        mask |= 4
    return [
        (r["주차장명"] or "").strip(),
        addr,
        round(float(r["위도"]), 5) if r["위도"].strip() else None,
        round(float(r["경도"]), 5) if r["경도"].strip() else None,
        num(r["총 주차면"]),
        kind, wd_o, wd_c, sa_o, sa_c, hl_o, hl_c,
        free_sat, free_hol,
        night_free(kind, wd_c, sa_c, hl_c),
        num(r["기본 주차 요금"]), num(r["기본 주차 시간(분 단위)"]),
        num(r["추가 단위 요금"]), num(r["추가 단위 시간(분 단위)"]),
        (r["주차장 종류명"] or "").replace(" 주차장", ""), 0, mask,
    ]


def rec_std(r):
    road = (r.get("RDNMADR") or "").strip()
    jibun = (r.get("LNMADR") or "").strip()
    addr = normalize_addr(road or jibun)
    kind = fee_kind(r.get("PARKINGCHRGE_INFO"))
    wd_o, wd_c = span(hhmm(r.get("WEEKDAY_OPER_OPEN_HHMM")), hhmm(r.get("WEEKDAY_OPER_COLSE_HHMM")))
    sa_o, sa_c = span(hhmm(r.get("SAT_OPER_OPER_OPEN_HHMM")), hhmm(r.get("SAT_OPER_CLOSE_HHMM")))
    hl_o, hl_c = span(hhmm(r.get("HOLIDAY_OPER_OPEN_HHMM")), hhmm(r.get("HOLIDAY_CLOSE_OPEN_HHMM")))
    mask = oper_mask(r.get("OPER_DAY"))
    if sa_o < 0:
        mask &= ~2
    if hl_o < 0:
        mask &= ~4
    try:
        lat = round(float(r.get("LATITUDE")), 5)
        lng = round(float(r.get("LONGITUDE")), 5)
    except (TypeError, ValueError):
        lat = lng = None
    return [
        (r.get("PRKPLCE_NM") or "").strip(),
        addr, lat, lng,
        num(r.get("PRKCMPRT")),
        kind, wd_o, wd_c, sa_o, sa_c, hl_o, hl_c,
        1 if kind == 0 else -1, 1 if kind == 0 else -1,
        night_free(kind, wd_c, sa_c, hl_c),
        num(r.get("BASIC_CHARGE")), num(r.get("BASIC_TIME")),
        num(r.get("ADD_UNIT_CHARGE")), num(r.get("ADD_UNIT_TIME")),
        (r.get("PRKPLCE_TYPE") or "").strip(), 1, mask,
    ]


GWANGJU_GU = {"동구", "서구", "북구", "남구", "광산구"}


def region_of(addr):
    if not addr:
        return None
    toks = addr.split()
    head = toks[0]
    if head.startswith("서울"):
        return "seoul"
    if head.startswith("경기"):
        return "gyeonggi"
    if head.startswith("인천"):
        return "incheon"
    if head.startswith("부산"):
        return "busan"
    if head.startswith("대구"):
        return "daegu"
    if head.startswith("대전"):
        return "daejeon"
    if head == "전남광주통합특별시":       # 광주 5개 자치구만 광주로, 나머지는 전남
        return "gwangju" if len(toks) > 1 and toks[1] in GWANGJU_GU else None
    if "광주광역시" in addr:
        return "gwangju"
    return None


def dedupe(records):
    """같은 주차장이 여러 번 들어오는 것을 막는다.
    (이름+주소), (이름+좌표)가 같으면 같은 곳으로 본다."""
    seen = set()
    out = []
    for r in records:
        k1 = (r[0], r[1])
        k2 = (r[0], r[2], r[3]) if r[2] is not None else None
        if k1 in seen or (k2 is not None and k2 in seen):
            continue
        seen.add(k1)
        if k2 is not None:
            seen.add(k2)
        out.append(r)
    return out


def unique_by(rows, key):
    """원본 자료가 같은 주차장을 여러 줄로 반복해 놓는 경우가 있어(서울: 주차장코드당 최대 37줄)
    주차장코드 기준으로 한 줄만 남긴다."""
    seen = set()
    out = []
    for r in rows:
        k = (r.get(key) or "").strip()
        if not k:
            out.append(r)
            continue
        if k in seen:
            continue
        seen.add(k)
        out.append(r)
    return out


def main():
    cached = "--cached" in sys.argv
    seoul_rows = fetch_seoul() if not cached or os.path.exists(os.path.join(CACHE, "seoul.csv")) else []
    std_rows = fetch_standard()
    print("원본: 서울 %d줄 · 표준 %d줄" % (len(seoul_rows), len(std_rows)))
    seoul_rows = unique_by(seoul_rows, "주차장코드")
    std_rows = unique_by(std_rows, "PRKPLCE_NO")
    print("코드 기준: 서울 %d곳 · 표준 %d곳" % (len(seoul_rows), len(std_rows)))

    buckets = {k: [] for k in REGIONS}
    for r in seoul_rows:
        rec = rec_seoul(r)
        buckets["seoul"].append(rec)
    for r in std_rows:
        rec = rec_std(r)
        reg = region_of(rec[1])
        if not reg:
            continue
        if rec[1].startswith("전남광주통합특별시"):
            rec[1] = "광주광역시" + rec[1][len("전남광주통합특별시"):]
        # 이미 서울시 CSV 에 있는 곳이면 표준데이터 쪽은 건너뛴다(좌표 25m 이내)
        if reg == "seoul" and rec[2] is not None:
            dup = False
            for o in buckets["seoul"]:
                if o[2] is None:
                    continue
                if abs(o[2] - rec[2]) < 0.00025 and abs(o[3] - rec[3]) < 0.0003:
                    dup = True
                    break
            if dup:
                continue
        buckets[reg].append(rec)

    os.makedirs(OUT_DIR, exist_ok=True)
    max_sync = ""
    for r in seoul_rows:
        t = (r.get("최종데이터 동기화 시간") or "").strip()
        if t > max_sync:
            max_sync = t
    index = {"basis": "2026-12-30", "regions": {}, "sources": [
        {"name": "서울특별시 공영주차장 안내 정보", "publisher": "서울특별시",
         "url": "https://data.seoul.go.kr/dataList/OA-13122/S/1/datasetView.do",
         "sync": "2026-12-30 수집" + (f" · 레코드 동기화 최대 {max_sync[:10]}" if max_sync else "")},
        {"name": "전국주차장정보표준데이터", "publisher": "행정안전부",
         "url": "https://www.data.go.kr/data/15012896/standard.do",
         "note": "지자체가 신고한 자료를 매월 취합 · 레코드별 기준일자 2026-10~11 (2026-12-30 재확인 · 원본 변동 없음)"},
    ]}
    for key, name in REGIONS.items():
        recs = dedupe(buckets[key])
        recs.sort(key=lambda r: (-r[4], r[0]))
        gu = {}
        for r in recs:
            g = sigungu(r[1])
            if not g:
                continue
            cell = gu.setdefault(g, {"n": g, "c": 0, "la": 0.0, "ln": 0.0, "k": 0})
            cell["c"] += 1
            if r[2] is not None:
                cell["la"] += r[2]
                cell["ln"] += r[3]
                cell["k"] += 1
        ga = []
        for cell in gu.values():
            if cell["k"]:
                cell["la"] = round(cell["la"] / cell["k"], 4)
                cell["ln"] = round(cell["ln"] / cell["k"], 4)
            else:
                cell["la"] = cell["ln"] = None
            del cell["k"]
            ga.append(cell)
        ga.sort(key=lambda x: -x["c"])
        with_c = [r for r in recs if r[2] is not None]
        center = ([round(sum(r[2] for r in with_c) / len(with_c), 4),
                   round(sum(r[3] for r in with_c) / len(with_c), 4)] if with_c else None)
        payload = {
            "region": key,
            "name": name,
            "count": len(recs),
            "center": center,
            "gu": ga,
            "rows": recs,
        }
        path = os.path.join(OUT_DIR, key + ".json")
        with open(path, "w", encoding="utf-8") as f:
            json.dump(payload, f, ensure_ascii=False, separators=(",", ":"))
        free = sum(1 for r in recs if r[5] == 0)
        index["regions"][key] = {"name": name, "count": len(recs), "free": free,
                                 "gu": len(ga), "center": center,
                                 "bytes": os.path.getsize(path)}
        print("%-9s %5d곳 (무료 %5d) · %s · %d개 구 · %.0fKB"
              % (key, len(recs), free, name, len(ga), os.path.getsize(path) / 1024))

    with open(os.path.join(OUT_DIR, "index.json"), "w", encoding="utf-8") as f:
        json.dump(index, f, ensure_ascii=False, separators=(",", ":"))
    print("합계", sum(v["count"] for v in index["regions"].values()), "곳")
    print("index.json", os.path.getsize(os.path.join(OUT_DIR, "index.json")), "bytes")


if __name__ == "__main__":
    main()

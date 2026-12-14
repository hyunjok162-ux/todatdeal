#!/usr/bin/env python3
"""꿀딜 PWA 아이콘 만들기 — icons/ 안의 PNG 4종을 다시 뽑는다.

노란 브랜드 배경(#FEE500)에 '꿀딜'을 검정(#191919)으로 크게 앉히고,
아래에 코랄(#FF5E3A) 밑줄 한 줄. 작은 크기에서도 글자가 살아 있게
텍스트는 가로 폭의 2/3를 차지하게 잡는다. 4배로 그린 뒤 줄여서(슈퍼샘플링)
가장자리가 계단처럼 보이지 않게 한다.

  python3 tools/make_pwa_icons.py
"""
import os
from PIL import Image, ImageDraw, ImageFont

YELLOW = "#FEE500"
DARK = "#191919"
CORAL = "#FF5E3A"

FONT_CANDIDATES = [
    "/workspace/tmp/chowon/NotoSansKR-Black.ttf",
    "/usr/share/fonts/pickle-hwp/NotoSansCJKkr-Regular.otf",
]
SUPER = 4  # 512 → 2048 로 그린 뒤 줄인다

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(HERE, "icons")


def pick_font():
    for p in FONT_CANDIDATES:
        if os.path.exists(p):
            return p
    raise SystemExit("한글 굵은 글꼴을 찾지 못했습니다: " + ", ".join(FONT_CANDIDATES))


def draw_icon(size, text_ratio=0.66, pad_ratio=0.0, bg=YELLOW):
    """size×size 아이콘 한 장. pad_ratio 는 안전영역(마스커블)용 여백 비율."""
    S = size * SUPER
    im = Image.new("RGB", (S, S), bg)
    d = ImageDraw.Draw(im)
    font_path = pick_font()

    # 글자 폭이 (1 - 2*pad) 만큼 차지하도록 글꼴 크기를 맞춘다.
    target_w = S * text_ratio * (1 - 2 * pad_ratio)
    probe = ImageFont.truetype(font_path, 100)
    bb = d.textbbox((0, 0), "꿀딜", font=probe)
    scale = target_w / (bb[2] - bb[0])
    f = ImageFont.truetype(font_path, max(1, int(100 * scale)))

    bb = d.textbbox((0, 0), "꿀딜", font=f)
    tw, th = bb[2] - bb[0], bb[3] - bb[1]

    # 글자와 밑줄을 한 덩어리로 보고 세로 가운데 정렬
    bar_h = th * 0.115
    gap = th * 0.085
    block = th + gap + bar_h
    top = (S - block) / 2
    cx = S / 2

    d.text((cx - tw / 2 - bb[0], top - bb[1]), "꿀딜", font=f, fill=DARK)

    bar_w = tw * 0.70
    y0 = top + th + gap
    d.rounded_rectangle([cx - bar_w / 2, y0, cx + bar_w / 2, y0 + bar_h],
                        radius=bar_h / 2, fill=CORAL)

    return im.resize((size, size), Image.LANCZOS)


def main():
    os.makedirs(OUT, exist_ok=True)
    jobs = [
        ("icon-192.png", 192, dict(text_ratio=0.66)),
        ("icon-512.png", 512, dict(text_ratio=0.66)),
        # 마스커블: 안드로이드가 원/물방울로 잘라도 글자가 살아남게 여백을 더 준다.
        ("icon-maskable-512.png", 512, dict(text_ratio=0.58)),
        # 아이폰 홈 화면: 투명 없이 노란 배경 그대로, 모서리는 iOS 가 깎는다.
        ("apple-touch-icon.png", 180, dict(text_ratio=0.63)),
    ]
    for name, size, kw in jobs:
        im = draw_icon(size, **kw)
        path = os.path.join(OUT, name)
        im.save(path, optimize=True)
        print(f"{path}  {im.size[0]}x{im.size[1]}  {os.path.getsize(path)} bytes")


if __name__ == "__main__":
    main()

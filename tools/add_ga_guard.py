#!/usr/bin/env python3
"""GA4(g tag) 자동 검수 제외 가드 일괄 적용.

- Playwright 같은 자동 브라우저(navigator.webdriver=true), URL 에 no_ga=1,
  또는 localStorage ga_ignore=1 이면 GA4 로더 스크립트를 아예 불러오지 않고
  window['ga-disable-G-KQHZQHY57F'] = true 로 표시한다.
- 이미 적용된 파일은 건드리지 않는다(멱등).
- 제외 폴더: _scratch, scratch (외부 사이트 스크랩·임시 파일)
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
GA_ID = "G-KQHZQHY57F"
SKIP_DIRS = {"_scratch", "scratch", ".git", "node_modules"}

SNIPPET_RE = re.compile(
    r'<script async src="https://www\.googletagmanager\.com/gtag/js\?id='
    + re.escape(GA_ID)
    + r'"></script>\s*<script>\s*window\.dataLayer\s*=\s*window\.dataLayer \|\| \[\];\s*'
    r'function gtag\(\)\{dataLayer\.push\(arguments\);\}\s*'
    r"gtag\('js', new Date\(\)\);\s*" r"gtag\('config', '" + re.escape(GA_ID) + r"'\);\s*</script>"
)

NEW_SNIPPET = """<!-- Google tag (gtag.js) · gguldeal.kr — 자동 검수(webdriver)·no_ga=1·ga_ignore=1 이면 집계 제외 -->
<script>
  window.dataLayer = window.dataLayer || [];
  function gtag(){dataLayer.push(arguments);}
  try {
    if (navigator.webdriver || location.search.indexOf('no_ga=1') >= 0 || localStorage.getItem('ga_ignore') === '1') {
      window['ga-disable-GA_ID'] = true;
      window.__gaOff = true;
    }
  } catch (e) {}
  if (!window.__gaOff) {
    var gaS = document.createElement('script');
    gaS.async = true;
    gaS.src = 'https://www.googletagmanager.com/gtag/js?id=GA_ID';
    document.head.appendChild(gaS);
    gtag('js', new Date());
    gtag('config', 'GA_ID');
  }
</script>""".replace("GA_ID", GA_ID)

MARKER = "ga-disable-"


def iter_html() -> list[Path]:
    out = []
    for p in ROOT.rglob("*.html"):
        rel = p.relative_to(ROOT)
        if rel.parts and rel.parts[0] in SKIP_DIRS:
            continue
        out.append(p)
    return sorted(out)


def main() -> int:
    files = iter_html()
    changed, already, skipped, failed = 0, 0, 0, []
    for p in files:
        s = p.read_text(encoding="utf-8")
        if GA_ID not in s:
            continue
        if MARKER + GA_ID in s:
            already += 1
            continue
        m = SNIPPET_RE.search(s)
        if not m:
            skipped += 1
            failed.append(str(p.relative_to(ROOT)))
            continue
        start = m.start()
        old_c = "<!-- Google tag (gtag.js) · gguldeal.kr -->\n"
        if s[start - len(old_c): start] == old_c:
            start -= len(old_c)
        s2 = s[:start] + NEW_SNIPPET + s[m.end():]
        p.write_text(s2, encoding="utf-8")
        changed += 1
    print(f"ga html files: {sum(1 for p in files if GA_ID in p.read_text(encoding='utf-8'))}")
    print(f"changed: {changed} · already: {already} · no-snippet: {skipped}")
    for f in failed[:20]:
        print("  no-snippet:", f)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())

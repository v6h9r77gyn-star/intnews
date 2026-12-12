#!/usr/bin/env python3
"""운영자 칼럼(#/columns) 화면 점검 — 로컬/GitHub Pages 공통.

사용: python3 qa/columns_check.py [URL]
      (기본 http://127.0.0.1:8099/intnews/)
"""
import json
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "qa" / "shots"
OUT.mkdir(parents=True, exist_ok=True)
URL = (sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8099/intnews/").rstrip("/") + "/"


def overflow(page):
    return page.evaluate("""() => {
      const de = document.documentElement;
      const out = { doc: de.scrollWidth - window.innerWidth };
      document.querySelectorAll('.page, .col-art, .col-list, .op-card').forEach(el => {
        const k = el.id || el.className.split(' ')[0];
        const v = el.scrollWidth - el.clientWidth;
        if (v > out[k] || out[k] === undefined) out[k] = v;
      });
      return out;
    }""")


def run(page, label, errors):
    data = {}
    page.on("console", lambda m: errors.append(f"console.{m.type}: {m.text}") if m.type == "error" else None)
    page.on("pageerror", lambda e: errors.append(f"pageerror: {e}"))

    # 1) 목록
    page.goto(URL + "#/columns", wait_until="networkidle")
    page.wait_for_timeout(900)
    data["heading"] = page.locator(".cols-hd h1").inner_text()
    data["operator"] = page.locator(".op-card .nm").inner_text()
    data["featured"] = page.locator(".col-feat").count()
    data["featuredTitle"] = page.locator(".col-feat h3").inner_text()
    data["listCards"] = page.locator(".col-list .col-item").count()
    data["navHasColumns"] = page.evaluate(
        """() => { document.getElementById('menuBtn').click();
                   const t = document.getElementById('drawerNav').innerText;
                   document.getElementById('scrim').click();
                   return t.includes('운영자 칼럼'); }""")
    data["headerPill"] = page.locator("#colBtn").is_visible()
    data["headerOverlap"] = page.evaluate("""() => {
      const a = document.getElementById('logo').getBoundingClientRect();
      const b = document.getElementById('colBtn').getBoundingClientRect();
      return Math.round(Math.min(a.right, b.right) - Math.max(a.left, b.left));
    }""")
    page.screenshot(path=str(OUT / f"{label}-columns-list.png"))
    data["overflowList"] = overflow(page)

    # 2) 대표 칼럼 상세 진입
    page.locator(".col-feat").click()
    page.wait_for_timeout(700)
    data["detailURL"] = page.url.split("#")[-1]
    data["detailTitle"] = page.locator(".col-art h1").inner_text()
    data["detailParagraphs"] = page.locator(".col-body p").count()
    data["detailQuote"] = page.locator(".col-quote").count()
    data["detailMeta"] = page.locator(".col-art .meta").inner_text().replace("\n", " | ")
    data["nextCard"] = page.locator(".col-next").count()
    page.screenshot(path=str(OUT / f"{label}-columns-detail.png"))
    data["overflowDetail"] = overflow(page)

    # 3) 저장 토글
    before = page.locator("#colSave").inner_text()
    page.locator("#colSave").click()
    page.wait_for_timeout(300)
    after = page.locator("#colSave").inner_text()
    page.reload(wait_until="networkidle")
    page.wait_for_timeout(700)
    persisted = page.locator("#colSave").inner_text()
    data["saveToggle"] = [before, after, persisted]

    # 4) 목록으로 돌아가기
    page.locator(".col-art .back").click()
    page.wait_for_timeout(600)
    data["backToList"] = page.locator(".cols-hd h1").count() == 1

    # 5) 두 번째 칼럼 직접 URL
    page.goto(URL + "#/columns/reading-macro-numbers", wait_until="networkidle")
    page.wait_for_timeout(700)
    data["secondTitle"] = page.locator(".col-art h1").inner_text()

    # 6) 라이트 테마
    page.locator("#menuBtn").click()
    page.wait_for_timeout(200)
    page.locator("#themeSeg button[data-t='light']").click()
    page.wait_for_timeout(300)
    page.locator("#scrim").click(position={"x": 360, "y": 120})
    page.wait_for_timeout(400)
    data["theme"] = page.evaluate("() => document.documentElement.dataset.theme")
    page.screenshot(path=str(OUT / f"{label}-columns-detail-light.png"))
    data["overflowDetailLight"] = overflow(page)
    page.goto(URL + "#/columns", wait_until="networkidle")
    page.wait_for_timeout(600)
    page.screenshot(path=str(OUT / f"{label}-columns-list-light.png"))
    data["overflowListLight"] = overflow(page)

    # 7) 다른 탭 영향 확인
    for tab, sel in [("", "#featStrip .feat-card"), ("#/markets", "#marketsPage .idx-c"),
                     ("#/insight", "#insightPage .city"), ("#/about", "#aboutPage .list .row"),
                     ("#/saved", "#savedPage")]:
        page.goto(URL + tab, wait_until="networkidle")
        page.wait_for_timeout(800)
        data["tab" + (tab or "#/")] = page.locator(sel).count()

    # 다크로 되돌리기
    page.evaluate("() => { localStorage.setItem('int.theme', '\"dark\"'); document.documentElement.dataset.theme = 'dark'; }")
    return data


def main():
    result = {}
    with sync_playwright() as p:
        browser = p.chromium.launch()
        for label, vp, ua in [
            ("mobile", {"width": 390, "height": 844},
             "Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 Mobile/15E148 Safari/604.1"),
            ("desktop", {"width": 1280, "height": 800}, None),
        ]:
            ctx = browser.new_context(viewport=vp, user_agent=ua, device_scale_factor=2)
            page = ctx.new_page()
            errors = []
            try:
                result[label] = run(page, label, errors)
            except Exception as exc:  # noqa: BLE001
                result[label] = {"error": str(exc)}
            result[label]["errors"] = errors
            ctx.close()
        browser.close()
    print(json.dumps(result, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()

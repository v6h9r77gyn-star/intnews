#!/usr/bin/env python3
"""INTnews 화면 점검 (로컬/GitHub Pages 공통)."""
import json
import subprocess
import sys
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "qa" / "shots"
OUT.mkdir(parents=True, exist_ok=True)

URL = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8099/"


def run(page, label, errors):
    page.on("console", lambda m: errors.append(f"console.{m.type}: {m.text}") if m.type == "error" else None)
    page.on("pageerror", lambda e: errors.append(f"pageerror: {e}"))
    page.goto(URL, wait_until="networkidle")
    page.wait_for_timeout(1500)

    data = {}
    data["title"] = page.title()
    data["featured"] = page.locator("#featStrip .feat-card").count()
    data["feedRows"] = page.locator("#feedList .row").count()
    data["ticker"] = page.locator("#tcell .tprice").first.inner_text() if page.locator("#tcell .tprice").count() else None
    data["tickerLabel"] = page.locator("#tcell .tlabel").first.inner_text() if page.locator("#tcell .tlabel").count() else None
    data["breaking"] = page.locator("#blist a").count()
    data["stories"] = page.locator("#storyStrip .story-card").count()
    data["trends"] = page.locator("#trendList .trend-row").count()
    data["mapPins"] = page.locator("#pinG .pin").count()
    data["mapPaths"] = page.locator("#landG path").count()
    data["legend"] = page.locator("#legend .lg").count()
    page.screenshot(path=str(OUT / f"{label}-home.png"), full_page=False)

    # 지도 열기(모바일)
    if page.locator("#mapOpenBtn").is_visible():
        page.locator("#mapOpenBtn").click()
        page.wait_for_timeout(900)
        page.screenshot(path=str(OUT / f"{label}-map.png"))
        page.locator("#mapClose").click()
        page.wait_for_timeout(300)

    # 첫 기사
    first = page.locator("#featStrip .feat-card").first
    href = first.get_attribute("href")
    first.click()
    page.wait_for_timeout(900)
    data["articleTitle"] = page.locator("#articlePage h1").inner_text() if page.locator("#articlePage h1").count() else None
    data["articleParagraphs"] = page.locator("#articlePage .article-body p").count()
    data["articleSource"] = page.locator("#articlePage .src-note b").inner_text() if page.locator("#articlePage .src-note b").count() else None
    data["articleLink"] = page.locator("#actOriginal").get_attribute("href") if page.locator("#actOriginal").count() else None
    page.screenshot(path=str(OUT / f"{label}-article.png"))

    # 저장
    if page.locator("#actSave").count():
        page.locator("#actSave").click()
        page.wait_for_timeout(400)
        data["savedAfterClick"] = page.locator("#actSave").inner_text()

    # 금융
    page.goto(URL + "#/markets", wait_until="networkidle")
    page.wait_for_timeout(1200)
    data["marketCards"] = page.locator("#marketsPage .idx-c").count()
    data["marketNews"] = page.locator("#marketsPage .list .row").count()
    data["calDayEvents"] = page.locator("#marketsPage .calgrid .ev").count()
    data["signals"] = page.locator("#marketsPage .sqw").count()
    page.screenshot(path=str(OUT / f"{label}-markets.png"))

    # 인사이트
    page.goto(URL + "#/insight", wait_until="networkidle")
    page.wait_for_timeout(900)
    data["cities"] = page.locator("#insightPage .city").count()
    data["topics"] = page.locator("#insightPage .topic").count()
    page.screenshot(path=str(OUT / f"{label}-insight.png"))

    # 검색
    page.goto(URL + "#/search?q=" + "%EC%9A%B0%ED%81%AC%EB%9D%BC%EC%9D%B4%EB%82%98", wait_until="networkidle")
    page.wait_for_timeout(900)
    data["searchRows"] = page.locator("#searchPage .list .row").count()
    data["searchCount"] = page.locator("#searchPage .ph + div b").count()
    page.screenshot(path=str(OUT / f"{label}-search.png"))

    # 소개
    page.goto(URL + "#/about", wait_until="networkidle")
    page.wait_for_timeout(700)
    data["aboutSources"] = page.locator("#aboutPage .list .row").count()
    page.screenshot(path=str(OUT / f"{label}-about.png"))

    # 저장한 기사
    page.goto(URL + "#/saved", wait_until="networkidle")
    page.wait_for_timeout(600)
    data["savedRows"] = page.locator("#savedPage .list .row").count()

    return data


def main():
    server = None
    if URL.startswith("http://127.0.0.1"):
        server = subprocess.Popen([sys.executable, "-m", "http.server", "8099", "--bind", "127.0.0.1"], cwd=str(ROOT),
                                  stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        time.sleep(1.2)
    result = {}
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch()
            for label, vp, ua in [
                ("mobile", {"width": 390, "height": 844}, "Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 Mobile/15E148 Safari/604.1"),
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
    finally:
        if server:
            server.terminate()
    print(json.dumps(result, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()

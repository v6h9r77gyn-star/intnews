# INTnews 배포 메모 (다음 실행용)

## 현재 상태 (2026-12-12 23:40 KST) — 완전 자동 운영 중
- **라이브: https://v6h9r77gyn-star.github.io/intnews/** (HTTP 200, HTTPS 강제)
- 저장소 `https://github.com/v6h9r77gyn-star/intnews` (public, `main`)
- **워크플로 가동**: `.github/workflows/update-news.yml` — 30분 크론 + 수동 실행, update→deploy 2 job 모두 성공
  - 첫 실행 `48986330601` (수동 dispatch): update 47s, deploy 9s, 성공
  - 데이터 자동 커밋 `8705981 data: 2026-12-12 14:36 UTC` (약 40초 수집)
- **Pages: `build_type: workflow`** — 첫 deploy-pages 배포 때 GitHub 이 자동 전환함(처음엔 legacy branch 로 켰음)
- 라이브 데이터 1분 내 반영 확인: `data/home.json` `generatedAt 2026-12-12T14:36:33Z` = 23:36 KST
- 라이브 QA: 모바일 390×844 / 데스크톱 1280×800 콘솔 오류 0건

## 운영 명령
```bash
# 수동 갱신·배포
gh workflow run update-news.yml -R v6h9r77gyn-star/intnews
gh run list -R v6h9r77gyn-star/intnews --limit 3
# 라이브 점검
LD_LIBRARY_PATH=/workspace/.libs/x/usr/lib/x86_64-linux-gnu \
  python3 qa/local_check.py https://v6h9r77gyn-star.github.io/intnews/
```

## 권한 메모 (Pickle GitHub App)
- `contents: write` O (코드·데이터 push 가능)
- `workflows` X — 워크플로 파일 push 는 여전히 거부됨(`without workflows permission`). 워크플로를 고치려면
  github.com/settings/installations → Pickle → Configure 에서 Workflows 권한을 켜거나, GitHub 웹 편집기로 수정.
- `pages` X — `POST/PUT /repos/{owner}/{repo}/pages` 403. Pages 설정 변경은 사용자 웹에서.
- 그래서 이번엔 사용자가 (1) Settings → Pages → Deploy from a branch(main /) 로 켜고, (2) 웹 편집기로 워크플로 파일을 추가했고, 이후 deploy-pages 첫 배포로 build_type 이 workflow 로 자동 전환됨.

## 워크플로 본문 (`.github/workflows/update-news.yml`)
```yaml
name: Update news data

on:
  schedule:
    - cron: "*/30 * * * *"
  workflow_dispatch:

permissions:
  contents: write
  pages: write
  id-token: write

concurrency:
  group: pages
  cancel-in-progress: false

jobs:
  update:
    runs-on: ubuntu-latest
    timeout-minutes: 15
    steps:
      - name: Checkout
        uses: actions/checkout@v4

      - name: Set up Python
        uses: actions/setup-python@v5
        with:
          python-version: "3.12"

      - name: Collect feeds and market data
        run: python scripts/update_feeds.py

      - name: Commit data
        run: |
          git config user.name "intnews-bot"
          git config user.email "intnews-bot@users.noreply.github.com"
          git add data
          if git diff --cached --quiet; then
            echo "no changes"
          else
            git commit -m "data: $(date -u +'%Y-%m-%d %H:%M UTC')"
            git push
          fi

      - name: Prepare site
        run: |
          mkdir -p _site
          cp index.html worldmap.js favicon.svg _site/
          cp -r data _site/data
          touch _site/.nojekyll

      - name: Upload Pages artifact
        uses: actions/upload-pages-artifact@v3
        with:
          path: _site

  deploy:
    needs: update
    runs-on: ubuntu-latest
    environment:
      name: github-pages
      url: ${{ steps.deployment.outputs.page_url }}
    steps:
      - name: Deploy to GitHub Pages
        id: deployment
        uses: actions/deploy-pages@v4
```

## 검증 (2026-12-12, 푸시된 파일 그대로)
프로젝트 하위 경로(`/intnews/`)를 흉내 낸 로컬 서빙 + `qa/local_check.py`:
```
cd /workspace/_serve && LD_LIBRARY_PATH=/workspace/.libs/x/usr/lib/x86_64-linux-gnu \
  python3 qa/local_check.py http://127.0.0.1:8099/intnews/
```
- 모바일 390×844 / 데스크톱 1280×800 모두 **콘솔 오류 0건**
- 기사 6+12, 속보 6, 연속보도 8, 트렌드 10, 지도 핀 17(데스크톱)/경로 176, 지표 8, 캘린더 이벤트 9, 도시 13, 테마 6, 검색 9건, 출처 31, 저장 동작 OK
- 원격 `index.html` md5 = 로컬과 동일 (`bac9e757…`)

## 라이브 검증 (Pages 켜진 뒤)
```
LD_LIBRARY_PATH=/workspace/.libs/x/usr/lib/x86_64-linux-gnu \
  python3 qa/local_check.py https://v6h9r77gyn-star.github.io/intnews/
```

## 운영자 칼럼 (2026-12-12 추가)
- `data/columns.json` 하나로 관리: `operator`(소개 배너) + `columns[]`(칼럼).
- 화면: `#/columns` 목록(운영자 배너 · 대표 칼럼 · 칼럼 더 보기) / `#/columns/<slug>` 상세(인용구 · 본문 · 저장 · 공유 · 주소 복사 · 다음 칼럼).
- 진입: ☰ 서랍 `운영자 칼럼`, 헤더 우측 `칼럼` 필, 푸터 `운영자 칼럼`.
- 수집 스크립트는 정해진 파일만 write 하므로 `data/columns.json`은 30분 크론에도 그대로 배포된다(`cp -r data _site/data`).
- 새 칼럼 추가: `columns` 배열에 `{slug,title,subtitle,author,role,publishedAt,category,tags,readMinutes,featured,quote,paragraphs[]}` 추가.
- 점검: `python3 qa/columns_check.py <URL>` — 목록/상세/저장 유지/라이트/가로 넘침/콘솔 오류.
- 첫 배포: 커밋 `326d276`, 워크플로 런 `48987409313` (success).

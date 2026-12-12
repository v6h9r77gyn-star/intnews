# INTnews 배포 메모 (다음 실행용)

## 현재 상태 (2026-12-12 23:5x KST) — 라이브 운영 중
- **라이브: https://v6h9r77gyn-star.github.io/intnews/** (HTTP 200, HTTPS 강제)
- 저장소 `https://github.com/v6h9r77gyn-star/intnews` (public, `main`, HEAD `14cc3cb`)
- Pages: **`build_type: legacy`, source `main /`** — push 할 때마다 자동 재빌드 (워크플로 불필요)
- 데이터: 2026-12-12 23:33 KST 수집분 라이브 반영 (기사 304 · 지도 149 · 일정 236 · 콘솔 오류 0)
- 갱신 방법(현재): `python3 scripts/update_feeds.py` → `git add data && git commit && git push` (약 40초 소요)
- **`.github/workflows/update-news.yml` 는 아직 원격에 없음** (30분 크론은 미가동).
  - GitHub App(Pickle)에 `workflows` 권한이 없어 push 거부됨:
    `refusing to allow a GitHub App to create or update workflow ... without workflows permission`
  - REST contents API 로도 403 `Resource not accessible by integration`
  - 로컬 백업: `/workspace/intnews-workflow-backup.yml` (아래 본문과 동일)
  - 로컬 히스토리는 filter-branch 로 워크플로 파일만 제거해 재작성됨(원본 refs 는 `refs/original/`)
- **GitHub Pages 꺼져 있음(`has_pages: false`), API 로 켤 수 없음.**
  - `POST/PUT /repos/{owner}/{repo}/pages` → 403 `Resource not accessible by integration`
  - 저장소 권한 자체는 `admin/maintain/push` 모두 true — 즉 앱에 `pages: write` 스코프가 없는 문제

## 사용자가 해줄 일 (둘 중 하나)
### A. 지금 바로 라이브 (워크플로 없이, 2클릭)
저장소 → Settings → Pages → Build and deployment → Source: **Deploy from a branch**
→ Branch: **main** / **/(root)** → Save.
- 약 1분 뒤 `https://v6h9r77gyn-star.github.io/intnews/` 라이브, push 할 때마다 자동 재배포
- 데이터 갱신은 자동 크론이 없으므로, 필요할 때 `python scripts/update_feeds.py` 후 `data/` 커밋·푸시(권한 있음) 또는 Pickle 예약 작업으로 대체

### B. 설계대로 (워크플로 + Actions 배포)
1. github.com/settings/installations → Pickle → Configure → **Pages**, **Workflows** 권한 허용
   (앱이 해당 스코프를 요청하지 않으면 이 경로가 안 보일 수 있음)
2. 또는 웹 편집기로 워크플로 파일 직접 생성:
   `https://github.com/v6h9r77gyn-star/intnews/new/main/.github/workflows/update-news.yml` 에 아래 본문 붙여넣기
3. 저장소 → Settings → Pages → Source: **GitHub Actions**

권한만 열리면 나머지(워크플로 push, Pages 활성화, 첫 실행, 라이브 검증)는 자동으로 진행 가능.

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

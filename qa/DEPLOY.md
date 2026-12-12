# INTnews 배포 메모 (다음 실행용)

## 현재 상태
- 사이트·파이프라인·워크플로 완성. `/workspace/intnews`에 git 커밋 3개, `main` 브랜치 준비됨.
- GitHub 저장소만 없음. `gh repo create`는 "Resource not accessible by integration"으로 거부됨
  (GitHub App 설치는 저장소 생성 권한이 없음). `gh repo list`에는 `v6h9r77gyn-star/backyard-baseball`만 보임.

## 사용자가 해줄 일
1. github.com/new → 이름 `intnews` → Public → Create repository (README 없이)
2. github.com/apps/pickle/installations/new → `intnews` 선택 → Install/Approve

## 저장소가 생기면 실행
```bash
cd /workspace/intnews
git remote add origin https://github.com/v6h9r77gyn-star/intnews.git   # 이미 있으면 생략
git push -u origin main

# Pages 활성화 (workflow 방식). 실패하면 사용자가 Settings → Pages → Source: GitHub Actions 선택
gh api -X POST repos/v6h9r77gyn-star/intnews/pages -f build_type=workflow

# 첫 수집·배포 실행
gh workflow run update-news.yml -R v6h9r77gyn-star/intnews
gh run list -R v6h9r77gyn-star/intnews --limit 3
```

## 라이브 검증
```bash
LD_LIBRARY_PATH=/workspace/.libs/x/usr/lib/x86_64-linux-gnu \
  python3 qa/local_check.py https://v6h9r77gyn-star.github.io/intnews/
```
- 모바일 390×844, 데스크톱 1280×800
- 콘솔 오류 0, 스크린샷 `qa/shots/live-*.png`

## 확인된 로컬 결과 (2026-12-12)
- 기사 299건 / 지도 140건 / 전광판 13종목 / 지표 8 / 캘린더 194 / 도시 13 / 연속보도 8 / 테마 12
- 콘솔 오류 0건, 기사 원문 링크·저장·검색·카테고리·테마·글자 크기 동작

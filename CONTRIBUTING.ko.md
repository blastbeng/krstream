# 기여하기

[English](CONTRIBUTING.md) · 한국어 · [Italiano](CONTRIBUTING.it.md)

도움을 주셔서 감사합니다. 긴 설명은 [docs/ko/contributing.md](docs/ko/contributing.md)에 있고, 이
문서는 요약입니다.

## 양보할 수 없는 규칙

- **저장소에 비밀 금지.** 자격 증명, 토큰, 쿠키, 세션 파일, 호스트 이름, LAN 주소, 개인 경로를 코드,
  문서, 테스트, 로그, 스크린샷에 넣지 않습니다. 캡처한 페이지도 트리에 넣지 않으며, 테스트 입력은
  `backend/tests/pages.py`에서 코드로 만듭니다. CI의 `scripts/check_no_secrets.py`가 이를
  검사하고 발견 시 빌드를 실패시킵니다.
- **테스트는 테스트이지 데이터가 아닙니다.** 테스트 페이지는 코드로 만들고, 런타임에 저장된 페이지로
  응답하는 일은 없습니다.
- **소스를 존중합니다.** 어댑터당 10분에 최대 한 번 폴링, 조건부 GET, 백오프, 정직한 `User-Agent`,
  접근 제어 우회 금지.
- **중립적인 표현.** 이름, 문서, 커밋, 이슈, 릴리스 노트에 "piracy", "cracked", "warez", "illegal",
  "scene", "rip"을 쓰지 않습니다.
- **MIT in, MIT out.** 다른 프로젝트에서 파생된 코드는 그 프로젝트의 라이선스와 출처 표기를 유지합니다.
- **세 언어 동기화.** 영어가 기본이며, 한국어와 이탈리아어를 같은 변경에서 함께 갱신합니다.

## 개발

```sh
python3 -m venv .venv
. .venv/bin/activate
pip install -r requirements-dev.txt
ruff check .
ruff format --check .
python -m pytest -q
python3 scripts/check_no_secrets.py
```

문서:

```sh
pip install -r requirements-docs.txt
mkdocs serve
```

CI는 네트워크를 쓰지 않습니다. 파서 테스트는 코드로 생성한 페이지로만 실행합니다. 어댑터별 실시간 스모크
테스트는 소스 접근이 허용된 기계에서 수동으로 실행하고 결과를 풀 리퀘스트에 기록합니다.

## 릴리스

릴리스마다 로드맵 한 단계. 체인지로그 항목은 `CHANGELOG.md`(Keep a Changelog)에 넣고, 릴리스는 그
항목을 추출하는 `release` 워크플로(`workflow_dispatch`)에서 게시합니다.

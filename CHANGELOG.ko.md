# 체인지로그

[English](CHANGELOG.md) · 한국어 · [Italiano](CHANGELOG.it.md)

이 프로젝트의 주요 변경 사항을 이 파일에 기록합니다.

형식은 [Keep a Changelog](https://keepachangelog.com/ko/1.1.0/)를 따르며, 이 프로젝트는
[유의적 버전](https://semver.org/lang/ko/)을 따릅니다.

## [Unreleased]

## [0.8.0] - 2026-11-30

Pages의 `/krstream/repo` 경로가 Kodi 애드온 저장소가 되었습니다. Kodi는 여기서 애드온을 설치하고
새 버전이 있는지 스스로 확인할 수 있습니다. 저장소에 올리는 바이너리는 없고, 테스트가 도는 것과 같은
소스에서 CI가 이 폴더를 만들기만 합니다. Pages가 게시하는 것이 곧 `main`이니 늘 최신입니다.

### 추가

- `scripts/build_kodi_repo.py`: 오프라인에서 동작하는 결정적 생성기 — 두 애드온을 패키징하고, 카탈로그
  `addons.xml`과 그 `.md5`를 쓰며(체크섬을 검증할 수 없는 저장소는 Kodi가 받아 들이지 않습니다), 각 zip을
  `<addon-id>/<id>-<version>.zip`에 놓고, Pages가 디렉터리 목록을 보여주지 않으니 `index.html` 링크
  페이지를 만듭니다. 같은 입력을 두 번 실행하면 바이트 단위로 같은 결과가 나옵니다: zip 시각은 고정이고
  항목은 순서대로 담습니다.
- `addon/repository.krstream/addon.xml`: 저장소 애드온 — 게시된 주소를 `<info>`, `<checksum>`,
  `<datadir zip="true">`가 가리켜야만 Kodi는 다른 애드온을 나열합니다. 일반 파일 소스으로는 zip 설치는
  되어도 업데이트 제안은 오지 않습니다.
- `addon/tests/test_kodi_repo.py`: 두 애드온이 같은 릴리스에 있어야 한다는 것 등을 보는 오프라인 테스트
  여섯 개 — 레이아웃과 선언된 자산이 맞아야 하고, 체크섬 파일은 카탈로그의 md5와 같아야 하고, 카탈로그는
  id 순으로 정렬되어야 하고, 매니페스트 주소는 게시된 경로와 같아야 하고, 생성한 페이지의 모든 링크는
  실제로 쓴 파일을 가리켜야 합니다. 애드온 테스트는 모두 42개.
- `docs/en/install-from-repository.md` (+ `docs/ko/`, `docs/it/`): 세 언어 가이드 — 소스 추가, 저장소를
  통한 설치, 자동 업데이트 허용, 저장소가 비어 답할 때 볼 것.

### 변경

- 버전은 백엔드, 애드온, zip 모두 0.8.0으로 맞춰 릴리스가 하나의 번호를 갖습니다.
- `.github/workflows/pages.yml`: Pages 아티팩트를 올리기 직전에 생성기로 `site/repo/`를 빌드하고, 체크섬이
  카탈로그와 같은지 빌드 안에서 확인합니다.
- 세 언어로 상호 링크를 넣었습니다: 설치와 빠른 시작 페이지, FAQ, README에 저장소 가이드로 가는 길이
  생겼습니다.
- README 세 개 맨 앞에 문서 사이트로 가는 단순한 링크를 두었습니다: 첫 화면에서 안내를 찾을 수 있습니다.

### 검증

- 오프라인: 생성기 두 실행 결과가 바이트 단위로 같고, `pytest addon/tests`(42)와 `pytest backend/tests`(77)를
  따로 돌려 모두 통과, `ruff check`와 `ruff format --check` 깨끗, 시크릿 스캔(117개 파일) 깨끗,
  `mkdocs build --strict` 깨끗.
- GitHub에서: push한 커밋에서 `ci`와 `pages` 통과; 게시된 `addons.xml`과 그 `.md5`, zip과 링크 페이지를
  HTTPS로 받아 체크섬이 같음을 확인.
- 실제 Kodi 21에서: 게시된 zip으로 `repository.krstream`을 설치하고, Kodi가 하듯이 업데이트 확인을
  돌렸습니다 — 카탈로그를 HTTPS로 받아 게시된 체크섬과 md5가 같은지 확인했고, 설치된 0.7.0 앞에
  카탈로그의 0.8.0이 나열되니 업데이트가 제시됩니다. 두 zip도 그 기기에서 내려받습니다.
  다시 하지 않은 것: Kodi 메뉴로 애드온 자체를 설치하는 것, 그건 화면으로 하는 일입니다.

## [0.7.0] - 2026-11-30

로드맵 7단계: 검색, "새" 피드 커서, 그리고 세 언어 문자열입니다. 새 피드는 이제 폴러가 먼저 발견한 것이
아니라 소스가 게시한 내용을 따릅니다.

### 변경

- `backend/krstream/db.py`: `list_new()`는 커서를 파서가 소스에서 읽은 게시 시간과 비교하고 그 순서로
  정렬합니다 — 그래서 피드는 소스 스스로 새롭다고 부르는 것부터 시작합니다. `first_seen_at`은 기존처럼
  발견 기록으로 남습니다. 파서가 게시 시간을 읽지 못한 항목은 저장되지만 피드에는 들지 않습니다 — 그 항목을
  보여 줄 수 있는 메뉴(카테고리, 시리즈, 검색)는 여전히 보여 줍니다.
- 백엔드·애드온·zip 버전을 0.7.0으로 맞췄습니다 — 릴리스는 번호를 하나만 갖습니다. 버전을 단언하는 테스트는
  이제 그 값을 패키지에서 읽습니다.

### 추가

- `addon/tests/test_package.py`: 오프라인 검증 두 개를 추가했습니다 — 애드온 문자열이 en/ko/it에 모두 있고
  세 파일의 `msgctxt` 집합이 같으며, 영어는 원본 언어이고 한국어·이탈리아어는 완전히 번역되어 있고 한국어
  문자열 대부분에 한글이 들어 있습니다; 영어 문서 페이지마다 한국어·이탈리아어 짝이 있고 언어 전환기가
  있습니다.
- `docs/en/spike-primary-source.md`(그리고 `docs/ko/`, `docs/it/`): 검색 탐지를 표로 정리하고 헤드리스
  브라우저 증거를 기록했습니다 — 소스는 텍스트 질의에는 브라우저에게만 답하므로, `/v1/search`는 라이브
  폴링이 채우는 저장 카탈로그에서 답합니다.
- README와 문서(en/ko/it)에도 같은 뜻을 담았습니다 — 새 피드가 무엇과 비교하는지, 검색이 왜 카탈로그에서
  답하는지.

### 검증

- 오프라인: `ruff check`, `ruff format --check`, 비밀 스캔(111개 파일)과 두 스위트 모두 통과 — 백엔드
  테스트 77개, 애드온 테스트 36개, 소켓을 열지 않습니다; `mkdocs build --strict`도 깨끗합니다.
- 실제 Docker 호스트에서: `scripts/deploy.sh`를 두 번 실행해도 같은 상태입니다 — 항목 660개, 시리즈 296개,
  마이그레이션은 "already up to date", 중복 없음, 수동 단계 없음. `/v1/health`는 초록, 회로는 닫힘, 폴링
  루프는 도는 중입니다.
- 실제 기계의 API에서: 24시간 전 커서가 항목 44개를 답하고 가장 최근 게시는 17시간 전이며 유료 요금제는
  없습니다; 기본 일주일 커서는 200개를 게시 시간 순으로 답하고, 오늘로 둔 커서는 0을 답습니다;
  `/v1/search`의 한국어 입력(`테이블`)은 여전히 항목 12개를 답합니다.
- 실제 Kodi 21 기계에서 설치된 0.7.0 zip을 JSON-RPC로 살펴보면: 메뉴 레이블은 UI가 이탈리아어일 때
  이탈리아어이고 UI를 한국어로 바꾸면 한국어이며, 둘 다 애드온 자체 문자열에서 읽힙니다; 새 피드는 첫
  방문에서 항목을 나열하고 두 번째 방문에서는 비어 답합니다 — 애드온이 써 둔 커서가 '지금'이기 때문입니다;
  한국어 제목은 애드온을 통해 렌더링됩니다.

## [0.6.0] - 2026-11-30

로드맵 6단계: 재생입니다. 애드온에서 클릭하면 이제 플레이어까지 이어집니다. 직접 스트림은 소스가 요구한
조건과 함께 넘기고, DRM 응답은 `inputstream.adaptive`에 넘깁니다 — 라이선스는 그 애드온이 직접 요구합니다.
대리 전송은 없고, 빌드 시점에 고정된 URL도 없습니다.

### 추가

- `resources/lib/krstream/plugin.py`: DRM 분기입니다. 클릭이 `inputstream.adaptive`에 필요한 값을 설정합니다
  — 매니페스트 종류(응답이 정하고 확장자는 대체 수단), 키 시스템, `<라이선스 url>|<헤더>|R{SSM}|` 형식의
  라이선스 키, 스트림 헤더 — 그리고 콘텐츠 조회를 꺼서 플레이어가 URL을 그대로 받습니다. 라이선스 주소가
  없는 DRM 응답이나 매니페스트 종류를 알 수 없는 응답은 플레이어 안에서 터지기 전에 명시된 메시지로
  거부합니다.
- `resources/lib/krstream/plugin.py`: 백엔드가 나열한 자막을 재생 항목에 첨부합니다.
- `backend/krstream/adapters/primary.py`: `media_headers()`는 소스 자체 플레이어가 미디어 URL과 함께
  보내는 조건을 반환합니다 — 플레이어 페이지를 `Referer`로, 사이트를 `Origin`으로. 우리 네트워크에서 이
  조건이 뭔가를 바꾼다고는 주장하지 않습니다. 미디어 가장자리는 `403`으로 답합니다.
- `addon/tests/`: 직접·DRM·불완전 DRM·자막 분기를 다루는 오프라인 테스트 4개(총 34개). DRM 거부를
  단언하던 테스트는 이제 라이선스 주소가 없는 DRM 응답을 단언합니다.

### 변경

- 문자열 30029가 실제로 보고하는 내용을 씁니다 — 라이선스 주소가 없는 DRM 응답 — en/ko/it를 맞췄습니다.
  이전 텍스트는 애드온이 DRM을 재생할 수 없다고 했는데, 이제 사실이 아닙니다.
- 백엔드·애드온·zip 모두 0.6.0으로 맞춰, 릴리스 하나가 하나의 번호를 갖습니다.

### 검증

- `ruff check`, `ruff format --check`, 시크릿 검사와 두 스위트를 오프라인에서 통과했습니다: 백엔드 76개,
  애드온 34개, 소켓을 열지 않습니다. `scripts/build_addon.py`가 0.6.0 zip을 만듭니다.
- 실제 Docker 호스트에서: `scripts/deploy.sh`를 두 번 실행하면 같은 상태입니다 — 마이그레이션은 "이미
  최신", 항목 660개·시리즈 296개가 전후 동일, 중복 없음, 수동 단계 없음.
- `/v1/health`는 초록이고 폴링 루프가 돌며, 데이터는 컨테이너 재생성 이후에도 그대로였습니다.
- `/v1/new?since=<24시간 전>`이 답합니다: `파이널 테이블` 12화, 15시간 전 게시, 유료 요금제 없음.
- 실제 Kodi 21 기기에서 설치한 애드온으로 확인했습니다: 탐색은 한국어 라벨을 보여주고, 재생은 클릭을
  해석해 로그에 핸드오버(`resolve ok … direct`)를 조건과 함께 남깁니다 — 이후 소스의 미디어 가장자리가
  `403`으로 답합니다. 스파이크 보고서가 기록한 그대로이고, 스파이크 이후 가장자리 노드 하나의 인증서가
  만료되기도 했습니다.
- 그 기기의 Kodi 플레이어가 직접 도달 가능한 HTTPS 스트림을 이 애드온이 만드는 `url|Header=value` 방식으로
  30초 이상 정상 배속 재생했습니다.
- DRM 핸드오버는 이 기기에서 오프라인 테스트로만 확인했습니다: Widevine CDM이 설치돼 있지 않고, 아직 DRM
  응답을 반환하는 어댑터가 없습니다(로드맵 8단계).

## [0.5.1] - 2026-11-30

로드맵 5단계 후속 작업: 애드온 아이콘, 애드온 설명, 스킨 폰트.

### 변경

- 애드온 아이콘: 어두운 배경에 한국식 빨간 원판과 흰색 "한" 글자를 얹은 디자인으로 바꿨습니다.
  64픽셀까지 읽을 수 있는지 확인했습니다.
- 사용자가 보는 애드온 요약과 설명(en/ko/it)을 다시 썼습니다. 메뉴에서 무엇을 할 수 있는지, 로컬
  네트워크에 krstream 백엔드가 실행 중이어야 한다는 내용을 담습니다.
- `scripts/kodi-hangul-font.sh`는 `scripts/kodi-skin-font.sh`로 바뀌었고, 폰트를 새로 설치하는 대신
  Estuary가 이미 갖고 있는 라틴 문자 외 텍스트용 폰트셋을 선택합니다. 인터페이스에서 "Arial 기반"으로
  보이는 항목은 Kodi가 함께 배포하는 전체 유니코드 폰트를 가리키는데, 이 폰트는 한글과 함께 Noto Sans
  KR 빌드에 없는 문장 부호도 그립니다 — 스킨의 정렬 줄은 필드를 `∙`(U+2219)로 구분하며, 바로 그것이
  빈 네모였습니다. `--remove-legacy-skin-copy`는 이전 방식이 기기에 남긴 사용자 스킨 복사본을 지웁니다.
- en/ko/it 문서의 한국어 폰트 절을 그 내장 폰트셋 기준으로 다시 썼고, 직접 폰트를 설치하는 사람을
  위한 `.ttf`·정적 굵기 참고 사항은 남겨뒀습니다. 사이트 스크린샷은 변경 뒤 기기에서 다시 찍은 것으로
  교체했습니다.
- 릴리스 번호를 하나로 맞추기 위해 애드온·백엔드·zip을 0.5.1로 올렸습니다.

그 외 동작은 0.5.0과 같습니다 — 메뉴, API 호출, 테스트 그대로입니다.

## [0.5.0] - 2026-11-29

로드맵 5단계: Kodi 애드온. `plugin.video.krstream`은 `/v1` API를 쓰는 얇은 클라이언트로, 설정, 메뉴,
실시간 목록, 검색, 새 항목 커서를 제공하며 LibreELEC과 Android의 Kodi 21용 설치 zip 하나로
패키징됩니다. 재생(직접 스트림 먼저, 다음 DRM 패스스루)은 6단계입니다.

### 추가

- `addon/plugin.video.krstream/`: 애드온 메타데이터(`xbmc.python 3.0.0`, `script.module.requests`),
  Kodi 21 설정(`backend_url`, `api_token`, `cache_ttl`, `page_size`), en_gb / ko_kr / it_it 문자열,
  아이콘, `resources/lib`를 `sys.path`에 넣는 `default.py`.
- `resources/lib/krstream/api.py`: TTL 캐시를 둔 HTTP 클라이언트 하나, 로그에 남지 않는 토큰,
  `not-configured`, `unreachable`, `unauthorized`, `busy`, `http`, `bad-response` 오류 종류를 지역화된
  메시지로 대응.
- `resources/lib/krstream/plugin.py`: 새 항목 피드, 카테고리, 시리즈, 에피소드, 검색, 소스, 설정,
  재생 라우팅. `is_direct` 스트림은 헤더와 함께 Kodi에 넘기고, DRM 응답은 6단계 전까지 명시적
  메시지로 거부합니다.
- `resources/lib/krstream/state.py`, `views.py`: 애드온 프로필에 저장하는 "지난 방문 이후" 커서와,
  Kodi 없이 테스트할 수 있는 순수 행 매핑.
- `addon/tests/`: `xbmc*` 스텁과 가짜 API를 쓰는 오프라인 테스트 30개. 소켓을 열지 않습니다.
- `scripts/build_addon.py`: 버전 불일치를 거부하고 테스트나 `__pycache__`를 넣지 않는 결정적
  zip(`dist/plugin.video.krstream-<version>.zip`).
- `scripts/kodi-hangul-font.sh`: Estuary의 Noto Sans에 한글이 없어 한국어 라벨이 빈 네모로 보이는
  문제를 호스트에서 고치는 스크립트. Noto Sans KR을 쓰는 사용자 스킨 복사본을 설치하며 원래
  모습은 유지합니다.
- CI: `addon` 작업이 애드온 테스트를 돌리고 zip을 만들어 아티팩트로 올리며, 릴리스 워크플로가 그
  zip을 릴리스에 첨부합니다.

### 변경

- `scripts/deploy.sh`가 POSIX `sh`가 되었습니다. 대상 호스트가 busybox ash이기 때문이며, LibreELEC
  애드온 경로에서 Docker를 찾고, busybox `stat`에서도 동작하며, systemd 유닛이 `KRSTREAM_ENV_FILE`을
  보간할 수 있도록 스택 로컬 `.env`를 씁니다.
- 백엔드가 `0.5.0`을 보고하므로 API, 애드온, zip이 같은 번호를 씁니다.
- en/ko/it 문서, README, 체인지로그가 애드온 흐름, 호스트 폰트 해결, 스택별 설정 디렉터리 관례를
  설명하고 우리 UI 스크린샷을 보여 줍니다.

### 수정

- 한국어 제목이 폰트 팩 설치에 의존하지 않습니다. Kodi 21.3에서 해결 방법을 검증했으며, `.otf` 스킨
  폰트는 오류 없이 열리고 아무 글자도 그리지 않지만 같은 글꼴의 `.ttf`는 동작한다는 함정도
  포함합니다.

## [0.4.0] - 2026-11-29

로드맵 4단계: 백엔드가 실제로 도는 서비스가 되었습니다. 컨테이너 하나가 12분 주기로 기본 소스를
폴링하고, 찾은 것을 SQLite에 저장하며, 공유 토큰 하나 뒤에서 문서화된 `/v1` API를 제공합니다. 애드온은
아직 없으며 다음은 5단계입니다.

### 추가

- `backend/krstream/config.py`: 환경 변수를 한 번 읽고 검증합니다. 토큰 누락, 자리표시자, 10분 미만의
  주기, 알 수 없는 어댑터, base URL 없는 활성 어댑터는 변수 이름을 담은 오류와 함께 기동을 멈춥니다.
- `backend/krstream/httpclient.py`: 조건부 GET(`If-None-Match` / `If-Modified-Since`), TTL 페이지
  캐시, URL별 단일 실행, 백오프를 둔 재시도 한 번, 대기 시간이 두 배로 늘어나는 호스트별 서킷
  브레이커, 정직한 `User-Agent`. 전송 계층을 주입할 수 있어 테스트는 소켓을 열지 않습니다.
- `backend/krstream/poller.py`: 어댑터별 작업 하나. 카테고리마다 가져와 upsert하며, 실패한 카테고리는
  기록하고 성공한 카테고리는 유지합니다. 성공한 카테고리가 없는 어댑터는 정상으로 기록하지 않습니다.
- `backend/krstream/storage.py`: 잠금 뒤의 SQLite 연결 하나, 시작 시 마이그레이션, WAL, 그리고
  write-ahead log를 포함한 크기 보고.
- `backend/krstream/api.py`: `/v1/health`(공개, 카탈로그 데이터 없음), `/v1/categories`,
  `/v1/series`, `/v1/series/{id}/episodes`, `/v1/new?since=&source=`, 한국어 입력을 받는
  `/v1/search?q=`, `POST /v1/resolve`, `/v1/stats`. 모두 `Authorization: Bearer` 뒤에 있습니다.
  소스 실패는 `502`, 열린 브레이커는 `Retry-After`와 함께 `503`이며, 성공 응답은
  `KRSTREAM_RESOLVE_CACHE_SECONDS` 동안 캐시됩니다.
- `backend/krstream/__main__.py`: URL을 가리는 로깅, 어댑터별 인터벌 작업이 있는 APScheduler(60초
  지터, 즉시 첫 실행), uvicorn. 운영과 검증을 위한 `--migrate-only`, `--poll-once` 모드.
- `backend/Dockerfile`(python:3.12-slim, 비루트 uid 10001), `docker-compose.yml`(명명 볼륨,
  `cap_drop: ALL`, `no-new-privileges`, tmpfs `/tmp`, 로그 로테이션), 고정된
  `backend/requirements.txt`, `backend/.dockerignore`.
- `scripts/deploy.sh`: 멱등 pull → 빌드 → 마이그레이션 → 기동 → 헬스 → 첫 폴링 검증. 잠금 파일,
  비밀 파일을 실행하지 않는 `KEY=VALUE` 파싱, 비밀 파일 권한 자동 600, 선택적
  `docker-compose@<name>.service` 재시작, 프롬프트 없음, 파괴적 단계 없음.
- 오프라인 테스트 40개 추가(총 76개): 설정 검증, 캐시와 조건부 GET, 재시도, 브레이커 열림과 복구,
  동시 폴링을 포함한 폴링 멱등성, 부분·전체 소스 실패, 토큰 가드, 한국어 검색, resolve 캐시, CLI 모드.

### 변경

- `requirements-dev.txt`가 `backend/requirements.txt`의 런타임 고정 버전(uvicorn 포함)을
  설치하므로, 로컬이나 CI 테스트가 실제 배포되는 버전으로 실행됩니다.
- `.env.example`이 코드와 일치합니다: `KRSTREAM_ADAPTERS=primary`, 요청 타임아웃과 브레이커 설정,
  값 뒤 인라인 주석 없음, 배포 시 변수 문서화.
- primary 파서가 자리표시자 썸네일을 포스터로 저장하지 않고 무시합니다.
- `/v1/health`가 `status: ok|degraded`를 보고합니다. degraded는 가려진 오류나 열린 브레이커를 뜻하며,
  API는 저장된 카탈로그를 계속 제공합니다.
- 영어·한국어·이탈리아어 README, 문서 사이트, 상태 표가 4단계를 구현된 것으로, 5단계를 다음으로
  설명합니다.

### 검증

- `ruff check`, `ruff format --check`, `python -m pytest -q`가 네트워크 없이 통과합니다(76개 테스트).
- Docker 29로 이미지를 빌드해 실제 기본 소스에 대해 실행했습니다. 폴링 한 번에 660개 항목과 296개
  시리즈가 저장되었고, `/v1/health`는 `ok`, `/v1/stats`는 `categories_ok: 5`를 보고했으며, 같은 행을
  다시 upsert한 `--poll-once`는 `new: 0`을 보고했습니다.
- `/v1/new?since=<24시간 전>`이 항목을 반환했고, 저장된 항목 중 44개가 최근 24시간 내 공개된
  것이었으며, `테이블` 한국어 검색이 실제 시리즈를 반환했습니다.
- 실제 항목에 대한 `POST /v1/resolve`가 HLS URL을 반환하고 설정된 TTL 동안 캐시했으며
  `expires_at`을 넘겨 제공하지 않았습니다. 이 네트워크에서의 재생은 그대로입니다. 미디어 호스트가
  `curl`과 `ffprobe` 모두에 매니페스트 `403`을 반환하며, 이는 스파이크 보고서에 기록된 그대로입니다.
- 같은 볼륨으로 컨테이너를 재시작해도 660개 항목이 모두 남았습니다. 소스 주소를 일부러 도달 불가로
  만들자 폴링이 실패하고 브레이커가 열렸으며, `/v1/health`는 `degraded`를 반환하고 프로세스는 크래시
  루프 없이 읽기 요청을 계속 처리했습니다.
- `docker compose config`가 비밀 파일 경로를 주입한 커밋된 compose 파일을 받아들이고,
  `scripts/deploy.sh`가 `bash -n`을 통과합니다.

## [0.3.0] - 2026-11-29

로드맵 3단계: 백엔드 코어. 어댑터 계약, 추가만 하는 마이그레이션이 있는 SQLite 스키마, primary 소스
파서가 생겼고 오프라인 테스트 36개로 검증합니다. HTTP 서버, 폴링 루프, 컨테이너는 아직 없습니다.
4단계에서 나옵니다.

### 추가

- 표준 라이브러리만 쓰는 `backend/krstream/` 코어: `htmltree.py`(`html.parser` 위의 작은 읽기 전용
  HTML 트리), `models.py`(정규화된 `ContentItem`, `ResolvedStream`), `adapters/base.py`(`fetch`를
  주입받는 `SourceAdapter` 계약), `adapters/primary.py`(파서와 클릭 시점 플레이어 경로), `db.py`(저장).
- `backend/krstream/migrations/0001_initial.sql`. 파일 이름 순으로 적용하고 `schema_migrations`에
  기록합니다. 테이블은 `series`, `items`, `adapters`이고 `(source, source_id)`가 유일 키입니다.
  `first_seen_at`은 한 번만, `last_seen_at`은 폴링마다 쓰며, 상대 시각 원문과 계산된 절대 시각을
  함께 저장합니다.
- `backend/krstream/adapters/primary.py`는 서버가 렌더링한 그리드(제목, 에피소드 번호, 썸네일, 날짜
  배지, 상대 업로드 시각, 채널)를 읽고, 클릭 시점에 플레이어 경로를 만들며, 플레이어 페이지에서 미디어
  URL을 추출합니다. 페이지 구조가 바뀌면 빈 목록 대신 `SourceGone`을 던집니다.
- `backend/tests/`의 테스트 36개: HTML 트리, 커밋된 캡처에 대한 그리드 파서, 한국어 제목, 상대 시각
  변형, 플레이어 페이지, 어댑터 레지스트리, 마이그레이션 멱등성, 아무것도 넣지 않는 반복 폴링, 새 항목
  쿼리, 파일을 닫았다 다시 열어도 남는 데이터.

### 변경

- `fixtures/primary/2026-11-29/`의 커밋된 캡처를 완전히 정리했습니다. 제3자 호스트와 브랜드는
  `source.invalid` / "Primary Source", 업로더 이름은 `channelNN`, 분석 ID·광고 단위 계정 ID·테마
  이름은 중립 값으로 바꿨습니다. 교체 내역은 캡처 README에 기록했습니다.

### 검증

- `ruff check`, `ruff format --check`, `python -m pytest -q`(36개) 통과,
  `scripts/check_no_secrets.py --all`도 작업 트리에서 통과합니다.
- 같은 파서를 개발 머신에서 실제 카테고리 페이지에 직접 실행했습니다. 드라마 180, 예능 180, 뉴스 180,
  영화 60, 골프 60개 항목, 그중 44개가 당일("오늘") 표시였습니다. 실제 플레이어 페이지는 스파이크
  보고와 같이 HLS 재생목록 URL을 돌려주었습니다. 커밋된 캡처가 응답한 경우는 없으며, 새 회귀 테스트가
  이를 보장합니다.
- 재생 자체는 스파이크 이후 달라지지 않았습니다. 미디어 호스트는 이 네트워크에 대해 미디어 경로 전체를
  여전히 거부합니다. 그래서 primary 어댑터는 그 관문이 설명될 때까지 목록·새 항목 레인에 머뭅니다.

## [0.2.0] - 2026-11-29

로드맵 2단계: 저장소 뼈대, 지속적 통합, 3개 언어 문서 사이트. 런타임 코드는 아직 없습니다. 백엔드는
3단계, 컨테이너와 `deploy.sh`는 4단계, 애드온은 5단계에서 나옵니다.

### 추가

- 저장소 뼈대: `LICENSE`(MIT), `.editorconfig`, 비밀·런타임 데이터·빌드 산출물을 제외하는
  `.gitignore`, 자리표시자만 담은 `.env.example`, 그리고 로드맵이 가리키는 `backend/`, `addon/`,
  `scripts/`, `fixtures/`, `docs/` 구조.
- 영어(기본) `README.md`와 `README.ko.md`, `README.it.md`. 각 문서에 아키텍처 다이어그램, 실제
  로드맵 상태표, 빠른 시작 흐름, 소스 표, 언어 전환 링크를 담았습니다.
- 영어·한국어·이탈리아어 `CONTRIBUTING.md`와 `docs/<lang>/contributing.md`의 상세 문서.
- GitHub Pages용 문서 사이트(`mkdocs.yml`, `requirements-docs.txt`). 영어 / 한국어 / 이탈리아어
  탐색과 언어별 11개 페이지: 개요, 빠른 시작, 애드온 설치, 설정, 아키텍처, 소스와 어댑터, 문제 해결,
  자주 묻는 질문, 기여, 라이선스, 1단계 스파이크 보고서.
- 이 파일의 한국어·이탈리아어 번역(`CHANGELOG.ko.md`, `CHANGELOG.it.md`).
- GitHub Actions:
  - `ci.yml` — 저장소 위생, `ruff check`와 `ruff format --check`, 오프라인 단위·픽스처 테스트(백엔드가
    생기기 전에는 건너뜀), 엄격 모드 문서 빌드, `backend/Dockerfile`이 생기면 동작하는 백엔드 이미지 빌드;
  - `pages.yml` — 문서 사이트를 빌드하고, 게시 산출물에 개인 정보가 없는지 확인한 뒤 GitHub Pages로
    배포;
  - `release.yml` — 요청한 버전의 `CHANGELOG.md` 구간을 추출하고 애드온이 있으면 zip을 만들어 게시하는
    `workflow_dispatch` 릴리스.
- `scripts/check_no_secrets.py`: 사설 IPv4 주소, 개인 홈 경로, LAN 형식 호스트 이름, 자격 증명 형태의
  대입, 알려진 토큰 형식, 세션 쿠키 값을 게시 파일에서 찾으면 실패하는 무의존성 게이트.
- `scripts/changelog_section.py`: 태그가 빈 체인지로그 항목으로 게시되지 않도록 릴리스 워크플로가
  사용합니다.

### 검증

- 문서 사이트가 영어·한국어·이탈리아어 탐색으로 엄격 모드에서 빌드되며, 생성된 페이지에 개인 정보가
  없습니다.
- 저장소의 모든 파이썬 파일에서 `ruff check`와 `ruff format --check`가 통과합니다.
- 위생 게이트가 작업 트리 전체에서 통과하고, 의도적으로 사설 IPv4 주소를 넣은 파일(테스트 후 삭제)과
  자격 증명 형태의 대입(테스트 후 삭제)에서 실패합니다.
- README와 사이트의 모든 로드맵 서술이 완료 / 다음 / 예정으로 구분되어 있으며, 아직 없는 기능을 동작하는
  것으로 설명하지 않습니다.

## [0.1.0] - 2026-11-29

로드맵 1단계: 기본 제3자 소스에 대한 스파이크. 문서만 있고 서비스 코드는 없습니다.

### 추가

- 기본 소스 리졸버 스파이크 보고서를 영어·한국어·이탈리아어로 작성
  (`docs/en|ko|it/spike-primary-source.md`). 세 가지 열린 질문에 대한 근거 포함: 로그인이 필요한지,
  평범한 HTTP 클라이언트에서 소스를 재생할 수 있는지, URL에 세션에 묶인 토큰이나 만료가 있는지.
- Docker 호스트에서 실시간으로 캡처한 정제 픽스처(`fixtures/primary/2026-11-29/`): 카테고리 그리드,
  비디오 페이지, 미디어 URL이 담긴 플레이어 페이지, CDN 거부 헤더, 그리고 캡처와 정제 방법을 설명하는
  README.

### 발견

- 미디어 URL은 서버가 플레이어 페이지에 직접 렌더링합니다. 재생할 소스 XHR도 로그인 단계도 없습니다.
  플레이어 페이지에 대한 `GET` 한 번이 리졸버의 전부입니다.
- 재생 목록 URL에는 쿼리 문자열도, 서명도, 만료도 없고 미디어 엣지로 쿠키가 전송되지 않습니다. 따라서
  백엔드가 유지해야 할 세션 상태가 없습니다.
- CDN은 `/A/` 아래 모든 경로를 우리 네트워크에서 거부합니다. 평범한 클라이언트도, 광고 스택이 닿는 실제
  브라우저도 마찬가지입니다. 목록 레인은 동작하고, 이 소스의 재생 레인은 계정 계층 아래에서 막혀 있습니다.

[Unreleased]: https://github.com/blastbeng/krstream/compare/v0.3.0...HEAD
[0.3.0]: https://github.com/blastbeng/krstream/compare/v0.2.0...v0.3.0
[0.2.0]: https://github.com/blastbeng/krstream/compare/v0.1.0...v0.2.0
[0.1.0]: https://github.com/blastbeng/krstream/releases/tag/v0.1.0

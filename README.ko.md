# krstream

[English](README.md) · 한국어 · [Italiano](README.it.md)

**가이드와 사용법은 문서 사이트에 있습니다: <https://blastbeng.github.io/krstream/>** — 빠른 시작,
설정, 애드온 설치와 [설치 프로그램](https://github.com/blastbeng/krstream/releases/latest/download/krstream-installer.zip), 자체 업데이트, 문제 해결, FAQ.

[![CI](https://github.com/blastbeng/krstream/actions/workflows/ci.yml/badge.svg)](https://github.com/blastbeng/krstream/actions/workflows/ci.yml)
[![Docs](https://github.com/blastbeng/krstream/actions/workflows/pages.yml/badge.svg)](https://blastbeng.github.io/krstream/)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)

한국 콘텐츠를 Kodi로 동적으로 공급하는 자체 호스팅 서비스입니다.

krstream은 직접 운영하는 Docker 호스트에서 돌리는 작은 백엔드와 얇은 Kodi 애드온으로 이루어집니다.
백엔드는 커뮤니티 제3자 소스에서 한국 드라마·예능·뉴스·영화를 주기적으로 가져와 코드로 파싱하고, 각
항목을 처음 본 시각과 함께 저장한 뒤 JSON API로 제공합니다. 애드온은 그 API만 호출하므로 화면에 보이는
것은 항상 마지막 폴링만큼 최신이며, 빌드 시점에 고정된 재생 목록이 아닙니다.

콘텐츠 이용에 대한 권리는 사용자에게 있습니다.

## 왜 필요한가

한국 콘텐츠를 다루는 Kodi 애드온은 대개 손으로 만든 재생 목록이 낡아버리거나, TV 박스에서 돌릴 수 없는
브라우저 자동화에 의존합니다. krstream은 어려운 부분(폴링, 파싱, 캐싱, 해석)을 감당할 수 있는
컨테이너에 두고, 애드온은 LibreELEC과 Android에서 파이썬 표준 라이브러리만으로 돌아갈
만큼 얇게 유지합니다.

## 아키텍처

```mermaid
flowchart LR
  subgraph src["제3자 소스 (실시간)"]
    S1["dotoritv<br/>서버 렌더링 HTML"]
    S5["nunoo<br/>서버 렌더링 HTML"]
    S2["Viki 공개 API"]
    S3["dramacool 커뮤니티"]
    S4["kiwidisk<br/>보류된 스텁"]
  end

  subgraph host["Docker 호스트 — 스택 하나"]
    P["폴링 루프<br/>10–15분마다"]
    DB[("SQLite<br/>series · items · first_seen_at")]
    API["HTTP API /v1<br/>FastAPI + 공유 토큰"]
    RS["클릭 시 해석<br/>짧은 TTL 캐시"]
    P --> DB
    DB --> API
    API --> RS
  end

  subgraph client["Kodi 21 Omega"]
    A["krstream 애드온<br/>얇은 클라이언트"]
  end

  S1 --> P
  S5 --> P
  S2 --> P
  S3 --> P
  S4 -.-> P
  A -->|"JSON, LAN 전용"| API
  RS -->|"mp4 / m3u8 + 헤더"| A
  A -->|"매니페스트 + 라이선스 URL"| DRM["inputstream.adaptive<br/>Widevine은 Kodi 안에서"]
```

- **컨테이너 하나, SQLite 파일 하나.** Redis도, 오브젝트 스토리지도, 웹 UI도 없습니다.
- **소스는 어댑터입니다.** 소스마다 모듈 하나, 런타임에 실시간 동작하며, 구조가 바뀐 소스는 낡은 수작업
  파일을 내놓지 않고 소리 내어 실패합니다.
- **새 항목 피드가 핵심입니다.** `/v1/new?since=`는 지난 방문 이후 소스가 공개한 항목을 최신순으로
  알려줍니다 — 우리 폴링이 우연히 눈치챈 시각이 아니라, 소스 자신의 표기입니다.
- **클릭 시 해석.** 재생 가능한 URL은 재생 버튼을 누를 때 만들어지며 빌드 시점에 고정되지 않습니다.
- **DRM은 Kodi에 남습니다.** 백엔드는 매니페스트와 라이선스 URL만 건넵니다.
- **직행으로 닿지 않는 레인도 재생됩니다.** 미디어 엣지가 이 네트워크를 거부하면, 경로 사다리가
  직행 → 운영자 프록시 → 마지막으로 성공한 경로 → 일정에 따라 발견·검증한 공개 프록시 풀 순으로
  걷습니다. 실패하는 프록시는 차단되고, TTL만큼 블랙리스트에 오르며, 증거가 있을 때만 삭제됩니다.
  [미디어 라우팅과 프록시 풀](https://blastbeng.github.io/krstream/ko/proxy-routing/) 참고.

## 스크린샷

![Kodi에서 한국 드라마 시리즈를 나열하는 krstream 애드온](docs/assets/kodi-series-ko.png)

## 빠른 시작

```sh
# Docker 호스트의 스택 디렉터리에서
git pull --ff-only
install -d -m 700 <secrets-dir>/krstream
install -m 600 /dev/null <secrets-dir>/krstream/krstream.env
# KRSTREAM_API_TOKEN, 필요하면 KRSTREAM_PORT를 채웁니다. 소스 주소는 런타임에 발견됩니다
KRSTREAM_ENV_FILE=<secrets-dir>/krstream/krstream.env ./scripts/deploy.sh
curl -s http://<host>:<port>/v1/health | python3 -m json.tool
```

`deploy.sh`는 스택 디렉터리가 git 체크아웃일 때 pull하고, 게시된 이미지를 당겨오고, 마이그레이션,
기동, `/v1/health` 대기, 첫 폴링이 행을 넣을 때까지 대기를 한 번에 수행합니다. 두 번 실행해도 같은
상태가 되고 중복이 생기지 않습니다. 실행하는 이미지는 파이프라인이 게시하는
`ghcr.io/blastbeng/krstream-backend`이고 떠 있는 태그는 `latest`입니다. 이 API를 쓰는 Kodi 애드온은 모든
[릴리스](https://github.com/blastbeng/krstream/releases)에 `krstream-installer.zip` 하나로 첨부됩니다.

- [빠른 시작](https://blastbeng.github.io/krstream/ko/quick-start/) · [애드온 설치](https://blastbeng.github.io/krstream/ko/install-addon/)
- [설정](https://blastbeng.github.io/krstream/ko/configuration/) · [아키텍처](https://blastbeng.github.io/krstream/ko/architecture/)
- [소스와 어댑터](https://blastbeng.github.io/krstream/ko/sources/) · [문제 해결](https://blastbeng.github.io/krstream/ko/troubleshooting/)
- [설치 프로그램으로 설치](https://github.com/blastbeng/krstream/releases/latest/download/krstream-installer.zip) — `krstream-installer.zip` 하나면 되고, 그 뒤 애드온은 Kodi가 시작될 때와 열 때마다 스스로 업데이트합니다
- [탐색 가능한 설치 디렉터리](https://blastbeng.github.io/krstream/repo/) — 같은 zip을 릴리스에서 복사해 둔 곳으로, Kodi의 *zip 파일로 설치*에서 쓸 수 있습니다. Kodi 저장소가 아니며 여기서 업데이트하지 않습니다
- 여기서 시작: [zip에서 애드온 설치](https://blastbeng.github.io/krstream/ko/tutorials-install-from-zip/), [애드온이 스스로 업데이트합니다](https://blastbeng.github.io/krstream/ko/self-update/), [한국어 제목 화면에 표시](https://blastbeng.github.io/krstream/ko/tutorials-korean-title-rendering/), [직접 재생이 실패할 때](https://blastbeng.github.io/krstream/ko/tutorials-when-direct-playback-fails/)

## 상태

릴리스마다 로드맵 한 단계씩 진행합니다. 아래 표는 `main`의 실제 상태입니다.

| 단계 | 범위 | 상태 |
| --- | --- | --- |
| 1 | dotoritv 스파이크, 근거 기록, 보고서 작성 | 완료 |
| 2 | 저장소 뼈대, CI, 문서 사이트, en/ko/it README와 체인지로그 | 완료 |
| 3 | 백엔드 코어: 어댑터 인터페이스, 데이터베이스, 코드로 재현한 페이지 위의 dotoritv 파서 | 완료 |
| 4 | 폴링 루프, `/v1` API, 토큰, 헬스, compose 파일, `deploy.sh` | 완료 |
| 5 | Kodi 애드온 뼈대: 설정, 메뉴, API에서 가져오는 실시간 목록 | 완료 |
| 6 | 재생: 직접 스트림 먼저, 다음 DRM 패스스루 | 완료 |
| 7 | 검색, 새 항목 피드 커서, 한국어·이탈리아어 문자열 | 0.5.0에 포함, 다듬기 예정 |
| 8 | Viki 탐색 어댑터: 탐색, 검색, 신작 | 완료 |
| 9 | nunoo 어댑터(nunoo 소스): 파서, 에피소드 목록, 검색; 재생은 차단으로 보고 — 엣지가 우리가 닿는 모든 라우트를 거부 | 완료 — v0.15.0 |
| 10 | dramacool 커뮤니티 어댑터: 탐색, 검색, 새 항목 피드, 실시간 소스 하나 | 완료 |
| 11 | kiwidisk 스텁: 인터페이스와 비활성 스텁 | 완료 |
| 12 | 문서 심화, 스크린샷, 문제 해결 | 완료 — v0.16.0 |

백엔드 컨테이너, compose 파일, 배포 스크립트, 애드온은 오늘 존재합니다. 위 스크린샷은 Kodi 21 기기에서
찍은 우리 UI이며, 제3자 사이트나 앱의 화면 캡처는 게시하지 않습니다.

## 소스

| 어댑터 | 제공 | 상태 |
| --- | --- | --- |
| `dotoritv` | 카테고리, 시리즈, 에피소드, 검색, 새 항목 피드, 당일 업로드 | 4단계부터 라이브: 폴링, 저장, 새 항목 피드, 해석 |
| `nunoo` | 카테고리, 시리즈, 에피소드, 검색, 새 항목 피드; 검색 실시간 응답; 일 단위 타임스탬프 | 9단계부터 라이브: 폴링, 저장, 새 항목 피드, 검색, 해석 |
| `viki` | 탐색, 검색, 신작만 — 재생은 박스의 커뮤니티 애드온이 담당 | 8단계부터 라이브 |
| `dramacool` | 해외 호스팅 한국 콘텐츠 커뮤니티 소스: 탐색, 검색, 새 항목 피드 | 10단계부터 라이브 |
| `kiwidisk` | 인터페이스와 비활성 스텁, 유료 등급이라 미구현 | 보류 스텁(11단계): 등록됨, 비활성으로 시작, 네트워크 없음 |

[dotoritv 소스 스파이크 보고서](docs/ko/spike-dotoritv.md)와 [nunoo 소스 스파이크
보고서](docs/ko/spike-nunoo.md)에는 각 소스의 요청 체인이 근거와 함께 정리되어 있습니다. 미디어
URL은 서버가 렌더링하고 로그인은 관여하지 않으며, 스트림 호스트는 우리 네트워크의 직접 재생을
거부합니다. 그래서 재생은 미디어 프록시를 통과합니다. [프로바이더 리서치
로그](docs/ko/providers.md)에는 검토한 모든 후보와 판정이 기록됩니다.

## 저장소 구조

| 경로 | 내용 |
| --- | --- |
| `backend/` | FastAPI 서비스, 어댑터, 폴링 루프, 데이터베이스, 테스트 |
| `addon/` | Kodi 애드온, CI가 zip으로 패키징 |
| `scripts/` | 배포, 릴리스, 저장소 위생 스크립트 |
| `docs/` | 영어·한국어·이탈리아어 문서 사이트 |

## 기여

[CONTRIBUTING.md](CONTRIBUTING.md)를 먼저 읽어 주세요. 중요한 규칙: 커밋되는 어떤 파일에도 비밀, LAN
주소, 호스트 이름, 개인 경로를 넣지 않습니다. 캡처한 페이지도 저장소에 넣지 않습니다 — 테스트 입력은
코드(`backend/tests/pages.py`)로 만들고, 기여물은 MIT로.

## 이 프로젝트 후원

krstream은 여가 시간 프로젝트입니다: 광고도, 텔레메트리도, 유료 요금제도 없습니다. 사용할 만한
가치가 있었다면, 일회성 후원금이 다음 수정에 드는 시간을 감당합니다.

[![GitHub 스폰서](https://img.shields.io/badge/GitHub-Sponsor-ea4aaa?logo=githubsponsors&logoColor=white)](https://github.com/sponsors/blastbeng)
[![PayPal 후원](https://img.shields.io/badge/PayPal-Donate-00457C?logo=paypal&logoColor=white)](https://www.paypal.com/donate/?hosted_button_id=W8JMMLVY3G62C)

## 라이선스

자체 코드는 MIT입니다([LICENSE](LICENSE)). 제3자 카탈로그, 미디어, 로고, 상표를 포함하거나 핫링크하지
않습니다. 콘텐츠 이용에 대한 권리는 사용자에게 있습니다.

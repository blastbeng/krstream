# krstream

Language: [English](../en/index.md) · [한국어](index.md) · [Italiano](../it/index.md)

한국 콘텐츠를 Kodi로 동적으로 공급하는 자체 호스팅 서비스입니다.

krstream은 직접 운영하는 Docker 호스트에서 돌리는 작은 백엔드와 얇은 Kodi 애드온으로 이루어집니다.
백엔드는 커뮤니티 제3자 소스에서 한국 드라마·예능·뉴스·영화 목록을 주기적으로 가져와 코드로
파싱하고, 각 항목을 처음 본 시각과 함께 저장한 뒤 JSON API로 제공합니다. 애드온은 그 API만
호출하므로, 화면에 보이는 콘텐츠는 항상 마지막 폴링 시점만큼 최신이며 빌드 시점에 고정된 재생
목록이 아닙니다.

콘텐츠 이용에 대한 권리는 사용자에게 있습니다.

## 왜 필요한가

한국 콘텐츠를 다루는 Kodi 애드온은 대개 손으로 만든 재생 목록이 낡아버리거나, TV 박스에서는 돌릴 수
없는 브라우저 자동화에 의존합니다. krstream은 어려운 부분을 감당할 수 있는 기계, 즉 폴링·파싱·캐싱·
해석을 담당하는 컨테이너에 두고, 애드온은 LibreELEC과 Android에서 파이썬 표준 라이브러리와
표준 라이브러리만으로 돌아갈 만큼 얇게 유지합니다.

## 구성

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
    API["HTTP API /v1<br/>FastAPI + 계정"]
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

컨테이너 하나, SQLite 파일 하나. Redis도, 오브젝트 스토리지도, 웹 UI도 없습니다. 애드온은 별도의
얇은 클라이언트이며, 백엔드가 Kodi로 콘텐츠를 밀어 넣을 수는 없습니다.

## 구성 요소

| 요소 | 역할 |
| --- | --- |
| 소스 어댑터 | 소스마다 모듈 하나: dotoritv, nunoo, viki가 런타임에 실시간 동작하며(viki는 제공자의 공개 웹 클라이언트에서 클라이언트 식별자를 읽으므로 비밀값이 필요 없음), dramacool 커뮤니티 레인과 kiwidisk 스텁은 보류 상태입니다 |
| 폴링 루프 | APScheduler, 어댑터당 10–15분, 조건부 GET, 적극적 캐시, 단일 실행 보장, 지수 백오프, 호스트별 서킷 브레이커 |
| 저장소 | SQLite: `series`, `items`(`first_seen_at` 포함), `adapters` 레지스트리. 마이그레이션은 추가만 |
| HTTP API | `/v1/health`, `/v1/sources`, `/v1/categories`, `/v1/series`, `/v1/series/{id}/episodes`, `/v1/news?limit=&offset=`, `/v1/new?since=`, `/v1/search?q=`, `POST /v1/resolve`, `/v1/stats`. API 키 또는 HTTP Basic, 그리고 계정용 작은 `/web` 인터페이스. |
| 리졸버 | 클릭 시 호출: 지금 재생 가능한 URL, 또는 DRM이면 매니페스트와 라이선스 URL. 빌드 시점에 고정된 URL은 없음 |
| Kodi 애드온 | 메뉴: 마지막 방문 이후 새 항목, 카테고리, 시리즈, 검색, 소스. 직접 스트림은 자체 재생, DRM은 `inputstream.adaptive`에 위임 |

## 상태

krstream은 릴리스마다 로드맵 한 단계씩 진행합니다. 아래 표는 `main`의 실제 상태입니다.

| 단계 | 범위 | 상태 |
| --- | --- | --- |
| 1 | dotoritv 스파이크, 보고서 작성, 근거 기록 | 완료 — [보고서](spike-dotoritv.md) |
| 2 | 저장소 뼈대, CI, 문서 사이트, 영어·한국어·이탈리아어 README와 체인지로그 | 완료 |
| 3 | 백엔드 코어: 어댑터 인터페이스, 데이터베이스, 코드 페이지로 테스트한 dotoritv 파서 | 완료 |
| 4 | 폴링 루프, `/v1` API, 토큰, 헬스, compose 파일, `deploy.sh` | 완료 |
| 5 | Kodi 애드온 뼈대: 설정, 메뉴, API에서 가져오는 실시간 목록 | 완료 |
| 6 | 재생: 직접 스트림 먼저, 다음 DRM 패스스루 | 완료 |
| 7 | 검색, 새 항목 피드 커서, 한국어·이탈리아어 문자열 | 0.5.0에 포함, 다듬기 예정 |
| 8 | Viki 탐색 어댑터: 탐색, 검색, 신작 | 완료 |
| 9 | nunoo 어댑터(nunoo 소스): 파서, 에피소드 목록, 검색; 재생은 차단으로 보고 — 엣지가 우리가 닿는 모든 라우트를 거부 | 완료 — v0.15.0, [보고서](spike-nunoo.md) |
| 10 | dramacool 커뮤니티 어댑터: 탐색, 검색, 새 항목 피드, 실시간 소스 하나 | 완료 |
| 11 | kiwidisk 스텁: 인터페이스와 비활성 스텁 | 완료 |
| 12 | 문서 심화, 스크린샷, 문제 해결 | 완료 — v0.16.0 |
| 13 | 미디어 라우터: 발견된 프록시 풀, 호스트별 대체 경로, 차단, TTL 블랙리스트, 증거 기반 삭제 | 완료 |
| 14 | 소스별 실시간 카테고리, 네 개의 문 내비게이션(뉴스 · 채널 · 검색 · 설정)과 통합/제공자별 뷰, 제공자 선택 대화상자 | 완료 — v0.22.0, [메뉴](navigation.md) |

백엔드 이미지, compose 스택, `scripts/deploy.sh`는 4단계부터 있으며 실제 Docker 호스트에서 검증합니다.
이번 릴리스부터 스택이 실행하는 이미지는 파이프라인이 게시하는 것입니다: 릴리스는 같은 빌드에서
버전 태그와 `latest`를 게시하고, 스택은 워크스테이션에서 빌드한 것이 아니라 게시된 `latest`를
실행합니다.
5단계부터 애드온은 릴리스 zip으로 Kodi 21에 설치되어 카테고리, 시리즈, 에피소드, 검색 결과, 새 항목
피드를 실시간 API에서 가져옵니다. 6단계부터 목록에서 클릭하면 즉시 해석되어 플레이어로 넘깁니다: 직접
스트림은 소스가 요구한 조건과 함께, DRM 스트림은 `inputstream.adaptive`로, 소스가 나열한 자막은 있는
그대로 첨부합니다. 8단계부터 Viki 레인도 라이브입니다: 탐색 레인 네 개, 한국어를 받는 검색, 새 항목
피드까지 전부 그 공개 API가 답하고, 재생은 의도적으로 박스의 커뮤니티 애드온에 맡깁니다. 이 사이트에서
아직 만들지 않은 것은 동작한다고 쓰지 않고 "예정"으로 표시합니다.

![Kodi에서 한국 드라마 시리즈를 나열하는 krstream 애드온](../assets/kodi-series-ko.png)

## 시작하기

- [빠른 시작](quick-start.md) — 무엇을 실행하고 스택이 어떻게 배치되는지.
- [Kodi 애드온 설치](install-addon.md) — zip으로 설치한 뒤 백엔드를 지정합니다.
- [Kodi 메뉴](navigation.md) — 네 개의 문, 소스별 뷰, 그리고 고른 소스에서 재생되는 방식.
- [설정](configuration.md) — 환경 변수와 애드온 설정 전체.
- [아키텍처](architecture.md) — 구성 요소, 데이터 흐름, 예의 규칙.
- [소스와 어댑터](sources.md) — 각 어댑터가 제공하는 것과 제공하지 않는 것.
- [문제 해결](troubleshooting.md), [자주 묻는 질문](faq.md) — 무언가 초록색이 아닐 때.

## 프로젝트 문서

- [README](https://github.com/blastbeng/krstream/blob/main/README.ko.md) ·
  [English](https://github.com/blastbeng/krstream#readme) ·
  [Italiano](https://github.com/blastbeng/krstream/blob/main/README.it.md)
- [CHANGELOG](https://github.com/blastbeng/krstream/blob/main/CHANGELOG.md)
- [기여하기](contributing.md)
- [라이선스](license.md) — 자체 코드는 MIT.

## 이 프로젝트 후원

krstream은 여가 시간 프로젝트입니다: 광고도, 텔레메트리도, 유료 요금제도 없습니다. 사용할 만한
가치가 있었다면, 일회성 후원금이 다음 수정에 드는 시간을 감당합니다.

[![GitHub 스폰서](https://img.shields.io/badge/GitHub-Sponsor-ea4aaa?logo=githubsponsors&logoColor=white)](https://github.com/sponsors/blastbeng)
[![PayPal 후원](https://img.shields.io/badge/PayPal-Donate-00457C?logo=paypal&logoColor=white)](https://www.paypal.com/donate/?hosted_button_id=W8JMMLVY3G62C)

# krstream

Language: [English](../en/index.md) · [한국어](index.md) · [Italiano](../it/index.md)

한국 콘텐츠를 Kodi 안으로 동적으로 공급하는 셀프 호스트 서비스.

krstream은 직접 운영하는 Docker 호스트 위의 작은 백엔드와 얇은 Kodi 애드온입니다. 백엔드는
커뮤니티 제3자 소스를 폴링해 한국 드라마, 예능, 뉴스, 영화를 가져오고, 살아 있는 응답을 코드로
파싱하며, 모든 항목을 처음 본 시각과 함께 저장하고 JSON API로 제공합니다. 애드온은 그 API만
호출하므로, 보여 주는 내용은 항상 마지막 폴링만큼 새롭습니다 — 빌드 시점에 얼어붙은 재생 목록이
아닙니다.

또한 릴레이입니다: 스트림이 소스에서 우리 네트워크로 닿지 못하면 백엔드가 경로를 만들어 냅니다 —
증명된 서드파티 프록시를 통해서, 자기 컨테이너 안에서 실행하는 VPN 클라이언트를 통해서, 또는 자기
주소를 통해서. 미디어는 메모리를 지나며 잊히고, 아무것도 저장되지 않습니다.

사용자는 자신이 접근하는 콘텐츠에 대한 권리에 책임이 있습니다.

![아키텍처: 라이브 제3자 소스, 색인과 릴레이를 맡는 하나의 백엔드, 얇은 Kodi 클라이언트](../assets/architecture.svg)

## 왜 존재하는가

한국 콘텐츠를 위한 대부분의 Kodi 애드온은 썩어 가는 수작업 재생 목록이거나, TV 박스에서 돌 수 없는
브라우저 자동화 스택입니다. krstream은 어려운 부분을 할 수 있는 기계 — 폴링하고, 파싱하고, 저장하고,
해석하는 컨테이너 — 에 두고, 애드온은 Python 표준 라이브러리만으로 LibreELEC과 Android에서 돌 만큼
얇게 유지합니다.

## 무엇이 들어 있는가

| 구성 | 하는 일 |
| --- | --- |
| 소스 어댑터 | 소스마다 모듈 하나. `dotoritv`과 `nuunuu`가 런타임에 살아 있는 두 주요 소스이고(메뉴에 보이는 것은 계열 이름이며, 오늘 응답하는 프런트는 파인더의 런타임 데이터입니다), `dramacool`은 라이브 WordPress 카테고리, 목록, 검색, 줄거리, 포스터 URL과 소스의 플레이어 체인을 가진 커뮤니티 카탈로그 레인으로 활성화되어 있으며, `viki`는 둘러보기·검색·새 릴리스에 활성화되어 있고, `kiwidisk`는 라이브 카탈로그 인덱서로 활성화되어 소스의 줄거리와 포스터 URL을 나르면서 로그인한 유료 세션의 재생 차단을 정직하게 보고합니다. 소스의 프론트 도메인은 런타임에 발견되고 결코 설정되지 않습니다. |
| 폴링 루프 | APScheduler, 어댑터별 10–15분, 조건부 GET, 적극적 캐시, single-flight, 지수 백오프, 호스트별 서킷 브레이커. |
| 저장 | SQLite: `series`, `items`(`first_seen_at`, `description`, `poster_url` 포함), `categories`, `adapters`, `endpoints`, 프록시와 호스트별 경로 기억. 추가형 마이그레이션만. |
| HTTP API | `/v1/health`, `/v1/sources`, `/v1/categories`, `/v1/series`, `/v1/series/{id}/episodes`, `/v1/news`, `/v1/new`, `/v1/search`, `/v1/stats`, `POST /v1/resolve`, `POST /v1/playback/failed`, 그리고 미디어 표면 `/v1/relay/{token}`. API 키는 모든 경로에서 작동하고, 사용자 이름과 비밀번호는 LAN/VPN에서만, `/web`은 결코 공개되지 않습니다. |
| 리졸버 | 클릭 시 호출: 재생 방법의 순서 있는 목록을 돌려주며 각각 검증됩니다 — 직접, 릴레이, 풀을 통한 릴레이, 컨테이너 내 VPN을 통한 릴레이. 빌드 시점에 구워진 URL은 결코 아닙니다. |
| Kodi 애드온 | 네 개의 문: 새 소식 · 채널 · 검색 · 설정. 채널은 각 소스의 라이브 섹션을 집계 및 제공자별로 탐색하고, 여러 소스가 찾은 제목은 어디서 재생할지 묻습니다. 직접 URL과 릴레이 URL을 같은 방식으로 재생하고, 팝업 없이 다음 메서드로 폴백합니다. |

## 클릭이 재생되는 방식

`POST /v1/resolve`는 단일 URL이 아니라 목록으로 답합니다. 애드온은 첫 메서드를 재생하고, 플레이어
아래에서 죽으면 `POST /v1/playback/failed`를 호출해 다음을 재생합니다. 직접 경로가 아닌 모든 경로는
백엔드가 가져오는 릴레이 하위 경로이므로, 애드온은 프록시도 VPN도 실행하지 않습니다. 오직 완전히
소진된 사다리만 시도 추적과 함께 "경로 없음"을 보고합니다.

메서드 형태와 격리 규칙은 [미디어 라우팅과 프록시 풀](proxy-routing.md)에서 읽으십시오.

## 상태

이 표는 `main`의 정직한 상태이며 미래 릴리스에 대한 약속이 아닙니다.

| 영역 | 상태 |
| --- | --- |
| 백엔드, 폴링 루프, `/v1` API, SQLite, 마이그레이션 | 작동 |
| `dotoritv` — 첫 주요 소스 | 라이브: 카테고리, 시리즈, 에피소드, 검색, 새 소식, 설명 + 포스터 URL, 사다리를 통한 resolve |
| `nuunuu` — 둘째 주요 소스 | 라이브: 같은 표면, 프론트는 런타임에 발견 |
| 릴레이, 전 세계 프록시 풀, 컨테이너 내 VPN | 갖춤: 능력 토큰과 상한, 풀 순위와 블랙리스트, `NET_ADMIN`과 `/dev/net/tun` 뒤의 WireGuard/OpenVPN 단 |
| Kodi 애드온, 설치 프로그램, 자체 업데이트 | 작동: `/v1/sources` 기반 메뉴, 메타데이터 렌더링, 자동 폴백, CI zip 하나 |
| `viki` | 둘러보기, 검색, 새 릴리스에 활성화; 스트림이 보호되어 있고(HLS는 FairPlay, DASH는 PlayReady와 Widevine) 라이선스는 제공자 자체 앱 클라이언트에만 발급되므로, 보호된 항목은 설계된 "둘러보기 전용" 메시지로 응답 |
| `dramacool` | 활성 라이브 커뮤니티 카탈로그 레인: 카테고리, 목록, 검색, 줄거리와 포스터 URL, 그리고 클릭 시 소스의 Referer와 함께 해석되는 플레이어 체인 |
| `kiwidisk` | 활성 라이브 카탈로그 인덱서: 라이브 소스의 카테고리, 탐색, 검색, 줄거리와 포스터 URL; 재생은 소스의 로그인한 유료 세션에 제한되어 `resolve`가 차단 이유를 밝히며 501로 답합니다(계정 자격 증명은 있다면 호스트 비밀에만 있음) |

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

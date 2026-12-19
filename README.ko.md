# krstream

[English](README.md) · 한국어 · [Italiano](README.it.md)

**가이드와 자습서는 문서 사이트에 있습니다: <https://blastbeng.github.io/krstream/>** — 빠른 시작,
설정, [설치 프로그램](https://github.com/blastbeng/krstream/releases/latest/download/krstream-installer.zip)으로
애드온 설치, 자체 업데이트, 문제 해결, 자주 묻는 질문.

[![CI](https://github.com/blastbeng/krstream/actions/workflows/ci.yml/badge.svg)](https://github.com/blastbeng/krstream/actions/workflows/ci.yml)
[![Docs](https://github.com/blastbeng/krstream/actions/workflows/pages.yml/badge.svg)](https://blastbeng.github.io/krstream/)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)

한국 콘텐츠를 Kodi 안으로 동적으로 공급하는 셀프 호스트 서비스.

krstream은 직접 운영하는 Docker 호스트 위의 작은 백엔드와 얇은 Kodi 애드온입니다. 백엔드는
커뮤니티 제3자 소스를 폴링해 한국 드라마, 예능, 뉴스, 영화를 가져오고, 살아 있는 응답을 코드로
파싱하며, 모든 항목을 처음 본 시각과 함께 저장하고 JSON API로 제공합니다. 애드온은 그 API만
호출하므로, 둘러보는 내용은 항상 마지막 폴링만큼 새롭습니다 — 빌드 시점에 얼어붙은 재생 목록이
아닙니다.

또한 **릴레이**입니다: 스트림이 소스에서 우리 네트워크로 닿지 못하면 백엔드가 경로를 만들어
냅니다 — 증명된 서드파티 프록시를 통해서, 자기 컨테이너 안에서 실행하는 VPN 클라이언트를 통해서,
또는 자기 주소를 통해서. 미디어는 메모리를 지나며 잊히고, 아무것도 저장되지 않습니다.

사용자는 자신이 접근하는 콘텐츠에 대한 권리에 책임이 있습니다.

![아키텍처: 라이브 제3자 소스, 색인과 릴레이를 맡는 하나의 백엔드, 얇은 Kodi 클라이언트](docs/assets/architecture.svg)

## 하는 일

- **라이브, 샘플 아님.** 각 어댑터는 10–15분 예산으로 소스를 폴링하고, 받은 페이지를 파싱하며,
  결과를 upsert합니다. 형태가 바뀐 소스는 크게 실패합니다; 캡처한 페이지가 답으로 나가는 일은
  없습니다.
- **카테고리는 소스의 것입니다.** 섹션 목록을 매 폴링마다 읽어 SQLite에 다시 쓰므로, 소스가
  추가·개명·삭제한 카테고리는 다음 갱신에 코드 변경 없이 따라옵니다.
- **메타데이터도 소스의 것입니다.** 모든 항목은 소스가 게시한 줄거리와 포스터의 절대 URL을
  담습니다. 지어낸 텍스트도, 대체 이미지도 없습니다; 소스에 이미지가 없으면 포스터는 `null`이고
  클라이언트가 자기 아이콘을 그립니다.
- **클릭 시점의 경로.** `/v1/resolve`는 이미 확인된 재생 방법의 순서 있는 목록을 돌려줍니다.
  애드온은 첫 번째를 재생하고 실패하면 다음을 요청합니다 — 직접, 릴레이, 프록시 또는 VPN.
- **DRM은 Kodi에 남습니다.** 백엔드는 매니페스트, 라이선스 URL, keysystem을 건네고
  `inputstream.adaptive`가 복호화합니다. DRM과 비DRM은 같은 경로와 같은 사다리를 씁니다.
- **아무것도 저장하지 않습니다.** 카탈로그용 SQLite 파일 하나, 컨테이너 하나, Redis 없음,
  오브젝트 스토리지 없음, 미디어 파일 없음, 이미지 캐시와 이미지 엔드포인트 없음.

## 아키텍처

프로세스는 둘, 계약은 하나입니다.

- 폴링하고, 파싱하고, 저장하고, 해석하는 **백엔드 컨테이너** (FastAPI + APScheduler + SQLite)
- HTTP로만 대화하는 **얇은 Kodi 애드온** — Python 표준 라이브러리만, 파서 없음, 프록시 없음,
  VPN 없음, 로컬 데이터베이스 없음

백엔드는 Kodi로 무엇도 밀어 넣을 수 없습니다. 애드온은 `GET /v1/sources`가 보고하는 것만
나열하므로, 새로 활성화된 소스는 클라이언트 릴리스 없이 실제 이름으로 나타납니다.

- **어댑터는 모듈 하나씩.** `dotoritv`과 `nuunuu`가 두 주요 소스입니다. 메뉴에 보이는 계열
  이름이고, 파인더가 해석한 프런트 주소가 그 옆에 붙습니다. `dramacool`,
  `viki`, `kiwidisk`가 각자의 단계에서 다섯 소스 집합을 완성합니다. 소스의 프론트 도메인은
  회전하므로 **URL 파인더**가 런타임에 찾아 출처와 TTL과 함께 기록합니다 — 어떤 호스트명도
  설정이 아닙니다.
- **resolve는 사다리입니다.** 먼저 직접, 그다음 스트림이 필요로 하는 메타데이터를 붙인 직접,
  그다음 우리 주소에서의 릴레이, 그다음 전 세계 프록시 풀, 그다음 컨테이너 내 VPN, 그다음 대체
  전송 수단이나 다른 활성 소스의 같은 제목.
- **프록시 풀은 전 세계적이고 경험적입니다.** 후보는 공개 목록에서 발견되고, 우리 콘텐츠로
  호스트별 검증을 거치고, 바로 그 호스트에서 통했던 기록과 그 프록시를 통해 측정한 지속
  처리량으로 순위가 매겨지며, TTL 블랙리스트와 증거에 따른 제거를 거칩니다 — 추측한 지리로
  고르지 않습니다.
- **VPN은 우리만의 것입니다.** WireGuard와 OpenVPN 클라이언트가 백엔드 이미지 안에 살고,
  터널은 사설 정책 라우팅 컨텍스트에서 돌며, 릴레이의 업스트림 소켓만 그것을 쓰고, 터널이
  끊기면 우리 주소로 누출되는 대신 스트림을 중단합니다. 호스트의 인터페이스, 라우트, 리졸버는
  건드리지 않습니다.
- **접근은 우리 코드가 강제합니다.** API 키는 모든 경로에서 클라이언트를 인증합니다; 사용자
  이름과 비밀번호는 직접 연결된 사설 또는 루프백 피어에서만 받습니다. 공개 진입점으로 들어온
  `/web` 경로는 프록시 규칙이 아니라 `404`로 답합니다. 실패한 검사가 저장된 설정을 지우는 일은
  없습니다.
- **CI가 유일한 산출물을 만듭니다.** 백엔드 이미지와 단일 `krstream-installer.zip`은 GitHub
  Actions가 만들고, zip은 릴리스에 게시되며 Pages [`/repo/`](https://blastbeng.github.io/krstream/repo/)
  디렉터리에 같은 바이트로 미러링됩니다. Kodi 저장소 인덱스는 없고 애드온이 스스로 업데이트합니다.

모듈 지도와 데이터베이스 스키마는 [아키텍처](https://blastbeng.github.io/krstream/ko/architecture/)를
읽으십시오.

## 미디어 라우팅과 출구 사다리

![출구 사다리: 직접, 메타데이터를 붙인 직접, 릴레이, 풀을 통한 릴레이, 컨테이너 내 VPN을 통한 릴레이, 그다음 대안](docs/assets/egress-ladder.svg)

미디어 호스트가 이 네트워크를 아예 거부할 수 있습니다. 그것은 사다리의 입력이지 판결이 아닙니다:
엔진은 DRM과 비DRM 모두에서 스트림이 재생될 때까지 계속 올라갑니다. 클라이언트는 언제나 단순한
URL만 받습니다 — 소스 자신의 주소, 또는 백엔드가 선택한 출구로 가져오는 짧은 수명의 릴레이
능력(`/v1/relay/{token}`). 첫 방법이 플레이어 아래에서 죽으면 애드온이
`POST /v1/playback/failed`를 호출해 팝업 없이 다음을 재생합니다. 오직 완전히 소진된 사다리만
시도 추적과 함께 "경로 없음"을 보고합니다.

메서드 형태, 릴레이의 보장, VPN 격리는
[미디어 라우팅과 프록시 풀](https://blastbeng.github.io/krstream/ko/proxy-routing/)에서 읽으십시오.

## 배포

![하나의 CI 빌드가 같은 설치 프로그램을 릴리스와 Pages에 게시하고, 한 번 설치한 뒤에는 애드온이 스스로 업데이트합니다](docs/assets/distribution.svg)

- Kodi 산출물은 하나, `krstream-installer.zip`. CI가 만들어 같은 실행에서 두 번 게시합니다:
  [최신 릴리스](https://github.com/blastbeng/krstream/releases/latest)의 자산과
  <https://blastbeng.github.io/krstream/repo/krstream-installer.zip>의 단순 파일, 그리고 그
  `.sha256`. 같은 바이트이며 어느 쪽이든 Kodi의 *zip 파일에서 설치*로 들어갑니다.
- 설치 프로그램은 애드온을 한 번 배치하고 다시는 설치하지 않습니다. 그 뒤 애드온은 Kodi 시작과
  애드온 시작 때 스스로 업데이트합니다: 게시된 zip을 검증하고 자기 페이로드만 교체합니다. 어떤
  저장소도 구독하지 않으며 Kodi 애드온 관리자는 업데이트 경로가 아닙니다.
- 백엔드는 CI 이미지만 실행합니다: `ghcr.io/blastbeng/krstream-backend:latest`, `scripts/deploy.sh`가
  가져옵니다. 박스는 절대 빌드하지 않습니다.

## 스크린샷

![Kodi에서 한국 드라마 시리즈를 나열하는 krstream 애드온](docs/assets/kodi-series-ko.png)

Kodi 21 박스에서 우리 애드온의 모습입니다. 제3자 사이트나 앱의 캡처는 게시하지 않습니다.

## 빠른 시작

```sh
# Docker 호스트에서, 스택 디렉터리 안
git pull --ff-only
install -d -m 700 <secrets-dir>/krstream
install -m 600 .env.example <secrets-dir>/krstream/krstream.env
# 편집: KRSTREAM_ADMIN_PASSWORD를 바꾸고 KRSTREAM_PORT 등을 조정
KRSTREAM_ENV_FILE=<secrets-dir>/krstream/krstream.env ./scripts/deploy.sh
curl -s http://<host>:<port>/v1/health | python3 -m json.tool
```

`deploy.sh`는 게시된 이미지를 가져와 마이그레이션을 적용하고, 스택을 시작하고, `/v1/health`와
첫 폴링이 행을 남길 때까지 기다립니다. 두 번 실행해도 같은 상태이고 중복을 만들지 않습니다.

그다음 zip에서 애드온을 설치하고 한 번 열어 `http://<host>:<port>`를 가리키게 하십시오. 첫 실행
마법사가 언어, 백엔드 주소, 그리고 선택적으로 API 키 또는 LAN 전용 사용자 이름과 비밀번호를
묻습니다.

- [빠른 시작](https://blastbeng.github.io/krstream/ko/quick-start/) · [Kodi 애드온 설치](https://blastbeng.github.io/krstream/ko/install-addon/)
- [설정](https://blastbeng.github.io/krstream/ko/configuration/) · [아키텍처](https://blastbeng.github.io/krstream/ko/architecture/)
- [소스와 어댑터](https://blastbeng.github.io/krstream/ko/sources/) · [문제 해결](https://blastbeng.github.io/krstream/ko/troubleshooting/)
- [설치 프로그램으로 설치](https://github.com/blastbeng/krstream/releases/latest/download/krstream-installer.zip) — `krstream-installer.zip` 하나; 그 뒤 애드온이 스스로 업데이트합니다
- [탐색 가능한 설치 프로그램 디렉터리](https://blastbeng.github.io/krstream/repo/) — 릴리스에서 미러링한 같은 zip; Kodi 저장소가 아닙니다
- 자습서: [zip에서 설치](https://blastbeng.github.io/krstream/ko/tutorials-install-from-zip/), [애드온이 스스로 업데이트](https://blastbeng.github.io/krstream/ko/self-update/), [한국어 제목 화면에 표시](https://blastbeng.github.io/krstream/ko/tutorials-korean-title-rendering/), [직접 재생이 실패할 때](https://blastbeng.github.io/krstream/ko/tutorials-when-direct-playback-fails/)

## `main`의 상태

이 표는 저장소의 정직한 상태이며 미래 릴리스에 대한 약속이 아닙니다.

| 영역 | 상태 |
| --- | --- |
| 백엔드, 폴링 루프, `/v1` API, SQLite, 마이그레이션 | 작동 |
| `dotoritv` — 첫 주요 소스 | 라이브: 카테고리, 시리즈, 에피소드, 검색, 새 소식, 설명 + 포스터 URL, 사다리를 통한 resolve |
| `nuunuu` — 둘째 주요 소스 | 라이브: 같은 표면, 프론트는 런타임에 발견 |
| 릴레이, 전 세계 프록시 풀, 컨테이너 내 VPN | 갖추고 단위 테스트됨: 능력 토큰과 상한이 있는 `/v1/relay/{token}`, 풀 순위와 블랙리스트, `NET_ADMIN`과 `/dev/net/tun` 뒤의 WireGuard/OpenVPN 단. 다음 세션의 테스트 박스 통과가 릴레이·풀·VPN 단을 끝에서 끝까지 증명합니다 |
| Kodi 애드온, 설치 프로그램, 자체 업데이트 | 작동: `/v1/sources` 기반 메뉴, 메타데이터 렌더링, 자동 폴백, CI zip 하나 |
| `viki` | 둘러보기, 검색, 새 릴리스에 활성화; 스트림이 보호되어 있고(HLS는 FairPlay, DASH는 PlayReady와 Widevine) 라이선스는 제공자 자체 앱 클라이언트에만 발급되므로, 보호된 항목은 설계된 "둘러보기 전용" 메시지로 응답 |
| `dramacool` | 활성 라이브 커뮤니티 카탈로그 레인: 라이브 WordPress 카테고리, 목록, 검색, 줄거리와 포스터 URL, 그리고 클릭 시 소스의 Referer와 함께 해석되는 플레이어 체인 |
| `kiwidisk` | 활성 라이브 카탈로그 인덱서: 카테고리, 탐색, 검색, 소스의 줄거리와 포스터 URL; 재생은 소스의 로그인한 유료 세션에 제한되어 `resolve`가 막는 이유를 밝히며 501로 답합니다(운영자 계정이 있다면 호스트 비밀에만 있음) |

[dotoritv 스파이크 보고서](docs/ko/spike-dotoritv.md)와 [nuunuu 스파이크 보고서](docs/ko/spike-nunoo.md)가
각 주요 소스의 요청 체인을 근거와 함께 기록합니다. [프로바이더 로그](docs/ko/providers.md)는 확인한
모든 후보와 판정을 남깁니다.

## 저장소 구조

| 경로 | 내용 |
| --- | --- |
| `backend/` | FastAPI 서비스, 어댑터, 폴링 루프, 디스커버리, 출구 엔진, 데이터베이스, 테스트 |
| `addon/` | Kodi 애드온과 설치 프로그램, CI가 zip으로 패키징 |
| `scripts/` | 배포, 릴리스, 저장소 위생 스크립트 |
| `docs/` | 영어, 한국어, 이탈리아어 문서 사이트 |

## 기여

먼저 [CONTRIBUTING.md](CONTRIBUTING.md)를 읽으십시오. 중요한 규칙: 어떤 커밋 파일에도 비밀,
LAN 주소, 우리 호스트명, 개인 경로가 없어야 합니다; 트리에 캡처한 페이지도 없습니다 — 테스트는
입력을 코드로 만듭니다; 기여는 MIT 아래입니다.

## 이 프로젝트 후원

krstream은 여가 시간에 만드는 프로젝트입니다: 광고 없음, 텔레메트리 없음, 유료 등급 없음. 당신의
설정에 자리를 얻었다면, 일회성 후원이 다음 수정 뒤의 시간을 갚습니다.

[![GitHub에서 후원](https://img.shields.io/badge/GitHub-Sponsor-ea4aaa?logo=githubsponsors&logoColor=white)](https://github.com/sponsors/blastbeng)
[![PayPal로 후원](https://img.shields.io/badge/PayPal-Donate-00457C?logo=paypal&logoColor=white)](https://www.paypal.com/donate/?hosted_button_id=W8JMMLVY3G62C)

## 라이선스

우리 코드는 MIT, [LICENSE](LICENSE)를 보십시오. 제3자 카탈로그, 미디어, 로고, 상표는 포함하거나
핫링크하지 않습니다. 사용자는 자신이 접근하는 콘텐츠에 대한 권리에 책임이 있습니다.

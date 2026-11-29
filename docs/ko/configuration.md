# 설정

Language: [English](../en/configuration.md) · [한국어](configuration.md) · [Italiano](../it/configuration.md)

설정 지점은 두 곳입니다. 백엔드는 호스트의 비밀 파일에 있는 환경 변수, 애드온은 Kodi 설정입니다.
그 외에 고칠 것은 없고, 어떤 설정 값도 저장소에 커밋되지 않습니다.

## 백엔드 환경 변수

compose가 호스트의 비밀 디렉터리에서 읽습니다. 예: `<secrets-dir>/krstream/krstream.env`, 권한 600.
[`.env.example`](https://github.com/blastbeng/krstream/blob/main/.env.example)에 자리표시자와 함께
모든 키가 나열되어 있습니다.

| 변수 | 기본값 | 설명 |
| --- | --- | --- |
| `KRSTREAM_API_TOKEN` | — (필수) | 모든 `/v1` 호출이 `Authorization: Bearer <token>`으로 제시해야 하는 공유 토큰. 없으면 서비스가 시작하지 않습니다. |
| `KRSTREAM_HOST` | `0.0.0.0` | 컨테이너 내부 바인드 주소. |
| `KRSTREAM_PORT` | `8080` | 컨테이너 내부 포트. compose가 호스트로 매핑합니다. |
| `KRSTREAM_DB_PATH` | `/data/krstream.sqlite3` | 볼륨 안의 SQLite 파일 하나. |
| `KRSTREAM_LOG_LEVEL` | `INFO` | `DEBUG`, `INFO`, `WARNING`, `ERROR`. 로그는 stdout으로 나가며 민감 정보가 가려집니다. |
| `KRSTREAM_ADAPTERS` | 보류된 것 제외 전체 | 활성화할 어댑터 이름을 쉼표로 구분, 예: `primary,viki_api`. |
| `KRSTREAM_POLL_INTERVAL_MINUTES` | `12` | 어댑터별 폴링 주기. `10` 미만은 거부됩니다. |
| `KRSTREAM_HTTP_CACHE_SECONDS` | `600` | 폴링 루프에서 가져온 페이지를 재사용할 수 있는 시간. |
| `KRSTREAM_RESOLVE_CACHE_SECONDS` | `120` | `/v1/resolve`가 해석한 URL을 재사용하는 시간. 의도적으로 짧게 유지합니다. |
| `KRSTREAM_USER_AGENT` | `krstream/<version> (+저장소 URL)` | 모든 소스에 보내는 정직한 User-Agent. 클라이언트를 숨기지 않습니다. |
| `KRSTREAM_PRIMARY_BASE_URL` | — | 기본 소스의 base URL. 운영자가 지정하며 커밋하지 않습니다. |
| `KRSTREAM_VIKI_APP` | `100005a` | 커뮤니티 애드온 소스에 공개된 Viki 공개 클라이언트 id. |
| `KRSTREAM_VIKI_APP_SECRET` | 공개된 값 | 같은 출처의 Viki 공개 클라이언트 시크릿. 사용자 자격 증명이 아니므로 커밋 가능합니다. |
| `KRSTREAM_VIKI_DEVICE_ID` | 공개된 값 | 해당 애드온이 쓰는 기기 id. |
| `KRSTREAM_VIKI_APP_VERSION` | 공개된 값 | 해당 애드온이 쓰는 앱 버전. |
| `KRSTREAM_SECONDARY_BASE_URL` | — | secondary 커뮤니티 소스의 base URL, 운영자 지정. |
| `KIWIDISK_USERNAME` / `KIWIDISK_PASSWORD` | — | 보류된 kiwidisk 스텁만 읽습니다. 유료 등급이며 구현되어 있지 않습니다. |

원칙:

- `.env.example`, compose, 문서, 테스트에는 **절대** 실제 값을 넣지 않습니다. 자리표시자만.
- `KRSTREAM_ADAPTERS`, `KRSTREAM_POLL_INTERVAL_MINUTES` 변경은 스택 재시작만 필요합니다. 둘 다
  시작 시 읽습니다.
- 데이터베이스 경로는 볼륨 안이어야 합니다. 마이그레이션은 추가만 하며 시작 시 실행되므로, 업데이트 후
  재시작해도 카탈로그가 사라지지 않습니다.

## 애드온 설정

`settings.xml`에는 의미 있는 설정 하나와 캐시 관련 항목만 있어 잘못 설정할 것이 거의 없습니다.

| 설정 id | 기본값 | 설명 |
| --- | --- | --- |
| `backend_url` | 비어 있음 | 백엔드의 `http://<host>:<port>`. 필수. |
| `api_token` | 비어 있음 | `KRSTREAM_API_TOKEN`과 같은 값. |
| `cache_ttl` | `300` | 메뉴 목록을 백엔드에 다시 묻기 전까지 재사용하는 초. |
| `new_page_size` | `50` | "마지막 방문 이후 새 항목"의 페이지당 개수. |
| `preferred_audio` | `ko` | 여러 오디오 트랙이 있는 스트림에서 플레이어에 넘기는 힌트. |

애드온이 Kodi 박스에 저장하는 상태는 하나뿐입니다. 새 항목 피드를 마지막으로 본 시각입니다. 나머지는
모두 백엔드에 요청합니다.

## 엔드포인트

모든 응답은 JSON이고, 헬스를 제외한 모든 요청에 토큰이 필요합니다.

| 메서드 | 경로 | 역할 |
| --- | --- | --- |
| `GET` | `/v1/health` | 어댑터 상태, 마지막 폴링, 서킷 브레이커 상태. 토큰 불필요, 데이터 노출 없음. |
| `GET` | `/v1/categories` | 어댑터별 카테고리. |
| `GET` | `/v1/series?category=&source=` | 시리즈 목록, 필터 지원. |
| `GET` | `/v1/series/{id}/episodes` | 한 시리즈의 에피소드, 최신순. |
| `GET` | `/v1/new?since=<iso>&source=` | 새 항목 피드: `first_seen_at`이 `since` 이후인 모든 항목. |
| `GET` | `/v1/search?q=` | 제목 검색. 한국어 입력 허용. |
| `POST` | `/v1/resolve` | `{source, id}` → `{url, headers{}, expires_at, is_direct, drm, subtitles[]}`. |
| `GET` | `/v1/stats` | 어댑터별 개수, 데이터베이스 크기, 마지막 폴링 소요 시간. |

`/v1/resolve`만 요청 시점에 소스와 통신합니다. 지금 동작하는 URL과 몇 분간 신뢰할 수 있는
`expires_at`을 반환하며, 다음 재생 때 애드온이 다시 호출합니다.

## 포트와 노출

서비스는 LAN의 포트 하나에서 수신합니다. 공개 도메인, 터널, 리버스 프록시 요구 사항은 없습니다. 호스트가
이미 `:80`/`:443`에 리버스 프록시를 쓰고 있다면 그것은 LAN에서 TLS를 붙일 미래의 연결점일 뿐, 오늘
지원되는 구성은 아닙니다.

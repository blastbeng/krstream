# 설정

Language: [English](../en/configuration.md) · [한국어](configuration.md) · [Italiano](../it/configuration.md)

설정 지점은 두 곳입니다. 백엔드는 호스트의 비밀 파일에 있는 환경 변수, 애드온은 Kodi 설정입니다.
그 외에 고칠 것은 없고, 어떤 설정 값도 저장소에 커밋되지 않습니다.

## 백엔드 환경 변수

compose가 호스트의 비밀 디렉터리에서 읽습니다. 예: `<secrets-dir>/krstream/krstream.env`, 권한 600.
[`.env.example`](https://github.com/blastbeng/krstream/blob/main/.env.example)에 자리표시자와 함께
모든 키가 나열되어 있습니다.

`<secrets-dir>`은 호스트가 운영 상태를 두는 위치를 뜻하는 자리표시자입니다. compose 스택마다
디렉터리를 하나 두는 방식(LibreELEC Docker 애드온의 일반적인 관례)이라면 파일은
`<configs-dir>/krstream/krstream.env`에 있고 그 경로를 `KRSTREAM_ENV_FILE`로 넘깁니다. 스택
디렉터리는 이 저장소의 평범한 체크아웃으로 남습니다.

| 변수 | 기본값 | 설명 |
| --- | --- | --- |
| `KRSTREAM_ADMIN_USERNAME` | `admin` | 첫 부팅 때 한 번 만들어지는 첫 관리자. 이후 계정은 데이터베이스에 있고 웹 인터페이스에서 승인합니다. |
| `KRSTREAM_ADMIN_PASSWORD` | `admin` | 그 첫 관리자의 비밀번호. 서비스가 외부에 닿기 전에, 그리고 첫 로그인 직후에 바꾸십시오. |
| `KRSTREAM_SESSION_HOURS` | `168` | 웹 인터페이스 브라우저 세션의 수명. API 키와 비밀번호에는 영향이 없습니다. |
| `KRSTREAM_REGISTRATION_OPEN` | `true` | `/web/register`가 새 계정을 받을지 여부. 계정은 여전히 관리자 승인을 기다립니다. 가구 계정이 다 만들어지면 `false`로 두십시오. |
| `KRSTREAM_PUBLIC_URL` | 비어 있음 | 리버스 프록시가 백엔드 대신 응답할 때 클라이언트가 입력할 주소, 예: `https://krstream.example.org`. 비어 있으면 "요청이 들어온 주소를 그대로 사용"하며, 이는 LAN IP, VPN 주소, `host:port` 모두에 이미 맞습니다. 스킴과 호스트만: 페이지가 루트 기준 상대 링크를 쓰므로 서비스를 경로 접두사 아래에 두는 프록시는 지원하지 않습니다. |
| `KRSTREAM_HOST` | `0.0.0.0` | 컨테이너 내부 바인드 주소. |
| `KRSTREAM_PORT` | `8080` | 컨테이너 내부 포트. compose가 호스트로 매핑합니다. |
| `KRSTREAM_DB_PATH` | `/data/krstream.sqlite3` | 볼륨 안의 SQLite 파일 하나. |
| `KRSTREAM_LOG_LEVEL` | `INFO` | `DEBUG`, `INFO`, `WARNING`, `ERROR`. 로그는 stdout으로 나가며 민감 정보가 가려집니다. |
| `KRSTREAM_ADAPTERS` | `dotoritv` | 활성화할 어댑터 이름을 쉼표로 구분. 빌드는 `dotoritv`, `nunoo`, `viki`를 활성 상태로 제공하고, 보류된 `dramacool` 레인과 비활성 `kiwidisk` 스텁은 운영자가 이름을 지정할 때만 기동합니다. 알 수 없는 이름은 무시하지 않고 기동을 거부합니다. |
| `KRSTREAM_POLL_INTERVAL_MINUTES` | `12` | 어댑터별 폴링 주기. `10` 미만은 거부됩니다. |
| `KRSTREAM_HTTP_CACHE_SECONDS` | `600` | 폴링 루프에서 가져온 페이지를 재사용할 수 있는 시간. |
| `KRSTREAM_RESOLVE_CACHE_SECONDS` | `120` | `/v1/resolve`가 해석한 URL을 재사용하는 시간. 의도적으로 짧게 유지합니다. |
| `KRSTREAM_REQUEST_TIMEOUT_SECONDS` | `20` | 소스에 대한 요청별 타임아웃. |
| `KRSTREAM_BREAKER_FAILURES` | `3` | 호스트별 브레이커가 열리는 연속 실패 횟수. |
| `KRSTREAM_BREAKER_RESET_SECONDS` | `60` | 브레이커의 첫 대기 시간. 다시 열릴 때마다 두 배, 최대 15분. |
| `KRSTREAM_USER_AGENT` | `krstream/<version> (+저장소 URL)` | 모든 소스에 보내는 정직한 User-Agent. 클라이언트를 숨기지 않습니다. |
| `KRSTREAM_MEDIA_PROXY_URL` | *(비어 있음)* | 운영자 자신의 프록시: 모든 스트림이 건네받는 사다리의 첫 프록시. `http(s)` 프록시 주소이며 운영자가 설정하고 절대 커밋하지 않습니다. 비어 있으면 사다리는 발견된 풀에서 시작합니다(라우터가 꺼져 있으면 소스 자신의 주소만). |
| `KRSTREAM_MEDIA_ROUTER` | `auto` | `auto`는 활성화된 모든 레인의 경로 사다리와 발견된 프록시 풀을 만듭니다; `off`는 소스 자신의 주소만 건넵니다(위의 고정 프록시는 설정되어 있으면 계속 씁니다). 레인별로 이름 붙이는 것은 없습니다: 어떤 스트림에 경로가 필요한지는 프로브와 플레이어의 보고가 정합니다. [미디어 라우팅과 프록시 풀](proxy-routing.md) 참고. |
| `KRSTREAM_PROXY_DISCOVERY_INTERVAL_MINUTES` | `60` | 공개 목록을 읽고 후보를 확인하는 발견 주기의 간격. `15` 미만은 거부됩니다. |
| `KRSTREAM_PROXY_LIST_URLS` | 공개 목록 다섯 개 | 후보를 가져올 주소. 세미콜론으로 구분하며 **https만** 허용합니다. |
| `KRSTREAM_PROXY_POOL_MAX` | `240` | 풀이 보관하는 후보 수. |
| `KRSTREAM_PROXY_VERIFY_BATCH` | `120` | 한 주기가 확인하는 후보 수(여덟 개씩 동시에). |
| `KRSTREAM_PROXY_PROBE_URL` | Cloudflare trace | 호출자의 출구 국가를 돌려주는 중립 엔드포인트. 프록시 확인과 지역 파악에 씁니다. |
| `KRSTREAM_PROXY_PROBE_TIMEOUT_SECONDS` | `6` | 확인 한 번, 그리고 재생 중 프록시 시도 한 번의 타임아웃. |
| `KRSTREAM_PROXY_ATTEMPTS` / `KRSTREAM_PROXY_ROUTE_DEADLINE_SECONDS` | `8` / `20` | 미디어 요청 하나가 시도할 수 있는 경로 수와, 그 전체에 주어진 시간. |
| `KRSTREAM_PROXY_PARALLEL` | `3` | 한 윈도에서 동시에 가져오는 풀 경로 수(1–8). 직행·고정 프록시·고정 경로는 언제나 하나씩입니다. |
| `KRSTREAM_MEDIA_TLS_VERIFY` | `auto` | 미디어 레인의 인증서 정책. `auto`는 인증서 실패 시 그 호스트를 여섯 시간 동안 검증 없이 다시 시도하고, `strict`는 완화하지 않고 실패로 보고하며, `off`는 처음부터 검증하지 않습니다. API와 카탈로그 요청은 영향을 받지 않습니다. |
| `KRSTREAM_PROXY_BAN_FAILURES` / `KRSTREAM_PROXY_BAN_MINUTES` | `4` / `180` | 프록시가 차단되기까지의 연속 실패 횟수와 차단 시간. 호스트별 기준은 실패 두 번, 이십 분입니다. |
| `KRSTREAM_PROXY_BLACKLIST` | *(비어 있음)* | 절대 쓰지 않을 주소. `ip:port`는 프록시 하나를, 포트 없는 `ip`는 그 호스트의 모든 포트를 막습니다. 증거가 아니라 설정이므로 지정한 동안 계속 적용됩니다. |
| `KRSTREAM_PROXY_BLACKLIST_MINUTES` | `1440` | 자동 블랙리스트 항목(은퇴 또는 사망)의 TTL. 지나면 그 주소는 다시 발견될 수 있습니다. `30` 미만은 거부됩니다. |
| `KRSTREAM_PROXY_COUNTRY_HINTS` | `US,CA,BR,IN` | dotoritv 미디어 엣지가 응답하는 출구 지역. 순위 힌트일 뿐 규칙은 아닙니다. |
| `KRSTREAM_SOURCE_HOST_TTL_MINUTES` | `360` | 발견된 소스 주소를 다시 증명하기 전까지 신뢰하는 시간. `15` 미만은 거부됩니다. |
| `KIWIDISK_USERNAME` / `KIWIDISK_PASSWORD` | — | 보류된 kiwidisk 스텁만 읽습니다. 설정됐는지 알 때만 읽고, 그 값으로 밖시에 보내는 것은 없습니다. 비활성으로 시작하고 유료 등급이며 구현되어 있지 않습니다. |

`viki` 레인은 호출에 서명하려면 클라이언트 식별자가 필요하고, 이 저장소는 그중 아무것도 담지
않습니다. 앱 id도, 시크릿도, 기기 id도 없습니다. 레인은 실행 시점에 다음 순서로 물어봅니다.
스택의 `env_file`에 있는 `VIKI_APP_ID`, 또는 비밀 디렉터리(권한 600)의 `viki_app_id` 파일. 그다음
제공자의 라이브 공개 클라이언트에서 읽어 서명 요청으로 검증한 값은 출처와 TTL과 함께 SQLite에
저장됩니다. 둘 다 안 되면 레인은 `/v1/health`에 이유와 함께 성능 저하 상태를 보고합니다.
Viki API 자체의 주소는 플랫폼 상수이며 어댑터의 일부입니다.

## 소스 주소는 어디에서 오는가

어떤 소스 주소도 설정 값이 아닙니다. dotoritv, nunoo, dramacool, 보류된 kiwidisk 스텁 어디에도
`*_BASE_URL` 변수는 없습니다. 모든 어댑터는 자기 이름에서 출발해, 시청자와 같은 방식으로 현재
주소를 웹에서 찾습니다.

1. 레인별 **발견 규칙**이 실행할 검색 질의와, 그 후보가 정말 그 레인인지 증명하는 페이지(알려진
   경로 위의 표식 문자열 — 플랫폼 푸터, 목록 경로, 장르 페이지)를 담습니다. 규칙은
   `backend/krstream/discovery.py`에 레인마다 하나씩 있습니다.
2. 백엔드가 그 질의로 공개 웹을 검색하고, 결과에 나타난 호스트를 모은 뒤, 소스가 될 수 없는
   것(검색 엔진, 소셜 플랫폼, 미디어를 서비스하지 않는 집계 사이트)은 버리고, 레인 자신의 질의에
   나타난 호스트를 앞세워 순위를 매깁니다.
3. 후보는 **가져와서 증명**합니다. HTTPS를 먼저, 다음 HTTP. 경로와 표식을 확인하고, 표식에 응답한
   호스트가 오늘 그 레인의 주소입니다. 표식은 그 레인의 파서가 읽는 마크업이어야 하고, 페이지가 그냥
   언급하는 단어일 수 없습니다. 자기 이름을 링크 안에 담고 있을 뿐 파싱할 게 없는 셸을 모든 경로에
   똑같이 응답하는 프론트는 거부됩니다. 자기 URL에 적힌 이름은 그 레인을 서비스한다는 증거가
   아니기 때문입니다.
4. 주소는 메모리와 같은 SQLite 파일의 `source_hosts` 테이블에 캐시되어, 재시작해도 이미 증명된
   주소를 다시 씁니다. `KRSTREAM_SOURCE_HOST_TTL_MINUTES`가 지나면 다시 증명합니다.
5. 어댑터를 통한 가져오기가 실패하면 주소를 잊고, 레인 없이 답하는 목록도 마찬가지입니다. HTTP
   200에 셸만 내고 카드가 없는 프론트는 장애가 아니라 옮겨 간 프론트이기 때문입니다. 잊으면 저장된
   행도 함께 지워지므로 다음 요청이 다시 발견하고, 재시작이 죽은 프론트를 다시 건네는 일도
   없습니다. 따라서 프론트를 회전하는 레인은 재시작도 운영자 편집도 없이 한 번의 요청 안에서
   스스로 복구됩니다.

알아 둘 두 가지. 첫째, 프론트 회전은 장애가 아닙니다. 회전 뒤 재생이 깨지면 그것은 발견 버그이지
호스트명을 설정할 이유가 아닙니다. `/v1/health`의 `sources`가 사용 중인 주소, 그 출처(`discovered`,
`cached`, `platform`), 마지막 증명 시각, 발견 통계를 함께 보고합니다. 둘째, 아무것도 호스트명을
고정하지 않으므로, 검색 결과에서 사라진 소스는 낡은 상수로 서비스되는 대신 그대로 보고됩니다.
여기서 런타임에 저장된 페이지를 읽는 것은 없습니다. 테스트 입력은 `backend/tests/pages.py`에서 코드로
만듭니다.

Viki 레인과 보류된 kiwidisk 스텁은 예외이며, 코드가 그 이유를 밝힙니다. 게시된 API 주소와 의도적으로
비활성화된 스텁은 회전하지 않으므로, 이 둘은 검색 규칙 대신 `platform_url` 상수를 가집니다.

원칙:

- `.env.example`, compose, 문서, 테스트에는 **절대** 실제 값을 넣지 않습니다. 자리표시자만.
- `KRSTREAM_POLL_INTERVAL_MINUTES`가 `10` 미만이거나, `KRSTREAM_ADAPTERS`가 빌드에 없는 레인을
  지목하거나, 부트스트랩 관리자를 만들 수 없으면 서비스가 시작하지 않습니다. 아무 데도 폴링하지
  않는 서비스보다 기동 시 크게 실패하는 편이 낫습니다. 발견되지 않는 소스는 기동 실패가 아니며
  `/v1/health`에 보고되고 다시 시도됩니다.
- 환경에 공유 API 토큰은 없습니다. 인증은 계정 테이블입니다. API 키 또는 사용자 이름과 비밀번호를
  웹 인터페이스에서 만들고 승인합니다([계정과 웹 인터페이스](accounts.md)).
- `KRSTREAM_ADAPTERS`, `KRSTREAM_POLL_INTERVAL_MINUTES` 변경은 스택 재시작만 필요합니다. 둘 다
  시작 시 읽습니다.
- 데이터베이스 경로는 볼륨 안이어야 합니다. 마이그레이션은 추가만 하며 시작 시(`deploy.sh`에서 한 번
  더) 실행되므로, 업데이트 후 재시작해도 카탈로그가 사라지지 않습니다.

## 미디어 라우팅 {#미디어-프록시}

소스의 목록 레인과 미디어는 서로 다른 곳에서 응답할 수 있고, 미디어 엣지는 어떤 지역은 응답하고 어떤
지역은 거부할 수 있습니다. 거부하는 네트워크에서 재생 목록 요청은 클라이언트가 무엇을 보내든 거부로
돌아옵니다 — 헤더, 유저 에이전트, 쿠키, TLS 형태 모두(2026-11-29 측정; 출구 행렬은
[스파이크 보고서](spike-dotoritv.md)에 있습니다).

서비스는 미디어 바이트를 한 바이트도 나르지 않습니다. `POST /v1/resolve`는 **재생 방법의 순서 목록**
(`methods`)으로 답합니다: 먼저 소스 자신의 주소, 다음은 플레이어가 직접 쓸 프록시 경로를 통해 건네는
같은 스트림입니다. 플레이어는 소스에서, 또는 이름 붙은 프록시를 통해 미디어를 가져옵니다; 서비스는
경로를 알려 주고 무엇이 통했는지만 기억합니다. DRM과 비DRM 스트림은 이 하나의 경로를 씁니다 — DRM
방법은 `drm` 블록을 함께 싣는 것만 다릅니다.

경로는 서비스가 발견하고 유지하는 풀에서 나옵니다: `KRSTREAM_MEDIA_ROUTER=auto`면 공개 프록시 목록을
일정에 따라 읽고, 후보를 확인하고, 응답하는 것은 남기고, 그렇지 않은 것은 차단·블랙리스트하며, 죽은
것은 TTL이 지나면 잊습니다. `KRSTREAM_MEDIA_PROXY_URL`은 운영자 자신의 프록시를 사다리 맨 앞에
더합니다. 어느 쪽이든 서비스로 흘려보내는 것은 없습니다.

첫 방법이 재생되지 않으면 애드온이 `POST /v1/playback/failed`로 보고하고 같은 항목의 다음 방법을
받습니다; 모든 방법을 시도한 뒤에야 메시지가 나타나며 무엇을 시도했는지 적습니다. 구조 전체는
[미디어 라우팅과 프록시 풀](proxy-routing.md)에 있습니다.

## 배포 시 변수

`scripts/deploy.sh`는 자체 환경에서 몇 개의 변수를 읽습니다. 이 값은 컨테이너에 들어가지 않습니다.

| 변수 | 기본값 | 설명 |
| --- | --- | --- |
| `KRSTREAM_IMAGE` | 게시된 이미지, 떠 있는 `latest` 태그 | 컨테이너가 실행할 이미지입니다. 특정 버전(`<image>:<version>`)이나, 더 강하게, CI가 게시한 정확한 아티팩트(`<image>@sha256:<digest>`)로 고정할 수 있습니다. `deploy.sh`는 두 형식을 모두 검증한 뒤 스택 로컬 `.env`에 씁니다. systemd 유닛도 이 파일을 읽습니다. |
| `KRSTREAM_ENV_FILE` | 있으면 `./.env` | 위에서 설명한 비밀 파일 경로. 둘 다 없으면 필수입니다. |
| `KRSTREAM_STACK_NAME` | 없음 | 호스트가 이 스택을 `docker-compose@<name>.service`로 구동할 때, `deploy.sh`가 `docker compose up` 대신 그 유닛을 재시작합니다. |
| `KRSTREAM_PORT` | `8080` | 비밀 파일에서 읽어 compose 포트 매핑과 헬스 확인에 사용합니다. |

## 애드온 설정

`settings.xml`에는 백엔드 주소, 자격 증명, 재생·캐시 관련 항목만 있어 잘못 설정할 것이 거의 없습니다.

| 설정 id | 기본값 | 설명 |
| --- | --- | --- |
| `backend_url` | 비어 있음 | 백엔드의 `http://<host>:<port>`. 필수. 설정하기 전에는 주소를 추측하지 않고 "설정되지 않음"을 알립니다. |
| `auth_method` | `api_key` | 애드온이 제시할 자격 증명: `api_key` 또는 `password`. |
| `api_key` | 비어 있음 | 백엔드 `/web` 대시보드에서 만든 키. 화면에서는 가려지며 `X-Api-Key`로 전송됩니다. |
| `username` | 비어 있음 | `/web`에서 등록한 계정 이름. `auth_method`가 `password`일 때 씁니다. |
| `password` | 비어 있음 | 그 계정의 비밀번호. HTTP Basic으로 전송되며 화면에서는 가려집니다. |
| `cache_ttl` | `300` | 메뉴 목록을 백엔드에 다시 묻기 전까지 재사용하는 초. |
| `request_timeout` | `60` | 애드온이 응답을 기다리는 초. 클릭 한 번은 오래 걸릴 수 있습니다. 백엔드는 답하기 전에 스트림 자체에서 경로를 확인하므로(직접 확인 후 풀 전체 훑기), 이 시간을 짧게 자르면 재생 가능한 스트림이 오류가 됩니다. |
| `request_retries` | `1` | 백엔드가 아예 응답하지 않을 때 목록 요청을 다시 시도하는 횟수. 재생 클릭은 재시도하지 않고, 다음 재생 방법을 요청합니다. |
| `use_proxy` | `true` | 이 스트림에 대해 `/v1/resolve`가 알려 준 경로를 따릅니다. 재생하는 동안 Kodi의 전역 HTTP 프록시 설정과 플레이어 자신이 읽는 `http_proxy`를 빌리고, 다음 시작 때 둘 다 박스 원래 값으로 되돌립니다. 끄면 항상 직접 재생합니다. |
| `page_size` | `50` | "마지막 방문 이후 새 항목"과 다른 목록의 페이지당 개수. |
| `language` | `auto` | 애드온 자신의 메뉴·라벨·알림에 쓰는 언어. `auto`는 Kodi 인터페이스 언어를 따르고, 그 언어가 동봉된 세 언어에 없으면 영어로 돌아갑니다. `en`, `ko`, `it`은 고정합니다. 설정 화면 자체는 Kodi 언어를 따릅니다. |
| `self_update` | `true` | 시작할 때 공개 저장소를 확인해 애드온 자체의 새 릴리스를 설치합니다. |

이 파일은 Kodi 21이 읽는 모양입니다. `<section>` 하나, 그 안의 카테고리들, 설정마다 `<default>` 요소가
있습니다. Kodi는 읽지 못한 설정을 화면에 아무 말 없이 버리므로, `addon/tests/test_settings_xml.py`가 이
파일을 그 규칙으로 검사하고, 문제 해결 페이지에 증상을 적어 두었습니다(디버그 로그에서
`requested setting (backend_url) was not found`).

애드온이 Kodi 박스에 저장하는 상태는 하나뿐입니다. 새 항목 피드를 마지막으로 본 시각입니다. 나머지는
모두 백엔드에 요청합니다.

## 엔드포인트

모든 응답은 JSON이며, 모든 요청에 자격 증명이 필요합니다. API 키(`X-Api-Key` 또는
`Authorization: Bearer <key>`) 또는 HTTP Basic(`username:password`)입니다. 인증 없는 경로도,
LAN 예외도 없습니다.

| 메서드 | 경로 | 역할 |
| --- | --- | --- |
| `GET` | `/v1/health` | 어댑터 상태, 마지막 폴링, 서킷 브레이커 상태. 다른 모든 경로와 같은 자격 증명이 필요합니다. |
| `GET` | `/v1/sources` | 활성 소스를 실제 이름, 지금 응답하는 주소, 출처(`primary` / `research` / `api`)와 함께. |
| `GET` | `/v1/categories` | 어댑터별 카테고리. |
| `GET` | `/v1/series?category=&source=` | 시리즈 목록, 필터 지원. |
| `GET` | `/v1/series/{id}/episodes` | 한 시리즈의 에피소드, 최신순. |
| `GET` | `/v1/news?limit=&offset=&since=` | 모든 프로바이더의 최신 미디어. 페이지 단위이며 소스별로 묶입니다. `since`로 더 새로운 항목만 볼 수 있습니다. |
| `GET` | `/v1/new?since=<iso>&source=` | 새 항목 피드: 소스가 `since` 이후에 공개한 항목, 최신순. |
| `GET` | `/v1/search?q=` | 제목 검색. 한국어 입력 허용. |
| `POST` | `/v1/resolve` | `{source, id}` → `{methods:[{kind,url,headers{},expires_at,via,proxy,drm,subtitles[]}, …]}`: 재생 방법의 순서 목록. `proxy`는 플레이어가 써야 할 경로이며 없으면 `null`입니다; 평면 키는 옛 클라이언트를 위해 첫 방법을 반복합니다. |
| `POST` | `/v1/playback/failed` | `{source, id, method_tried, tried[], error?}` → 같은 항목의 다음 재생 방법, 또는 모든 경로가 실패하면 `{exhausted:true, tried:[…]}`. |
| `POST` | `/v1/proxy_outcome` | `{host, proxy, ok, source?, reason?}` — 받은 경로에 대한 플레이어의 판정. `{recorded, host, proxy, reason}`을 돌려주며, 서비스가 적어 준 적 없는 주소는 기록되지 않습니다. |
| `GET` | `/v1/stats` | 어댑터별 개수, 데이터베이스 크기, 마지막 폴링 소요 시간. |

`/v1/resolve`만 요청 시점에 소스와 통신합니다. 지금 동작하는 URL과 몇 분간 신뢰할 수 있는
`expires_at`을 반환하며, 다음 재생 때 애드온이 다시 호출합니다. 소스가 응답하지 못하면 `502`,
해당 호스트의 브레이커가 열려 있으면 `Retry-After`와 함께 `503`을 반환합니다. 추측도, 오래된 URL도
내보내지 않습니다. `/v1/news`는 카탈로그 전체를 페이지 단위로 걷고, `/v1/new`는 소스의 공개 시각을
기준으로 하는 커서 피드이며 `since`가 없으면 최근 7일을 반환하므로 첫 실행이 비어 있지 않습니다.
`/v1/search`는 저장된 카탈로그를 검색하고, 어댑터가 지원하면 실제 소스도 함께 검색합니다. 이번
릴리스에서 `dotoritv`는 카탈로그 검색만 지원합니다. 소스는 텍스트 질의에 브라우저 없이는 아무것도
대답하지 않기 때문입니다(검색창은 메인 페이지로 제출되고, 그 페이지는 빈 목록을 렌더링하며, 열린
JSON 엔드포인트가 없습니다 — [스파이크 보고서](spike-dotoritv.md)에 프로브가 기록되어 있습니다). 저장된 카탈로그는 라이브
폴링이 채우는 것이므로 검색 결과는 늦어도 폴링 주기만큼 오래됩니다.

`/v1/health`는 `200`과 함께 `status: "ok"` 또는 `status: "degraded"`를 반환합니다. degraded는 활성
어댑터 중 하나에 가려진 `last_error`가 있거나 브레이커가 열려 있다는 뜻이며, 프로세스는 계속 읽기
요청을 처리합니다. 컨테이너 헬스 체크와 `deploy.sh`는 호스트 환경의 부트스트랩 관리자로 인증하므로, 이 엔드포인트가
서비스 내부를 인증 없이 들여다보는 창이 되지는 않습니다.

## 포트와 노출

서비스는 LAN의 포트 하나에서 수신합니다. 공개 도메인, 터널, 리버스 프록시 요구 사항은 없습니다. 호스트가
이미 `:80`/`:443`에 리버스 프록시를 쓰고 있다면 그것은 LAN에서 TLS를 붙일 미래의 연결점일 뿐, 오늘
지원되는 구성은 아닙니다.

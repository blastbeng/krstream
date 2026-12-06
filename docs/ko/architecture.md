# 아키텍처

Language: [English](../en/architecture.md) · [한국어](architecture.md) · [Italiano](../it/architecture.md)

프로세스는 둘, 계약은 하나입니다.

- 소스를 폴링하고, 파싱하고, 찾은 것을 저장하며, 요청 시 스트림을 해석하는 **백엔드** 컨테이너
- 백엔드와 HTTP로만 대화하는 **얇은 Kodi 애드온**

백엔드는 Kodi로 무엇도 밀어 넣을 수 없고, 애드온은 제3자 페이지를 절대 파싱하지 않습니다.

![krstream 아키텍처: 라이브 소스, 색인과 릴레이를 맡는 하나의 백엔드, 얇은 Kodi 클라이언트](../assets/architecture.svg)

## 데이터 흐름

```mermaid
sequenceDiagram
  participant Src as 제3자 소스
  participant Poll as 폴링 루프
  participant DB as SQLite
  participant API as /v1 API
  participant Ladder as 출구 사다리
  participant Relay as /v1/relay
  participant Addon as Kodi 애드온

  loop 어댑터별 10–15분마다
    Poll->>Src: 조건부 GET (If-None-Match / If-Modified-Since)
    Src-->>Poll: HTML 또는 JSON
    Poll->>Poll: 코드로 파싱, 정규화
    Poll->>DB: 시리즈 + 항목 upsert (first_seen_at, description, poster_url)
  end

  Addon->>API: GET /v1/news?since=<마지막 방문>
  API->>DB: 최신 항목을 페이지 단위로 선택
  API-->>Addon: JSON 목록 (description + 포스터 URL)

  Addon->>API: POST /v1/resolve {source, id}
  API->>Src: 미디어 주소를 담은 페이지를 가져옴
  API->>Ladder: 직접, 그다음 릴레이·풀·VPN 확인
  Ladder-->>API: 근거와 함께 순서가 정해진 메서드
  API-->>Addon: methods[] + trace
  Addon->>Relay: GET /v1/relay/{token} (메서드가 릴레이일 때)
  Relay->>Src: 선택된 출구로 스트리밍
  Src-->>Relay: 바이트
  Relay-->>Addon: 바이트, 제한된 메모리 안에서
  Addon->>API: POST /v1/playback/failed (첫 메서드가 죽었을 때)
  API-->>Addon: 다음 메서드 또는 소진된 추적
```

## 구성 선택

| 구성 | 선택 | 이유 |
| --- | --- | --- |
| 웹 프레임워크 | `python:3.12-slim` 위의 FastAPI | 동기 SQLite와 소스 요청은 FastAPI 워커 스레드에서 실행, 타입이 있는 응답, 작은 이미지 |
| 스케줄러 | APScheduler | 어댑터별 폴링 작업 하나, 지터 적용, 외부 큐 없음 |
| 저장소 | 이름 있는 볼륨의 SQLite 파일 하나 | 호스트 디스크가 빠듯함. Redis도 오브젝트 스토리지도 두 번째 서비스도 없음 |
| HTTP 클라이언트 | 어댑터별 강화된 클라이언트 하나 | 조건부 GET, 타임아웃, 백오프 재시도, 호스트별 서킷 브레이커 |
| 클라이언트 | Kodi 애드온, 표준 라이브러리만 | LibreELEC x86_64와 Android Kodi 21에서 동작해야 함. 컴파일 의존성 없음 |

## 구현된 런타임

| 모듈 | 역할 |
| --- | --- |
| `krstream/config.py` | 환경 변수를 한 번 읽고 검증합니다. 값이 없거나 자리표시자이면 아무 데도 요청하지 않고 기동을 멈춥니다. |
| `krstream/httpclient.py` | 조건부 GET, URL별 단일 실행, TTL 캐시, 백오프를 둔 재시도 한 번, 호스트별 서킷 브레이커, 정직한 User-Agent. 어댑터에는 평범한 `fetch` 호출로 주입됩니다. |
| `krstream/discovery.py` | 오늘 각 소스가 응답하는 주소. 레인마다 규칙 하나(질의와 후보를 증명하는 표식), 후보 순위와 소스가 될 수 없는 호스트 블록리스트, 프로브 경로를 가져와 증명하기, 결과 페이지 한 단계 진입, 일부 엔진이 응답을 감싸는 리디렉션 해독, 아무것도 못 찾은 검색 뒤의 짧은 백오프, 그리고 재시작이 검색 값을 치르지 않도록 `source_hosts` 테이블에 기억되는 주소. 카드가 없는 목록 하나만으로는 프론트를 폐기하지 않습니다 — 소스가 비어 있는 채로 게시하는 섹션도 똑같이 보이기 때문입니다 — 페이지가 여전히 대답하는데 모든 레인이 그렇게 돌아온 폴링에서만 폐기합니다. |
| `krstream/mediaproxy.py` | 라우트 사다리 뒤의 프로브 전송 계층입니다. 라우트마다 작고 예산 안의 요청 하나로 우리 콘텐츠를 나르는지 증명하고, 그 실패를 보고하는 어휘를 제공합니다. 릴레이도 같은 어휘로 전송하며, 이 모듈 자체는 API에 마운트되지 않고 아무것도 다시 쓰지 않습니다. |
| `krstream/relay.py` | 유일한 미디어 표면입니다. 항목·메서드·클라이언트에 묶인 능력 토큰, Range 패스스루, 모든 세그먼트가 우리를 지나도록 HLS/DASH 매니페스트·키·init-map·자막 재작성, 해당 호스트가 막히면 라이선스 패스스루, 제한된 메모리 버퍼, 연결 해제 시 중단, 강제 동시성 상한, 디스크에 0바이트. |
| `krstream/vpn.py` | 컨테이너 내 VPN 단입니다. 공개 WireGuard/OpenVPN 프로필을 찾거나 운영자 프로필을 비밀 디렉터리에서 읽고, 사설 정책 라우팅 컨텍스트 안에서 터널 하나를 실행하며, 릴레이의 업스트림 소켓만 표시하고, 터널이 내려가면 누출 대신 거부하며, 중지 시 모두 해제합니다. |
| `krstream/proxypool.py`, `proxysources.py`, `proxyrouter.py` | 프록시 풀과 그 라우터: 일정에 따라 키 없는 목록에서 발견한 공개 프록시를 중립 엔드포인트로 확인해 출구 국가를 알아내고, 호스트별로 순위를 매기며(그 호스트를 위해 이미 해낸 일이 먼저, 그다음 국가, 그다음 그 프록시를 통해 측정한 지속 처리량과 지연 시간), 차단·TTL 블랙리스트·증거 기반 삭제로 걷어냅니다. 라우터는 어느 주소가 그 호스트를 나를 수 있는지 증명하고 모든 결과를 기록하며, 사다리 자체는 `api.py`에, 바이트는 `relay.py`를 지납니다. |
| `krstream/poller.py` | 어댑터별 작업 하나: 먼저 소스 자신의 카테고리 목록을 실시간으로 읽어 저장하고(읽기 실패는 마지막 저장 목록으로 대체하고 보고합니다), 그다음 카테고리마다 가져오고 파싱해 upsert합니다. 실패한 카테고리는 기록하고 정상 페이지는 유지하며, 성공한 카테고리가 없는 어댑터는 성공으로 기록하지 않습니다. 매 폴링마다 모든 레인의 1페이지를 읽고, 페이지가 나뉘는 그리드의 더 깊은 페이지는 어댑터별 페이지 예산 안에서 폴링을 거쳐 걷습니다. |
| `krstream/storage.py` | 잠금 하나 뒤의 SQLite 연결 하나: 스케줄러 스레드가 쓰고 API 워커가 읽으며, 마이그레이션은 시작 시 실행됩니다. |
| `krstream/api.py` | `/v1` 라우트, 자격 증명 의존성(API 키 또는 HTTP Basic), 짧은 resolve 캐시, 헬스 보고. |
| `krstream/auth.py` | 비밀번호 파생, API 키 다이제스트, 세션, 가입과 승인 규칙. |
| `krstream/web.py` | 작은 서버 렌더링 인터페이스: 로그인, 가입, 대시보드/설정, 관리자 승인. |
| `krstream/__main__.py` | 진입점: URL을 가리는 로깅, 마이그레이션, APScheduler(어댑터별 인터벌 작업, 60초 지터, 즉시 첫 실행), uvicorn. |

`--migrate-only`와 `--poll-once`는 운영자용 모드입니다. `deploy.sh`가 스택을 올리기 전에 첫 번째를
실행하고, 두 번째는 어댑터마다 JSON 한 줄을 출력하는 동기 스모크 테스트입니다.

## 어댑터 계약

모든 소스는 같은 작은 인터페이스를 구현하는 모듈입니다. 그래서 API와 폴링 루프는 소스별 사정을 알지
못합니다.

```python
class SourceAdapter(ABC):
    name: str                     # "dotoritv", "nunoo", "viki", "dramacool", "kiwidisk"
    enabled: bool                 # 보류 어댑터는 비활성으로 배포

    categories_page: str = "/"     # 소스가 자기 항목 목록을 게시하는 자리
    fetches_categories: bool = False

    def fetch_categories(self) -> list[Category]: ...   # 폴링마다 실시간. 읽을 페이지가 없는
                                                       # 소스는 lanes()를 씁니다
    def lanes(self) -> Sequence[Category]: ...          # 페이지 없는 소스를 위한 고정 API 레인
    def listing_path(self, category: Category) -> str: ...  # 소스가 직접 링크하는 경로

    def parse_listing(self, html, category, *, now=None) -> list[ContentItem]: ...  # 순수
    def play_path(self, item) -> str: ...
    def parse_play_page(self, html, item=None) -> ResolvedStream: ...               # 순수

    def fetch_listing(self, category) -> list[ContentItem]: ...                     # 라이브
    def resolve(self, item) -> ResolvedStream: ...                                  # 라이브
```

순수 메서드는 이미 메모리에 있는 페이지를 받고, 라이브 메서드는 주입된 `fetch` 호출을 씁니다. 이
분리가 CI에서 오프라인으로 같은 파서를 검증하는 이유이며(`backend/tests/pages.py`가 만든 페이지),
저장된 페이지가 런타임 응답이 될 수 없는 이유입니다.

`resolve()`는 `url`, `headers`, `expires_at`, `is_direct`, `drm`(없으면 `null`), `subtitles`를
반환합니다. 해석할 수 없는 어댑터는 명시적 오류를 반환합니다. 낡은 URL도, 추측도 반환하지 않습니다.
계약은 `backend/krstream/adapters/base.py`에, dotoritv 소스는 `backend/krstream/adapters/dotoritv.py`에,
nunoo 소스는 `backend/krstream/adapters/nunoo.py`에,
Viki 레인은 `backend/krstream/adapters/viki.py`에 구현되어 있습니다. Viki 어댑터는 JSON을 읽고 해석은
거부합니다. 보류된 kiwidisk 레인은 `backend/krstream/adapters/kiwidisk.py`입니다 — 비활성으로 시작하고,
네트워크에 아무것도 물지 않고, 자기 환경의 자격 증명에 대해서만 답하는 모듈이 인터페이스를 구현한
것입니다.

## 애드온의 두 부분

Kodi 애드온은 설치 가능한 zip 하나에 두 개의 진입점을 가집니다. 이 분리는 측정된 사실에서
비롯됩니다. Kodi는 항목을 resolve하는 순간 플러그인 스크립트를 종료하므로, 클릭은 자신이 시작한
재생을 지켜볼 수 없습니다.

| 진입점 | 하는 일 |
| --- | --- |
| `default.py` → `krstream.plugin` | 메뉴, 마법사, 설정, 그리고 클릭: `/v1/resolve`를 묻고, 첫 방법 — 소스 주소 또는 릴레이 capability URL — 을 Kodi에 건네고, 인계 기록을 남긴 뒤 `setResolvedUrl`로 응답합니다. 프록시도 VPN도 실행하지 않습니다. 그 줄 이후는 서비스의 몫입니다. |
| `service.py` → `krstream.service` | Kodi 세션 내내 실행됩니다. 기록을 읽고 위치와 전체 길이와의 거리를 지켜보며, 경로가 스트림을 나르지 못하면 `/v1/playback/failed`를 묻고 다음 경로를 적용해 플레이어에 넘깁니다. 사용자가 직접 멈춘 경우는 건드리지 않습니다. |

두 부분 모두 `krstream.playback`으로 재생 항목을 만들므로, 서비스가 넘기는 경로는 헤더, DRM 속성,
자막까지 플러그인이 넘겼을 항목과 완전히 같습니다.

## 데이터베이스

추가만 하는 마이그레이션. `backend/krstream/migrations/`의 파일을 이름 순으로 적용하고
`schema_migrations`에 기록합니다:

| 테이블 | 주요 컬럼 |
| --- | --- |
| `series` | `id`, `source`, `source_id`, `title`, `category`, `poster_url`, `description`, `metadata_at`, `first_seen_at`, `last_seen_at` |
| `items` | `id`, `source`, `source_id`, `series_id`, `title`, `episode_no`, `episode_label`, `published_at`, `published_hint`, `page_path`, `data_target`, `thumb_url`, `description`, `uploader`, `payload_hash`, `first_seen_at`, `last_seen_at` |
| `adapters` | `name`, `enabled`, `last_poll_at`, `last_ok_at`, `last_error`, `breaker_state` |
| `categories` | `source`, `key`, `title`, `path`, `kind`, `position`, `seen_at` — 폴링마다 소스의 목록으로 다시 씁니다. 소스가 없앤 항목은 더 이상 제공되지 않습니다 |
| `source_hosts`, `endpoints` | 각 소스가 지금 답하는 주소, 출처, 상태, 마지막 증명 시각 |
| `proxies` | 미디어 풀: 주소, 증명한 호스트, 상태, 실패 횟수, 차단 만료 |
| `credentials` | 발견된 클라이언트 자격 증명, 출처, TTL, 마지막 검증 |

두 테이블 모두 `(source, source_id)`가 유일 키이므로 같은 폴링이 반복되어도 upsert가 되고 행이
중복되지 않습니다. `first_seen_at`은 한 번 쓰고 절대 갱신하지 않습니다. 이는 처음 발견한 시각의 기록이며,
새 항목 커서가 비교하는 값은 더 이상 이곳이 아니라 파생된 공개 시각입니다. 첫 폴링은 카테고리의 전체
목록을 한 번에 보게 되는데, 상위 행에 앉아 있는 6년 전 클립을 뉴스라고 불러서는 안 되기 때문입니다.
소스는 상대 시각("4 시간 전")을 주므로, 그 원문과 우리가 계산한 절대 시각을 함께 저장합니다. 파싱이
바뀌면 조용히 넘어가지 않고 드러납니다. 공개 시각을 읽을 수 없는 항목은 데이터베이스에 남지만 피드에는
들어가하지 않습니다. 피드는 추측 차보다는 침묵을 택합니다.

## 페이지를 넘는 발견과 목록의 순서

둘러보기 그리드는 한 페이지로 끝나는 일이 드물고, 첫 페이지만 읽는 폴링은 카탈로그의 가장 최근 일부만
보여 줍니다. 그 결과가 바로 애드온에서 빠지는 항목입니다. 그래서 모든 어댑터는 자기 그리드가 페이지를
나누는지, 한 번의 폴링이 몇 페이지까지 더 요청할 수 있는지를 선언합니다. 폴링은 카테고리마다 1페이지를
읽어 최신성과 새 항목을 정확히 유지한 뒤, 그 어댑터의 페이지 예산을 더 깊은 페이지에 씁니다. 카테고리를
번갈아 가며, 지난 폴링이 멈춘 곳에서 시작하므로 어느 레인도 굶지 않고 한 호스트에 몰리지도 않습니다.
한 카테고리의 걷기는 소스가 빈 페이지를 주거나, 더 깊은 페이지의 첫 카드가 이미 본 카드와 같거나(소스가
요청을 잘라냄), 연속 두 번 실패하면 끝납니다. 그때 커서가 초기화되고, 몇 시간의 스윕 간격이 지난 뒤에만
다음 걷기가 2페이지부터 시작합니다. 1페이지는 어차피 매 폴링에서 읽으므로 매 주기마다 아카이브 전체를
다시 읽는 것은 아무것도 배우지 못한 채 예산만 쓰기 때문입니다. 더 깊은 페이지는 자체 최신성이 없으므로 그 항목은 순위 오프셋을 통해 소스 자신의 순서를 유지하고, 깊은
페이지의 실패는 1페이지를 답한 레인의 실패로 세지 않습니다. 걷기 상태는 파일에 쓰지 않습니다. 메모리에
있고, 재시작하면 다시 걷습니다 — upsert가 멱등이므로 같은 페이지를 다시 읽어도 행이 중복되지 않습니다.

모든 목록은 공개 시각의 역순, 즉 최근에 공개된 것부터 정렬됩니다. `/v1/news`, `/v1/new`,
`/v1/search`, 에피소드 목록, `/v1/series` 모두 항목의 공개 시각으로 정렬하고(소스가 시각을 게시하지
않은 경우에만 처음 발견한 시각으로 대체), 동률이면 행 id 오름차순으로 가릅니다. `/v1/news`에서는
날짜가 있는 행이 언제나 날짜 없는 행보다 앞에 옵니다. 깊은 아카이브는 공개된 지 한참 뒤에 읽히고,
발견 시각은 공개 시각이 아니기 때문입니다. 날짜 없는 행은 발견 순서로 그 뒤를 잇습니다. 한 번의 폴링은 자신이
찾은 모든 항목에 하나의 시각을 쓰므로, 함께 발견된 항목은 `first_seen_at`이 같고 소스가 인쇄한 순서인
id 순서가 그들 사이를 가릅니다. 최근에 공개된 항목이 먼저 오고, 한 페이지는 앞 페이지가 이미 보여 준
것을 반복하지 않습니다. 시리즈는 마지막으로 폴링한 시각이 아니라 가장 최근 에피소드의 공개 시각으로
정렬됩니다.

## 항목 메타데이터: 소스의 글과 소스의 이미지 주소

API가 반환하는 모든 항목 — `/v1/news`, `/v1/series`, 에피소드 목록, `/v1/new`, `/v1/search` — 은
소스 자체에서 가져온 두 필드를 가집니다.

- `description`: 소스 페이지가 게시하는 줄거리. 어댑터가 이미 읽는 응답에서 긁어 매 폴링마다
  갱신합니다. 소스가 게시하지 않으면 `""`이며, 생성하거나 번역하거나 요약하거나 제목으로 대신하지
  않습니다.
- `poster`: 그 항목에 소스 페이지가 쓰는 이미지의 절대 URL. 이미지가 없으면 `null`이고, 클라이언트는
  자기 중립 아이콘을 그립니다.

백엔드는 주소만 저장하고 바이트는 저장하지 않습니다. 이미지 파일도, 썸네일 디렉터리도, BLOB도,
이미지를 응답 본문으로 돌려주는 엔드포인트도 없으며, 포스터를 우리 호스트로 다시 쓰지 않습니다.
클라이언트가 URL을 Kodi에 넘기면 Kodi가 제3자 호스트에서 직접 받습니다. 소스가 `Referer`나 쿠키
없는 클라이언트에게 그 이미지를 거부한다면 그것은 소스 로그에 기록되는 메타데이터 한계이며, 서비스가
이미지 호스트가 되어 우회하지 않습니다. 둘러보기 그리드에는 줄거리가 없고 프로그램 페이지에만 있는
경우, 폴러는 회차마다 정해진 수의 페이지만 요청해 답을 기록하며("줄거리 없음"도 포함), 비용은 폴링
예산 안에 머뭅니다.

## 예의

- 어댑터당 폴링은 10분에 최대 한 번. 관례가 아니라 코드로 강제합니다.
- 조건부 GET과 폴링 구간 내 응답 캐시.
- 단일 실행 보장: 같은 URL에 대한 두 번째 요청은 첫 요청을 기다리고, 같은 어댑터의 두 번째 폴링은
  진행 중인 폴링을 기다립니다. 어느 쪽도 트래픽을 중복시키지 않습니다.
- 오류 시 지수 백오프, 반복 실패하면 열리고 스스로 닫히는 호스트별 서킷 브레이커.
- 프로젝트 이름과 URL이 담긴 정직한 `User-Agent`. 소스 공개 페이지가 설정한 범위를 넘는 쿠키 재사용도,
  접근 제어 우회도 없습니다.

## 실패 시 동작

- 소스 구조가 바뀌면 요란하게 실패합니다. 어댑터가 파싱 오류를 기록하고 `/v1/health`가 가려진 메시지와
  함께 `status: "degraded"`를 반환하며, 카탈로그는 행을 지어내지 않고 마지막 정상 데이터를 유지합니다.
- 새 URL을 만들지 못하는 resolve는 `502`, 열린 브레이커는 `Retry-After`와 함께 `503`을 반환합니다.
  캐시된 URL은 수명이 짧고 `expires_at`을 넘겨 제공되지 않습니다.
- 테스트 입력은 코드입니다. 페이지 생성기(`backend/tests/pages.py`)를 바꾸거나 지워도 서비스는 계속
  동작합니다. 런타임에 저장된 페이지를 읽지 않기 때문이며, 이는 명시적인 인수 테스트입니다.
- 네트워크를 2분 끊으면 브레이커가 열렸다가 다시 닫히고 크래시 루프가 없습니다. 스택을 재시작해도
  데이터는 볼륨에 있어 남습니다.

## DRM 경계

컨테이너는 아무것도 복호화하지 않습니다. DRM 항목이면 백엔드가 매니페스트와 라이선스 URL을 반환하고,
Kodi의 `inputstream.adaptive`가 클라이언트에서 Widevine 교환을 합니다. 이미지에는 Widevine 라이브러리도,
CDM도, 라이선스 트래픽 프록시도 없습니다.

이 서비스는 릴레이이기도 합니다. 플레이어의 네트워크에서 스트림에 닿지 못하면 사다리가 경로를
만듭니다: 플레이어가 `/v1/relay/<token>`을 요청하고 백엔드가 자기 출구에서, 증명된 프록시를 통해,
또는 이 컨테이너 안에서 실행하는 VPN을 통해 소스를 가져옵니다. 바이트는 제한된 크기의 메모리 블록으로
흐르고 잊히며, 연결이 끊기면 업스트림 요청이 중단됩니다. 모든 비직접 경로는 릴레이 하위 경로이므로
애드온은 프록시도 VPN도 실행하지 않습니다.

![출구 사다리: 직접, 메타데이터를 붙인 직접, 릴레이, 풀을 통한 릴레이, 컨테이너 내 VPN을 통한 릴레이, 그다음 대안](../assets/egress-ladder.svg)

## 보안 태세

- 헬스를 포함한 모든 `/v1` 호출에 계정이 필요합니다. **API 키**(`X-Api-Key` 또는 bearer)는 모든
  경로에서 받습니다. **사용자 이름과 비밀번호**(HTTP Basic)는 직접 연결된 사설 또는 루프백 피어에서만
  받습니다. 공개 진입점을 거쳐 도착한 요청은 비밀을 확인하기 전에 거부되며, 그 사유는 API 키를
  가리킵니다. 환경에 공유 토큰은 없습니다.
- 운영자 웹 인터페이스(`/web/*`)는 LAN/VPN 표면입니다. 공개 진입점을 거친 `/web` 요청은 요청 처리기의
  검사로 `404`가 되며(폼도, 리다이렉트도, 쿠키도 없음), 프록시 규칙이 아닙니다. 리버스 프록시는 평범한
  TLS 종단기입니다. TLS를 끝내고 요청을 그대로 전달하며, 어떤 보장도 그 설정에 의존하지 않습니다.
- 전달 헤더(`X-Forwarded-Proto`, `-Host`, `-Port`, `-For`, `Forwarded`)는
  `KRSTREAM_TRUSTED_PROXIES`에 지정한 피어에서만 받습니다. 신뢰 프록시에서 온 요청은 프록시가
  클라이언트를 밝히지 않아도 프록시를 거친 것으로 봅니다. 알 수 없는 출처는 LAN이 아니라 공개입니다.
- 계정은 `/web/register`에서 가입하고 관리자가 승인하기 전까지 쓸 수 없습니다. 비밀번호는
  PBKDF2-HMAC-SHA256 파생값, API 키는 SHA-256 다이제스트로 저장합니다. API 키는 만들 때 한 번만
  표시되고, 비밀번호를 바꾸지 않고 폐기할 수 있습니다.
- 브라우저 세션은 HttpOnly, SameSite=Lax 쿠키이며, 상태를 바꾸는 모든 웹 폼은 이중 제출 CSRF
  토큰을 가진 POST입니다.
- 문서화된 경로는 LAN/VPN 전용입니다. 운영자는 자기 리버스 프록시로 JSON API를 하나의 HTTPS 이름에
  게시할 수 있습니다. 이 프로젝트는 자체 도메인이 없고 제3자에게 릴레이를 제공하지 않습니다. 릴레이는
  이 설치의 클라이언트를 위한 것이며, 출구 터널은 백엔드 컨테이너 안에서만 돕니다(§9.2b).
- 비밀은 저장소 밖 호스트에 권한 600으로 두고 compose가 주입합니다.
- 로그는 stdout으로 나가며 자격 증명, 쿠키, 계정 식별자는 가려집니다.
- 컨테이너는 호스트 기준으로 읽기 전용·비특권입니다 — 특권 모드 없음, 호스트 네트워크 없음, 호스트
  PID 없음 — 자체 터널을 위해 정확히 `NET_ADMIN`과 `/dev/net/tun`만 받습니다.

## 배포 배치

호스트의 스택 디렉터리 아래에 스택마다 디렉터리 하나, 기존 `docker-compose@<name>.service` systemd
유닛으로 구동합니다. krstream은 자체 감독 도구 대신 compose 파일과 멱등 스크립트
`scripts/deploy.sh`(pull, 마이그레이션, up, 헬스, 검증)를 제공하며, 호스트의 다른 스택은 건드리지
않습니다.

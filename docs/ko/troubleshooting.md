# 문제 해결

Language: [English](../en/troubleshooting.md) · [한국어](troubleshooting.md) · [Italiano](../it/troubleshooting.md)

백엔드부터 확인하세요. `/v1/health`가 초록색이 아니면 Kodi 쪽은 무엇도 맞을 수 없습니다.

```sh
curl -s -u '<admin-user>:<admin-password>' http://<host>:<port>/v1/health | python3 -m json.tool
```

| 증상 | 흔한 원인 | 조치 |
| --- | --- | --- |
| 연결 거부 / 타임아웃 | 컨테이너 미실행 또는 LAN에 포트가 게시되지 않음 | `docker compose ps`, 스택 유닛 상태 확인, compose의 포트 매핑 확인 |
| `/v1` 호출이 `401` | 자격 증명 누락, 또는 잘못된 API 키/비밀번호 | `X-Api-Key: <key>` 또는 HTTP Basic 전송. 백엔드 `/web`에서 자격 증명 생성·확인 |
| 헬스가 `status: degraded` | 어댑터 하나 이상에 `last_error`가 있거나 브레이커가 열려 있음 | 가려진 `last_error` 확인: HTTP 상태, 네트워크 오류, 파싱 오류. 파싱 오류라면 데이터가 아니라 어댑터를 고쳐야 합니다. API는 마지막 정상 카탈로그를 계속 제공합니다 |
| `last_poll`이 몇 시간 전 | 폴링이 스케줄되지 않았거나 프로세스가 반복 재시작 | `docker compose logs --tail=100`에서 부트스트랩 관리자를 만들지 못한 것 같은 시작 오류 확인 |
| 브레이커 `open` | 한 호스트에 대한 반복 실패 | 조치 없음: 쿨다운 후 half-open이 되고 첫 성공에 닫힙니다. 계속 열려 있으면 호스트가 차단 중 |
| `/v1/resolve`가 `Retry-After`와 함께 `503` | 호스트별 브레이커가 열려 있음 | 쿨다운을 기다린 뒤 다시 재생하세요. 새로 고칠 수 없는 URL은 내보내지 않습니다 |
| 같은 `503`에 소스의 응답이 적혀 있음, 예: `(direct: HTTP 403)` | 소스의 미디어 엣지가 이 네트워크를 거부했고, 풀에서도 경로를 증명하지 못함 | 카탈로그나 자격 증명의 문제가 아니라 차단된 미디어 레인입니다. 풀이 계속 탐색하도록 두거나, 신뢰하는 프록시를 `KRSTREAM_MEDIA_PROXY_URL`에 설정하세요. 이 거부는 엣지의 응답이지 빈 데이터베이스가 아닙니다 |
| `/v1/new?since=`가 `422` | 커서가 ISO-8601이 아니거나, `+00:00`의 `+`가 공백으로 해석됨 | 커서를 퍼센트 인코딩하거나(curl에서는 `--data-urlencode`), 오프셋 없이 `...Z`로 보내세요 |
| `/v1/new`가 비어 있음 | 빈 데이터베이스 또는 커서 이후 새 항목 없음 | `/v1/stats`로 행 수 확인. 애드온 설정에서 새 항목 커서 초기화 가능 |
| `/v1/new`가 오래된 항목을 반환 | 커서 초기화 또는 데이터베이스 재생성 | 볼륨 확인: 스택 재시작 후에도 데이터가 남아야 함 |
| `/v1/resolve`가 오류 | 소스 거부 또는 미디어 호스트가 우리 네트워크를 차단 | 아래 어댑터별 설명 참고 |
| 재생이 시작되다 끊김 | 플레이어가 쓰기 전에 해석 URL이 만료 | 해석 캐시를 짧게 유지. 애드온은 재생마다 다시 해석함 |
| DRM 스트림이 시작하자마자 끊김 | `inputstream.adaptive`가 비활성이거나 기기에 Widevine CDM이 없음 | inputstream 애드온을 켜고 `inputstreamhelper`가 CDM을 받게 하세요. 백엔드는 매니페스트와 라이선스 주소만 넘기며 DRM을 대리하지 않습니다 |
| Kodi에서 한글이 네모 상자 | 글꼴 팩이 기본 글꼴을 교체 | Kodi 기본 글꼴 복원, 또는 한글 지원 Noto 설치 |
| `zip으로 설치` 시 의존성 오류 | 옛 버전은 `script.module.requests`를 선언했습니다. 0.21.2부터는 아무것도 선언하지 않습니다 | 현재 릴리스의 zip을 다시 설치하세요. 외부 모듈은 필요 없습니다 |
| 애드온 목록에 **krstream installer**라는 두 번째 항목이 보임 | 0.28.0 릴리스가 임시로 별도 설치 프로그램 애드온을 배포했습니다 | 한 번 제거하고(애드온 → 내 애드온 → krstream installer → 제거) 현재 `krstream-installer.zip`을 설치하세요. 이 릴리스부터 zip은 krstream 하나만 설치합니다 |
| `zip으로 설치`가 실패하거나 Kodi가 이미 설치된 애드온이라고 함 | 같은 애드온이 이미 있어 Kodi가 그 폴더를 교체해야 하는데, Windows에서는 Kodi나 다른 프로그램이 파일을 잡고 있으면 실패합니다 | 먼저 krstream을 제거하고 Kodi를 재시작한 뒤 zip을 다시 설치하세요. Kodi의 `addons` 폴더에 쓰기 권한이 있는지(`C:\Program Files` 아래 설치는 권한이 필요하고, 포터블 설치는 필요 없음), 백신이나 OneDrive가 폴더를 잠그고 있지 않은지도 확인하세요 |
| `deploy.sh`가 `configuration error`로 멈춤 | 필수 변수가 없거나, 너무 짧거나, 예시 값 그대로 | 비밀 파일을 `.env.example`과 비교하세요. 메시지에 변수 이름이 나옵니다 |
| `deploy.sh`가 스택 유닛에 접근하지 못함 | `systemctl` 권한 부족 또는 `KRSTREAM_STACK_NAME`과 실제 유닛 이름 불일치 | 호스트가 그 유닛에 쓰는 권한으로 실행하거나 `--compose`를 넘기세요 |
| 목록은 되는데 재생만 바로 실패합니다 | 미디어 호스트는 어떤 지역에는 응답하고 우리 네트워크에는 무엇을 보내도 거부합니다 | `KRSTREAM_MEDIA_ROUTER=auto`를 그대로 두어 풀이 라우트를 공급하게 하거나, 운영자 프록시 `KRSTREAM_MEDIA_PROXY_URL`을 설정하세요. [미디어 라우팅](proxy-routing.md) 참조 |
| 해석된 주소를 브라우저나 그냥 플레이어에 붙여 넣으면 `401` | `/v1/resolve` 응답은 미디어 호스트가 기대하는 헤더를 함께 주며, 그 헤더는 요청한 클라이언트와 함께만 갑니다 | 주소만 붙여 넣지 말고 애드온으로 재생하세요 — resolve가 건네는 헤더를 적용합니다 |
| `/v1/health`의 풀이 한동안 비어 있습니다 | 발견 주기가 아직 돌지 않았거나 이 네트워크에서 목록에 못 닿습니다 | 호스트에서 `python -m krstream --discover-once`를 실행하세요. 목록과 규칙은 [미디어 라우팅과 프록시 풀](proxy-routing.md)에 있습니다 |
| 쓸 줄 알았던 프록시가 선택되지 않습니다 | 차단·은퇴·블랙리스트입니다 — 자동 항목은 TTL이 만료될 때까지, 운영자 항목은 설정된 동안입니다 | `/v1/stats`에서 풀, 차단, 블랙리스트를 보세요. 블랙리스트 자동 항목은 TTL(기본 하루)이 지나면 다시 후보가 됩니다 |
| 재생이 실패하고 `502` 상세에 `certificate has expired`가 있습니다 | 미디어 엣지가 이 박스가 받아들이지 않는 인증서를 내놓습니다. 출구 노드마다 다릅니다 | 기본값 `KRSTREAM_MEDIA_TLS_VERIFY=auto`가 그런 호스트를 검증 없이 다시 시도하고 여섯 시간 동안 기억합니다. 세 가지 모드는 [미디어 라우팅과 프록시 풀](proxy-routing.md)에 있습니다 |
| 죽은 주소가 계속 돌아옵니다 | TTL이 만료됐는데 목록이 여전히 그 주소를 싣습니다. 설계대로입니다 | 거슬리면 `KRSTREAM_PROXY_BLACKLIST`에 넣거나 `KRSTREAM_PROXY_BLACKLIST_MINUTES`를 낮추세요 |
| `deploy.sh`가 항목이 없다고 경고 | 첫 폴링이 실패했거나 소스가 비어 있음 | `/v1/health`와 `/v1/stats`가 이유를 보여 줍니다. 다음 폴링은 설정된 주기로 실행됩니다 |
| 애드온에 **설정(Configure)** 화면이 없거나 서비스 주소를 넣을 수 없습니다 | 0.18.0이 Kodi 21이 읽지 못하는 모양의 `settings.xml`을 실었습니다. Kodi는 설정을 하나도 읽지 않고 화면에는 아무 말도 하지 않습니다 | 애드온을 0.18.1 이상으로 업데이트하세요(실행할 때 스스로 업데이트합니다). 디버그 로그를 켜면 예전 증상은 `requested setting (backend_url) was not found`로 보입니다 |
| 첫 메뉴 전에 `ImportError: cannot import name 'UTC'` 또는 트레이스백 | 0.21.4 이전 빌드가 `datetime.UTC`를 가져왔는데, Windows용 Kodi에 포함된 Python에는 그 이름이 없습니다 | [애드온 페이지](install-addon.md)에서 현재 릴리스를 설치하세요. 가져오기 단계에서 실패한 빌드는 자체 업데이터에 도달하지 못하므로 첫 재설치는 직접 해야 하고, 그다음 버전부터는 다시 스스로 업데이트합니다 |

## 배포 확인

지원 경로는 `deploy.sh`이며 실행한 일을 출력합니다. 같은 확인을 직접 하려면:

```sh
curl -s -u '<admin-user>:<admin-password>' http://<host>:<port>/v1/health | python3 -m json.tool
curl -s -u '<admin-user>:<admin-password>' http://<host>:<port>/v1/stats
docker compose run --rm --no-deps backend python -m krstream --poll-once
```

마지막 명령은 동기로 폴링하고 어댑터마다 `seen`, `new`, `updated`가 담긴 JSON 한 줄을 출력합니다.
캐시 구간 안에서 두 번 실행하면 `new: 0`이며 아무것도 삽입하지 않습니다.

## 호스트에서는 열리는데 다른 기기에서는 열리지 않습니다

증상: 호스트에서 `curl http://127.0.0.1:8787/web/login`은 `200`인데, LAN이나 VPN 너머의 다른
기기에서는 타임아웃입니다. 같은 호스트의 다른 서비스는 응답합니다.

게시된 포트는 Docker의 것이므로, 다른 기기의 패킷은 호스트의 `FORWARD` 체인과 Docker가 컨테이너용으로
쓰는 브리지별 규칙을 지납니다. 컨테이너를 여러 번 다시 만들었거나 VPN 인터페이스용 `FORWARD` 규칙을
손으로 넣은 호스트는, 컨테이너가 루프백에서 게시 포트에 계속 응답하는데 다른 곳에서 온 패킷은 응답
없이 버려지는 규칙 집합이 될 수 있습니다. 백엔드는 출발지 주소를 보지 않습니다. API는 어느 주소에서든
익명 호출에 `401`로 답하고, 웹 페이지는 누구에게나 응답합니다.

코드가 아니라 호스트를 확인하십시오:

```sh
iptables -S FORWARD | head            # DROP 정책은 정상입니다. DOCKER-FORWARD와 DOCKER-BRIDGE를 보십시오
docker inspect -f '{{json .NetworkSettings.Ports}}' krstream-backend
KRSTREAM_ENV_FILE=<secrets-file> ./scripts/deploy.sh
```

컨테이너를 다시 만들면 브리지 규칙이 다시 설치되며, 그것이 해결책입니다. 호스트가 VPN도 돌린다면
정책을 넓히지 말고 그 인터페이스만 허용하십시오(`-A FORWARD -i <vpn-interface> -j ACCEPT`).
이런 변경 뒤에 의미 있는 시험은 다른 기기에서 하는 것입니다:

```sh
curl -i -m 8 http://<host>:<port>/web/login     # 200과 로그인 폼을 기대합니다
```

## 다른 기기에서 웹 인터페이스가 열리지 않습니다 {#web-from-another-device}

세션 없이 응답하는 페이지는 `/web/login` 하나뿐입니다. `/web`는 그곳으로 넘기고 `/v1/*`는 자격
증명을 요구합니다. 그래서 서비스에 도달한 요청은 언제나 답을 받습니다 — 로그인 폼이거나 `401`이며,
브라우저 타임아웃이 되지는 않습니다. 열리지 않는 기기에서 경로를 직접 확인하십시오:

```sh
curl -i -m 8 http://<address>:<port>/web/login
```

- 로그인 폼과 함께 `200`: 서비스에 도달합니다. 브라우저에 입력한 주소가 그 기기에서 라우팅되는
  주소가 아니었습니다.
- `/web/login`은 `200`인데 `/v1/health`가 `401`: 정상입니다. API는 익명 호출을 설계상 거부합니다.
- 타임아웃 또는 *connection refused*: 그 기기에서 그 주소로 가는 경로가 없습니다. 백엔드가 바꿀 수
  있는 문제가 아닙니다.

어떤 주소를 입력할지는 경로에 따라 다르고, 로그인 페이지가 실제로 사용한 주소를 보여 줍니다:

| 있는 곳 | 입력할 주소 |
| --- | --- |
| 같은 호스트 | `http://127.0.0.1:<port>` |
| LAN | 호스트의 LAN 주소, `http://<lan-ip>:<port>` |
| VPN 너머 | VPN이 호스트에 준 주소 — VPN이 LAN 서브넷을 라우팅하지 않는다면 LAN 주소가 아니라 터널 주소 |
| 리버스 프록시 너머 | 프록시가 서비스하는 공개 이름, 예: `https://krstream.example.org` |

LAN 서브넷을 싣지 않는 전체 터널 VPN이, 박스는 살아 있는데 LAN 주소가 응답하지 않는 흔한 이유입니다.
터널 주소를 쓰거나 프로필의 `AllowedIPs`에 LAN 서브넷을 추가하십시오. `/web/login`이 열리는 주소가
애드온에 붙여 넣을 주소입니다.

리버스 프록시 뒤에서는 원래 `Host`를 보존하고(`ProxyPreserveHost On`, `proxy_set_header Host
$host`) `X-Forwarded-Proto`를 보내십시오. 프록시가 `Host`를 바꾼다면 `KRSTREAM_PUBLIC_URL`을
공개 주소로 고정해 대시보드가 올바른 주소를 알려 주게 하십시오. compose 파일은 포트를 모든
인터페이스에 게시하므로, VPN에서만 도달하지 않는 문제는 라우팅이지 서비스가 아닙니다.

백엔드를 인터넷에 노출하는 것은 운영자의 결정입니다. API는 익명 호출을 거부하지만 웹 인터페이스와
모든 계정이 그 한 포트 뒤에 있습니다. 필요하지 않다면 라우터에서 포트를 닫아 두십시오.

## 목록은 되는데 재생만 바로 실패합니다

목록과 재생은 서로 다른 곳에서 응답합니다. 목록 호스트는 이 네트워크에 응답하지만, 미디어 호스트는 어떤
지역은 응답하고 어떤 지역은 거부하며, 헤더·유저 에이전트·쿠키·TLS 형태나 소스 자기 플레이어가 보내는 그
헤더들까지 아무것도 바꾸지 못합니다 (출처 행렬과 거부 예시는
[dotoritv 스파이크 보고서](spike-dotoritv.md)에 있습니다). DNS가 원인이 아닙니다 — 어떤 resolver로
물어봐도 같은 답이고, 결정은 미디어 호스트가, 묻는 쪽의 주소를 보고 내립니다.

그래서 고장은 요청을 미디어 호스트가 응답하는 곳에서 나오게 하는 것입니다. 레인별로 지정하는 것은
없습니다: 라우터를 기본값(`KRSTREAM_MEDIA_ROUTER=auto`, 풀이 경로를 공급)으로 두거나 운영자 자신의
프록시를 지정한 뒤 재시작하면:

```sh
KRSTREAM_MEDIA_ROUTER=auto
# 또는: KRSTREAM_MEDIA_PROXY_URL=http://<proxy-host>:<proxy-port>
```

`POST /v1/resolve`는 소스 자신의 주소와 함께 플레이어가 써야 할 `proxy`를 답하고(`"via":
"proxy:sticky"`), 애드온은 그 경로를 그 클릭을 위해 빌립니다. Kodi는 한 스트림에 네트워크 스택을 둘
쓰므로, 애드온은 그 경로를 Kodi의 전역 프록시 설정과 플레이어용 `http_proxy` 두 곳에 모두 쓰고, 애드온의
다음 시작 때 둘 다 돌려놓습니다.

플레이어가 경로를 받지 못했다는 증상은 `kodi.log`에 이렇게 나옵니다:

```
[krstream 0.21.0] resolve ok for dotoritv (a497782) proxy:sticky
error <general>: OpenDemuxStream - Error creating demuxer
```

이 두 줄이 함께 있으면 재생 목록은 경로를 통해 돌아왔는데 미디어는 그렇지 않았다는 뜻입니다. 플레이어에
프록시가 없었던 것입니다. 애드온이 0.21.0 이상인지(그 이전 버전은 ffmpeg가 무시하는 Kodi 설정만
빌렸습니다), 애드온의 `use_proxy` 설정이 켜져 있는지, 로그에
`proxy handed to the player: <host>:<port>` 줄이 있는지 확인하십시오. 여기서 캐시에서 내주는 것은
없습니다 — 경로가 응답받는 지역에 없으면 재생은 실패하고, 마땅히 그렇게 소리 납니다.

로그가 대신 이렇게 말한다면

```
[krstream 0.21.2] route did not play for dotoritv (a497782): proxy:sticky 203.0.113.7:8080
```

경로는 건네졌고 재생기 아래에서 죽은 것입니다. 애드온이 서비스에 다음 재생 경로를 물어 그것을
건넸으므로 할 일은 없습니다. 메시지는 모든 경로가 실패했을 때만 나타나며, 시도한 경로를 나열합니다.

## 한국어 제목이 빈 네모로 보입니다

Kodi는 목록 글자를 스킨 폰트로 그리는데, Estuary의 `NotoSans-Regular.ttf`에는 한글 글리프가 없습니다.
한국어 언어 팩은 번역만 추가할 뿐 폰트를 넣지 않습니다. 애드온 쪽에서는 해결할 수 없고, Kodi 21에는
글자 단위 대체도 없습니다 — 한 라벨이 쓰는 폰트가 그 라벨의 모든 글자를 모두 담아야 합니다.

Estuary는 라틴 문자 외 텍스트용 폰트셋을 이미 갖추고 있습니다. 인터페이스에서 **Arial 기반**으로
보이는 것을 고르고 Kodi를 재시작하면 됩니다. Kodi가 함께 배포하는 전체 유니코드 폰트를 가리키므로,
한글과 기본 폰트가 가진 라틴 문장 부호(스킨 라벨의 구분 기호 포함)를 모두 그립니다. 경로는
**설정 → 인터페이스 → 스킨 → 글꼴**입니다.

`scripts/kodi-skin-font.sh`는 Kodi의 JSON-RPC로 같은 선택을 하므로 리모컨 없이 적용할 수 있습니다.
Kodi가 도는 기기에서 직접 실행하세요(LibreELEC에서는 `/storage`만 쓰기 가능):

```sh
curl -fsSLO https://raw.githubusercontent.com/blastbeng/krstream/main/scripts/kodi-skin-font.sh
sh kodi-skin-font.sh --restart
```

JSON-RPC 자격 증명은 실행 시 기기에서 읽으며, 출력에도 커밋에도 들어가지 않습니다. 스크립트는 반복
실행해도 안전합니다. 이전 방식이 `<kodi-home>/addons/skin.estuary`에 사용자 스킨 복사본을 남겼다면
`--remove-legacy-skin-copy`로 지울 수 있고, 기기는 기본 스킨과 이 설정으로 돌아갑니다.

스킨을 한글 전용 폰트로 바꾸지 마세요. 한국어는 보이기 시작하지만 문장 부호가 반대쪽으로 깨집니다 —
정렬 줄은 필드를 `∙`(U+2219)로 구분하는데 Noto Sans KR 빌드에는 그 글자가 없어서, 빈 네모가 "정렬:"
옆으로 옮겨질 뿐입니다. 직접 폰트를 설치한다면 **TrueType(`.ttf`)**이어야 합니다. Kodi 21은 OpenType
`.otf`를 오류 없이 열고는 아무 글자도 그리지 않습니다. 그리고 **Regular(400) 정적** 빌드여야 합니다.
가변 폰트는 기본 인스턴스(Noto Sans KR은 Thin)로 그려져 화면 전체가 너무 가늘어집니다.

## 어댑터별 참고

**dotoritv 소스.** 목록, 검색, 새 항목 피드는 동작합니다. 해석은 실패할 수 있습니다. 미디어 호스트가
미디어 접두사 아래 모든 경로를 우리 네트워크에서 거부하기 때문이며, 리졸버의 버그가 아니라 이
네트워크에서의 소스 특성입니다. 근거는 [스파이크 보고서](spike-dotoritv.md)에 있습니다. 선택지는
다른 네트워크, 또는 이 어댑터를 목록 전용으로 쓰는 것입니다.

**Viki.** 탐색, 검색, 새 항목 피드만 제공하며 재생은 설계상 구현하지 않아, 이 레인의 해석 요청은 501로
답합니다. API가 `invalid app`을 반환하기 시작하면 어댑터에 내장된 공개 클라이언트 id가 업스트림에서
교체된 것이므로 [설정](configuration.md)에서 적힌 대로 어댑터 모듈에서 고치세요: 공개
클라이언트 id이지 시크릿이 아니고, 시크릿 파일에 사는 값이 아닙니다.

**kiwidisk.** 보류 상태입니다. 운영자가 유료 등급을 결제하고 스텁을 구현하기 전까지 헬스에 `disabled`로
나타나는 것이 정상입니다.

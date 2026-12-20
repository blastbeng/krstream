# 빠른 시작

Language: [English](../en/quick-start.md) · [한국어](quick-start.md) · [Italiano](../it/quick-start.md)

이 문서는 저장소를 클론한 상태에서 `/v1/health`에 응답하고 실제 소스에서 데이터베이스를 채우는
백엔드, 그리고 그 API를 탐색하는 Kodi 애드온까지 안내합니다. 백엔드 단계는 Kodi를 건드리기 전에
`curl`과 `python3`로도 검증할 수 있습니다.

## 준비물

- 직접 관리하는 Docker 호스트. 문서화된 경로는 LAN이며, 터널이나 포트 포워딩은 없습니다.
  운영자는 자신의 리버스 프록시를 통해 JSON API를 HTTPS 이름 하나로 공개할 수 있습니다. 이 경우
  인터넷 자격 증명은 API 키이며, 사용자 이름과 비밀번호는 LAN/VPN 전용입니다
  ([계정](accounts.md) 참고).
- 호스트의 스택 디렉터리 아래에 스택마다 디렉터리 하나, 기존 `docker-compose@<name>.service`
  systemd 유닛으로 구동. krstream은 자체 감독 방식을 만들지 않고 이 관례를 따릅니다.
- Docker 24 이상과 compose 플러그인, `git`, 그리고 호스트의 `curl` 또는 `python3`.
- Kodi 박스에서 접근 가능한 호스트의 빈 포트, 예: `8080`.
- LibreELEC x86_64 또는 Android의 Kodi 21 "Omega"에
  [설치 프로그램](install-from-installer.md)으로 애드온을 설치합니다. 그 뒤에는 스스로 최신 상태를
  유지합니다.

## 단계

1. **스택 배치.** Docker 호스트의 전용 스택 디렉터리에 저장소를 두고 그 자리에서 갱신합니다.
   파일을 복사해 옮기지 않고 pull로 업데이트합니다.

    ```sh
    cd <stacks-dir>/krstream
    git pull --ff-only
    ```

2. **비밀 파일 생성.** 저장소 밖에 만들어 git에 들어가지 않게 합니다. 저장소에는 자리표시자만
   둔 `.env.example`이 있고, 실제 값은 여기에만, 권한 600으로 둡니다.

    ```sh
    install -d -m 700 <secrets-dir>/krstream
    install -m 600 /dev/null <secrets-dir>/krstream/krstream.env
    ${EDITOR:-vi} <secrets-dir>/krstream/krstream.env
    ```

    최소한 다음 값이 필요합니다.

    - `KRSTREAM_ADMIN_USERNAME` / `KRSTREAM_ADMIN_PASSWORD` — 첫 부팅에서 만들어지는 첫 관리자.
      기본값 `admin` / `admin`은 서비스가 다른 사람에게 닿기 전에 바꾸십시오. 이 값은 저장소에
      절대 커밋하지 않습니다.
    - `KRSTREAM_PORT` — LAN 포트. 다른 포트가 필요하지 않으면 `8080`.

    이게 전부입니다. 소스 주소는 설정이 아닙니다. 모든 어댑터가 런타임에 웹에서 현재 주소를 스스로
    찾으므로([소스 주소는 어디에서 오는가](configuration.md)),
    소스가 프론트를 회전해도 채울 값이 없습니다.

    나머지는 기본값으로 동작합니다. [설정](configuration.md)을 참고하세요. `deploy.sh`가 이 파일을
    직접 읽고(`KEY=VALUE` 줄만, 셸 실행 없음) 필요하면 권한을 600으로 조정합니다.

3. **배포.** 멱등 명령 하나: 저장소 pull, 게시된 이미지 pull, 마이그레이션, 기동, 헬스 대기, 첫
   폴링이 행을 넣을 때까지 대기. 두 번 실행해도 같은 상태가 되고 중복이 생기지 않습니다.

    ```sh
    KRSTREAM_ENV_FILE=<secrets-dir>/krstream/krstream.env ./scripts/deploy.sh
    ```

    컨테이너가 실행하는 이미지는 파이프라인이 게시하는 것입니다 — `ghcr.io/blastbeng/krstream-backend`, 떠 있는
    `latest` 태그 — `KRSTREAM_IMAGE`로 버전을 고정하지 않는 한 그렇습니다. 호스트는 이미지를
    빌드하지 않습니다. 배포되는 모든 버전은 CI에서 나옵니다.

    스택이 `docker-compose@<name>.service` 유닛으로 구동된다면 `KRSTREAM_STACK_NAME=<name>`을
    추가하세요. 그러면 `deploy.sh`가 `docker compose up` 대신 그 유닛을 재시작합니다. 다른 플래그는
    `--help`에 있습니다.

4. **웹에서 로그인하고 자격 증명 만들기.** `http://<host>:<port>/web`에서 부트스트랩 관리자로
   로그인합니다. 모든 Kodi 박스는 LAN이든 외부든 인증해야 합니다. 대시보드에서 만든 API 키, 또는
   승인된 계정의 사용자 이름과 비밀번호를 씁니다. 새 계정은 `/web/register`에서 가입하고 관리자
   승인을 기다립니다. [계정과 웹 인터페이스](accounts.md)를 참고하세요.

5. **헬스와 카탈로그 확인.** Kodi 박스와 똑같이 인증합니다. HTTP Basic 또는 API 키입니다:

    ```sh
    curl -s -u '<admin-user>:<admin-password>' http://<host>:<port>/v1/health | python3 -m json.tool
    curl -s -u '<admin-user>:<admin-password>' http://<host>:<port>/v1/stats
    curl -s -u '<admin-user>:<admin-password>' http://<host>:<port>/v1/categories
    curl -s -u '<admin-user>:<admin-password>' -G --data-urlencode "q=테이블" \
        http://<host>:<port>/v1/search
    # 대시보드에서 만든 키를 쓴다면:
    curl -s -H "X-Api-Key: <key>" http://<host>:<port>/v1/stats
    ```

    `q=`와 `since=`에는 `--data-urlencode`(또는 퍼센트 인코딩)를 쓰세요. 타임스탬프의 `+`는 그대로
    보내면 공백으로 해석됩니다.

6. **애드온 설치.** 첫 실행에서 짧은 설정 마법사가 열립니다. 언어를 고르고 백엔드 base URL
   (`http://<host>:<port>`)을 입력한 뒤, 원하면 인증 — API 키(LAN 및 인터넷) 또는 사용자
   이름과 비밀번호(LAN 전용) — 을 넣고 연결을 확인합니다. 이후 변경은 애드온 설정에서 합니다.
   [Kodi 애드온 설치](install-addon.md)를 따르세요.

## 오늘 기준 "정상"의 의미

- `/v1/health`가 `ok`를 반환하고 어댑터에 `last_ok_at`이 있으며 `/v1/stats`에 행이 있습니다.
- 첫 폴링이 데이터베이스를 채우고, 같은 폴링을 반복하면(`--poll-once` 두 번, 또는 다음 예약 실행)
  `new: 0`이며 중복 행이 생기지 않습니다.
- `/v1/new`는 `first_seen_at`이 커서 이후인 항목을 반환하며, 현재 실제 카탈로그에는 최근 24시간 내
  공개된 항목이 있습니다.
- `POST /v1/resolve`는 URL과 함께, 직접 소스라면 `is_direct: true`를 반환합니다. 그 URL이 재생되는지는
  미디어 호스트에 달려 있습니다. 일부 네트워크에서는 미디어 경로 전체에 `403`을 반환하며, 이는
  [스파이크 보고서](spike-dotoritv.md)에 기록되어 있습니다. 거부는 숨기지 않고 드러내며, 오래된
  링크로 대체하지 않습니다.
- 목록에서 재생을 누르면 그 클릭이 해석되어 플레이어로 넘겨집니다: 소스가 요구한 조건과 함께 URL을
  넘기거나, DRM 응답이라면 매니페스트와 라이선스 주소를 `inputstream.adaptive`로 넘깁니다. 소스가
  나열한 자막은 그대로 첨부합니다.
- 스택을 재시작해도 데이터가 남고, 네트워크가 끊기면 호스트별 서킷 브레이커가 열리며 서비스는
  크래시 루프 대신 `status: degraded`로 `/v1/health`에 계속 응답합니다.

## 다음 문서

- [설정](configuration.md) — 엔드포인트, 어댑터, 폴링 주기, 토큰.
- [아키텍처](architecture.md) — 왜 컨테이너 하나와 SQLite 파일 하나인지.
- [문제 해결](troubleshooting.md) — 헬스가 정상이 아니거나 API가 호출을 거부할 때.

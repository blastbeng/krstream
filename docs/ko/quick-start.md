# 빠른 시작

Language: [English](../en/quick-start.md) · [한국어](quick-start.md) · [Italiano](../it/quick-start.md)

!!! warning "예정된 흐름"
    백엔드 컨테이너와 `scripts/deploy.sh`는 로드맵 4단계에서, 애드온 zip은 5단계에서 나옵니다.
    이 문서는 저장소가 향하는 정상 경로를 설명하며, 현재 `main`에서는 실행되지 않습니다.
    [상태](index.md#_1)를 참고하세요.

## 준비물

- 직접 관리하는 Docker 호스트. 모든 것은 LAN 전용입니다. 공개 도메인, 터널, 포트 포워딩은 없습니다.
- 호스트의 스택 디렉터리 아래에 스택마다 디렉터리 하나, 기존 `docker-compose@<name>.service`
  systemd 유닛으로 구동. krstream은 자체 감독 방식을 만들지 않고 이 관례를 따릅니다.
- LibreELEC x86_64 또는 Android의 Kodi 21 "Omega". 두 플랫폼 모두 같은 애드온 zip을 씁니다.
- Kodi 박스에서 접근 가능한 호스트의 빈 포트, 예: `8080`.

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

    최소한 `KRSTREAM_API_TOKEN`(길이가 긴 임의 문자열, 가구당 공유 토큰 하나)이 필요합니다.
    [설정](configuration.md)을 참고하세요.

3. **배포.** 멱등 명령 하나: pull, 마이그레이션, compose up, 헬스 대기, 검증. 두 번 실행해도 같은
    상태가 되고 중복이 생기지 않습니다.

    ```sh
    ./scripts/deploy.sh
    ```

4. **헬스 확인.** LAN의 아무 기기에서:

    ```sh
    curl -s -H "Authorization: Bearer <token>" http://<host>:<port>/v1/health
    ```

    정상 응답에는 각 어댑터, 마지막 성공 폴링, 서킷 상태가 나옵니다. 첫 폴링이 데이터베이스를
    채우며, 커밋된 파일에서 초기 데이터를 넣지 않습니다.

5. **애드온 설치 후 백엔드 주소 설정.** 백엔드 base URL을 `http://<host>:<port>`로 지정합니다.
   [Kodi 애드온 설치](install-addon.md)를 따르세요.

6. **"마지막 방문 이후 새 항목" 열기.** 처음에는 마지막 폴링 결과 전체가 보이고, 이후에는 지난 방문
   이후 새로 나타난 항목만 보입니다.

## "정상"의 기준

- `/v1/new`가 최근 24시간 내 공개된 에피소드를 하나 이상 반환합니다.
- `POST /v1/resolve`가 브라우저 없이 평범한 HTTP 클라이언트에서 `ffprobe`로 열리는 URL을 반환합니다.
- 스택을 재시작해도 데이터가 남고, 네트워크를 2분 끊으면 호스트별 서킷 브레이커가 열렸다가 다시
  닫히며 크래시 루프가 없습니다.

# Kodi 애드온 설치

Language: [English](../en/install-addon.md) · [한국어](install-addon.md) · [Italiano](../it/install-addon.md)

!!! note "zip은 어디서 오나요"
    0.5.0부터 모든 릴리스에 `plugin.video.krstream-<version>.zip`이 첨부됩니다. CI가 테스트를
    통과한 커밋에서 그대로 빌드한 파일입니다. Kodi가 알아서 업데이트하게 하려면
    [저장소에서 설치](install-from-repository.md)를 쓰세요.

애드온은 얇은 클라이언트입니다. 카탈로그도 데이터베이스도 저장하지 않으며, 표시하는 모든 것은
HTTP로 백엔드에서 가져옵니다.

## 시작 전 확인

- 같은 네트워크에서 백엔드가 응답해야 합니다: `http://<host>:<port>/v1/health`가 JSON을 반환해야
  합니다.
- Kodi 21 "Omega". Android는 Play 스토어 버전, LibreELEC는 21.x 이미지.
- 애드온은 `requests`를 사용합니다. 설치 중 `script.module.requests` 의존성 오류가 나면 해당 모듈
  패키지를 애드온 저장소에서 먼저 설치한 뒤 krstream을 다시 설치하세요. zip에는 컴파일된 코드가
  들어가지 않습니다.

## zip으로 설치

1. [Releases](https://github.com/blastbeng/krstream/releases)에서
   `plugin.video.krstream-<version>.zip`을 내려받아 Kodi가 읽을 수 있는 곳에 둡니다. Android는
   `Download` 폴더, LibreELEC는 박스가 접근 가능한 공유 폴더면 됩니다.
2. Kodi에서 **설정 → 시스템 → 애드온**으로 가서 **알 수 없는 출처**를 켭니다(한 번만).
3. **애드온 → zip 파일로 설치**에서 zip을 선택하고 설치 완료 알림을 기다립니다.
4. **애드온 → 프로그램 애드온 → krstream → 설정**을 엽니다.

## 백엔드 지정

| 설정 | 값 | 비고 |
| --- | --- | --- |
| 백엔드 base URL | `http://<host>:<port>` | 끝 슬래시는 없어도 됩니다. 노트북이 아니라 Kodi 박스에서 접근 가능해야 합니다. |
| API 토큰 | `KRSTREAM_API_TOKEN` 값 | 백엔드에서 토큰을 끈 경우에만 비워 둘 수 있으며, 권장하지 않습니다. |
| 캐시 TTL | 초, 기본 `300` | 메뉴 목록을 백엔드에 다시 묻기 전까지 재사용하는 시간. |
| 새 항목 페이지 크기 | 기본 `50` | "마지막 방문 이후 새 항목"에서 요청당 보여 줄 개수. |
| 언어 | 기본 `auto` | 애드온 자신의 메뉴와 알림에 쓰는 언어. `auto`는 Kodi 인터페이스 언어를 따르고, 그 밖에 대해서는 영어로 돌아갑니다. `en`, `ko`, `it`으로 고정할 수 있습니다. |

## 동작 확인

1. **krstream → 소스**를 엽니다. `/v1/health`가 보고하는 대로 모든 어댑터 상태가 보여야 합니다. 목록이
   비어 있으면 애드온이 백엔드에 닿지 못한 것입니다 — [문제 해결](troubleshooting.md)을 보세요.
2. **카테고리**에서 하나를 고르고 시리즈와 에피소드를 엽니다. 애드온은 그 순간 백엔드에 스트림 해석을
   요청하며, 예전에 저장된 URL을 재생하지 않습니다.
3. 한국어 제목이 한국어로 보여야 합니다. Kodi 기본 Estuary 글꼴(Noto Sans)에는 라틴·그리스·키릴
   문자만 있고 한글이 없어서, 기본 설치에서는 한국어 라벨이 빈 네모로 보입니다. 애드온이 스킨 글꼴을
   바꿀 수는 없으므로 [문제 해결](troubleshooting.md)의 호스트 쪽 해결 방법을 쓰세요.

## Android 참고

- 파일 선택기는 샌드박스 보기에서 시작합니다. zip을 먼저 `Download/`에 넣고 **외부 저장소 →
  Download**를 선택하세요.
- 파일 관리자의 "Kodi로 열기"로 설치하지 마세요. 그 경로는 의존성 검사를 건너뜁니다.

## 제거

**애드온 → krstream → 제거**는 애드온과 설정을 지웁니다. 백엔드 데이터는 그대로입니다. 데이터베이스는
Kodi 박스가 아니라 컨테이너 볼륨에 있습니다.

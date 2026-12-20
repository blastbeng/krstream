# 설치 프로그램으로 설치

Language: [English](../en/install-from-installer.md) · [한국어](install-from-installer.md) · [Italiano](../it/install-from-installer.md)

`krstream-installer.zip`은 krstream이 배포하는 **유일한 Kodi 아티팩트**이며, 그 자체가
애드온입니다. zip 하나, 애드온 하나, 이름은 **krstream**입니다. 가장 최근
[릴리스](https://github.com/blastbeng/krstream/releases)에 첨부되고 아래의 탐색 가능한 디렉터리에도
올라갑니다. 설치할 때 아무것도 내려받지 않습니다. 애드온 전체가 zip 안에 있으므로 상자의 네트워크가
쓸 만하지 않아도 설치가 됩니다. 그때부터 애드온은 Kodi가 시작될 때와 열 때마다 스스로 업데이트합니다.
따로 설치하거나 구독할 것은 없습니다.

## 릴리스에 들어 있는 것

| 자산 | 무엇인가 |
| --- | --- |
| `krstream-installer.zip` | krstream 애드온 전체 |
| `krstream-installer.zip.sha256` | 내려받은 파일을 검증하는 체크섬 |
| `version.txt` | 애드온의 자체 업데이트 확인이 읽는 버전 |

직접 내려받기 주소는
`https://github.com/blastbeng/krstream/releases/latest/download/krstream-installer.zip`입니다.
모든 산출물은 해당 태그를 위해 CI가 만들며, 손으로 빌드하는 경로는 없습니다.

## 설치

1. `krstream-installer.zip`을 내려받아 Kodi가 읽을 수 있는 곳에 둡니다. Android는 `Download`
   폴더, LibreELEC은 상자가 볼 수 있는 공유 폴더면 됩니다. 터미널을 선호하면 위의 직접 주소를
   `curl -L -O`로 받으세요.
2. Kodi에서 **설정 → 시스템 → 애드온**을 열고 아직 묻지 않았다면 **알 수 없는 소스**를 켭니다.
3. **애드온 → zip 파일로 설치**에서 `krstream-installer.zip`을 고르고 알림이 뜰 때까지 기다립니다.
   Kodi는 설치한 애드온의 이름을 알려 줍니다. krstream입니다.
4. 애드온 목록에서 **krstream**을 엽니다. 설치는 이것으로 끝이며, 내려받은 것은 없습니다.
5. 첫 실행에서 설정 마법사가 언어, 백엔드 주소와 원하면 자격 증명을 묻고 연결을 확인합니다.
   자세한 내용은 [Kodi 애드온 설치](install-addon.md)에 있습니다.

애드온에는 모듈 의존성이 없습니다. Kodi가 함께 배포하는 파이썬 표준 라이브러리만 쓰므로, 설치가
성공하는 데 필요한 다른 저장소나 모듈은 없습니다.

## 탐색 가능한 디렉터리에서 바로 설치

Kodi의 **zip 파일로 설치**는 HTTPS 디렉터리를 직접 둘러볼 수 있습니다. 그래서 같은 파일을 문서
사이트의 고정 주소에도 올려 둡니다.

`https://blastbeng.github.io/krstream/repo/`

1. Kodi에서 **설정 → 파일 관리자 → 소스 추가**를 열고 **<없음>**을 골라
   `https://blastbeng.github.io/krstream/repo/`를 입력한 뒤 `krstream` 같은 이름을 붙입니다.
2. **애드온 → zip 파일로 설치 → krstream → krstream-installer.zip**을 고른 뒤, 위 **설치** 절의
   4단계부터 이어서 진행합니다.

이 디렉터리에는 zip과 그 `.sha256`만 들어 있으며, 체크섬을 검증한 뒤 가장 최근 릴리스에서 그대로
복사한 것입니다. 그 앞에는 웹 서버가 폴더를 보여 줄 때와 같은 평범한 디렉터리 목록 한 장이 있을
뿐입니다. 파일 하나를 비추는 거울일 뿐이며, 두 번째 빌드도 Kodi 저장소도 아닙니다. Kodi가 여기에
구독하지 않고, 이 안의 무엇도 애드온을 업데이트하지 않으며, 카탈로그도 제공하지 않습니다. 버전
페이지는 없습니다. 버전과 sha256, 변경 내역은 릴리스 페이지에 적혀 있습니다. 업데이트는 지금처럼
GitHub 릴리스를 읽는 애드온 자체 업데이터가 맡고([애드온이 스스로 업데이트하기](self-update.md)),
릴리스 내려받기를 읽을 수 없을 때만 이 거울 파일을 사용합니다.

## 이 zip이 무엇이고 무엇이 아닌지

- 이 zip이 곧 애드온입니다. `addon.xml`을 가진 `plugin.video.krstream` 폴더 하나가 맨 위에 있으며,
  Kodi가 어느 애드온 zip에서나 기대하는 바로 그 트리입니다. Kodi의 애드온 관리자가 평소처럼
  설치하고, 목록에는 **krstream** 하나만 보입니다.
- 두 번째 애드온을 담는 운반체도, Kodi 저장소도 아닙니다. 열어야 할 부트스트랩도, 동봉 페이로드도,
  구독할 카탈로그도, Kodi 애드온 관리자를 거치는 업데이트 경로도 없습니다.
- 설치할 때 아무것도 내려받지 않습니다. 애드온이 zip 안에 있으므로 네트워크가 없는 상자에서도 온전히
  설치됩니다.

## 내려받은 파일 검증

```sh
sha256sum krstream-installer.zip
```

출력을 같은 릴리스의 `.sha256` 자산과 비교하세요. 다르면 다시 내려받으세요. 손상된 zip은 절대
설치되지 않습니다.

## 예전 저장소를 이미 설치했다면

0.25.8까지는 Kodi 저장소(`repository.krstream`)를 배포했습니다. 그 경로는 이제 없습니다. 더 이상
존재하지 않는 카탈로그를 Kodi가 찾지 않도록 예전 저장소 항목을 제거하세요.

**애드온 → 내 애드온 → 애드온 저장소 → krstream repository → 제거.**

krstream 애드온 자체는 남겨 두고, 위 방법대로 `krstream-installer.zip`을 한 번 덮어 설치하세요.
그 뒤로는 스스로 최신 상태를 유지합니다.

그다음은 평소처럼 [문제 해결](troubleshooting.md)과 [FAQ](faq.md)를 보세요. 접근하는 콘텐츠의
저작권 책임은 사용자 본인에게 있습니다.

# 설치 프로그램으로 설치

Language: [English](../en/install-from-installer.md) · [한국어](install-from-installer.md) · [Italiano](../it/install-from-installer.md)

`https://blastbeng.github.io/krstream/repo/`는 Kodi 파일 소스이며 **파일 하나**만 들어 있습니다:
`krstream-installer.zip`. Kodi 저장소가 아니고 읽을 카탈로그도 없습니다. 이 zip은 krstream과 같은
애드온 id를 가진 작은 부트스트랩으로, GitHub에서 현재 릴리스를 내려받아 `sha256`을 확인하고 설치한 뒤
애드온에 넘깁니다. 그때부터 애드온은 Kodi가 시작될 때와 애드온을 열 때마다 스스로 업데이트합니다. 따로
설치하거나 구독할 것은 없습니다.

## 들어 있는 것

| 경로 | 설명 |
| --- | --- |
| `krstream-installer.zip` | 현재 릴리스를 설치하는 부트스트랩 |
| `index.html` | GitHub Pages에는 폴더 목록이 없어서 Kodi가 읽는 디렉터리 목록 |

이 경로는 문서 워크플로가 다시 만들기 때문에 설치 프로그램은 항상 가장 최근에 공개된 릴리스를
가리킵니다. 릴리스 자체는 [Releases](https://github.com/blastbeng/krstream/releases) 페이지에 있는
CI 산출물이며, 손으로 만드는 것은 없습니다.

## 소스 추가

Kodi는 이 경로를 WebDAV로 탐색하지 않습니다. GitHub Pages가 `PROPFIND`에 `405`로 답하기 때문에,
Kodi는 `index.html`을 평범한 디렉터리 목록으로 읽습니다. 링크 텍스트와 링크 대상이 같을 때만 항목으로
인정하며, 생성되는 페이지는 그 규칙을 따릅니다.

1. Kodi에서 **파일 관리자 → 소스 추가**를 엽니다.
2. **<없음>**을 선택하고 주소를 **끝의 슬래시까지** 그대로 입력합니다:
   `https://blastbeng.github.io/krstream/repo/`.
3. 이름은 `krstream` 정도면 충분합니다. 확인합니다.
4. **설정 → 시스템 → 애드온**에서 Kodi가 아직 묻지 않았다면 **알 수 없는 소스**를 켭니다.

## 설치

1. **애드온 → zip 파일로 설치 → krstream**에서 `krstream-installer.zip`을 선택합니다.
2. **krstream**을 한 번 엽니다. 부트스트랩이 릴리스를 내려받아 검증하고 자신을 전체 애드온으로
   바꿉니다. 그때 보이는 메뉴가 실제 메뉴입니다. Kodi가 설치 프로그램의 서비스를 이미 시작했다면 이
   단계는 지난 시작 때 끝났습니다.
3. 첫 실행에서 [Kodi 애드온 설치](install-addon.md)에 설명된 대로 백엔드 주소를 지정합니다.

애드온에는 모듈 의존성이 없습니다. Kodi가 함께 제공하는 파이썬 표준 라이브러리로 동작하므로, 설치가
성공하는 데 다른 저장소가 있어야 하지 않습니다.

## 예전 저장소를 이미 설치했다면

0.25.8까지는 Kodi 저장소(`repository.krstream`)를 배포했습니다. 그 경로는 이제 없습니다. Kodi가 더
이상 존재하지 않는 카탈로그를 찾지 않도록 예전 저장소 항목을 제거하세요:

**애드온 → 내 애드온 → 애드온 저장소 → krstream repository → 제거.**

krstream 애드온 자체는 그대로 두세요. 새 릴리스는 이 설치 프로그램 경로를 담은 버전이 실행되는 다음
시작이나 열기에서 기존 애드온 위에 설치됩니다. 아직 예전 버전이라 업데이트를 거부한다면
`krstream-installer.zip`을 한 번 직접 덮어 설치하면 새 경로로 들어옵니다.

## zip을 직접 쓰고 싶다면

[Releases](https://github.com/blastbeng/krstream/releases) 페이지나 추가한 소스에서
`krstream-installer.zip`을 내려받아 **zip 파일로 설치**로 설치하고 krstream을 한 번 여세요. 설정과
재생 상태는 유지됩니다. 설치 프로그램은 애드온 디렉터리 위에 릴리스를 씁니다.

## 소스가 비어 보일 때

- 아무것도 나오지 않는 소스는 위의 디렉터리 목록 규칙 때문입니다. 소스를 지우고
  `https://blastbeng.github.io/krstream/repo/`로 다시 추가하세요. **끝의 슬래시**가 필요합니다.
- Kodi는 노트북이 아니라 기기에서 GitHub에 HTTPS로 닿아야 합니다. 설치 프로그램과 이후 모든
  업데이트는 GitHub에서 옵니다.
- 페이지는 문서 워크플로가 다시 만들므로, 빈 페이지는 보통 배포가 아직 돌지 않았다는 뜻입니다.

그 뒤에는 평소처럼 [문제 해결](troubleshooting.md)과 [자주 묻는 질문](faq.md)이 적용됩니다. 접근하는
콘텐츠의 저작권 책임은 사용자 본인에게 있습니다.

# 저장소에서 설치

Language: [English](../en/install-from-repository.md) · [한국어](install-from-repository.md) · [Italiano](../it/install-from-repository.md)

`https://blastbeng.github.io/krstream/repo`는 Kodi 애드온 저장소입니다. 여기서 설치하면 Kodi가 새
버전을 알아서 확인합니다. zip을 직접 설치해도 되지만, 그러면 업데이트마다 내려받고 설치하는 일을
직접 해야 합니다.

이 경로는 손으로 떠 둔 페이지 사본이 아닙니다. 문서 워크플로가 최신 릴리스에서 다시 만드는 결과이고,
게시되는 내용은 테스트를 통과한 그대로입니다.

## 무엇이 들어 있나

| 경로 | Kodi가 쓰는 용도 |
| --- | --- |
| `addons.xml` | 목록: 각 애드온의 `addon.xml`을 모은 파일, id 순으로 정렬 |
| `addons.xml.md5` | Kodi가 목록을 믿기 전에 확인하는 체크섬 |
| `plugin.video.krstream/plugin.video.krstream-<version>.zip` | 애드온 |
| `repository.krstream/repository.krstream-<version>.zip` | 저장소 진입점, 먼저 이것을 설치하세요 |
| `index.html` | Kodi가 디렉터리 목록으로 읽는 주소: 항목마다 링크 하나, 폴더는 끝에 `/` |

두 zip은 같은 릴리스를 따르며, 목록·체크섬·파일 이름이 어긋나면 테스트가 실패합니다.

## 소스 추가

Kodi는 이 경로를 WebDAV로 열지 않습니다. GitHub Pages가 `PROPFIND`에 `405`로 답하기 때문에 Kodi는
`index.html`을 평범한 디렉터리 인덱스로 읽습니다. 링크 글자와 링크 대상이 같을 때만 항목으로 인정하고,
대상이 `/`로 끝나면 폴더로 봅니다. 이 페이지는 그 규칙대로 만들어지고, 테스트가 Kodi의 판독 규칙으로
확인하므로 소스가 비어 보이지 않고 열 수 있는 폴더를 보여 줍니다.

1. Kodi에서 **파일 관리자 → 소스 추가**를 엽니다.
2. **<없음>**을 고르고 주소 전체를 **끝의 슬래시까지** 입력합니다:
   `https://blastbeng.github.io/krstream/repo/`. Kodi는 방금 읽은 주소를 기준으로 항목마다 주소를
   만들기 때문에, 이 슬래시가 있어야 `repository.krstream/`이 `/repo/` 안에서 열리고 옆 폴더로 새지
   않습니다.
3. 이름을 정하고(예: `krstream`) 확인합니다.
4. Kodi가 아직 물어보지 않았다면 **설정 → 시스템 → 애드온**에서 **알 수 없는 출처**를 켭니다.

## 설치

1. **애드온 → zip 파일로 설치 → krstream → repository.krstream/**에서
   `repository.krstream-<version>.zip`을 선택하세요. 이것이 진입점입니다. 설치하면 krstream이
   **저장소에서 설치**에 나타납니다.
2. **애드온 → 저장소에서 설치 → krstream repository → krstream**.
3. **설정 → 애드온 → 자동으로 업데이트**에서 **항상**을 고르면 업데이트가 저절로 도착합니다. Kodi는
   목록의 버전과 설치된 버전을 비교합니다.

애드온은 `script.module.requests`가 필요합니다. Kodi는 도달할 수 있는 의존성만 설치하니, 그 모듈이
활성화된 저장소에 없으면 먼저 설치하고 krstream을 다시 설치하세요.

## 알아서 업데이트되는 부분

0.18.0부터 애드온은 열릴 때 같은 카탈로그를 확인하고, 더 새 릴리스가 공개되어 있으면 HTTPS로 자기
파일을 교체합니다. 대화상자도, 재시작도 없고, 최대 6시간에 한 번입니다. 위의 *자동 업데이트* 설정은
Kodi 자체 설치기와 저장소에 여전히 중요하고, 애드온 자체의 경로는 zip을 직접 설치한 박스를 위한
것입니다. 끄는 방법을 포함한 자세한 내용은
[애드온이 스스로 업데이트합니다](self-update.md)에 있습니다.

## zip을 쓰겠다고 선택한다면

백엔드 쪽은 그대로입니다. [Releases](https://github.com/blastbeng/krstream/releases)나 방금 추가한
소스에서 `plugin.video.krstream-<version>.zip`을 내려받아 설치하고, 새 릴리스마다 같은 일을
하면 됩니다. 이렇게 설치해도 설정은 남습니다.

## 저장소에 아무것도 안 보인다면

- 소스에 아무것도 없거나 파일만 보이고 애드온 폴더가 없으면 위의 디렉터리 인덱스 규칙 때문입니다.
  소스를 지우고 `https://blastbeng.github.io/krstream/repo/`로 다시 추가하세요. **끝의 슬래시**가
  있어야 합니다. Kodi 21.3에서 확인한 결과, 슬래시 없이 입력하면 같은 네 항목이 보이지만 어느 것도
  열리지 않습니다. Kodi는 입력한 주소를 링크에 그대로 붙여 `/krstream/repo/plugin.video.krstream/`
  대신 `/krstream/repoplugin.video.krstream/`을 요청하기 때문입니다. 예전 페이지를 이미 읽은 박스는
  Kodi를 재시작할 때까지 그 목록을 그대로 씁니다.
- Kodi는 먼저 체크섬을 확인합니다. `addons.xml.md5`가 목록과 맞지 않으면 그 저장소는 무시되고 로그에
  남습니다.
- Kodi는 노트북이 아니라 그 박스에서 GitHub에 HTTPS로 도달해야 합니다. TLS를 종료하는 프록시가
  본문을 바꾸면 체크섬이 깨집니다.
- 목록은 워크플로가 다시 만드니, 페이지가 비어 있다는 것은 배포가 아직 안 돌았다는 뜻입니다.

그 외에는 [문제 해결](troubleshooting.md)과 [자주 묻는 질문](faq.md)을 보세요. 접근하는 콘텐츠의
저작권 책임은 사용자 본인에게 있습니다.

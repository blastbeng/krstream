# 자습서: 한국어 제목 화면에 표시하기

Language: [English](../en/tutorials-korean-title-rendering.md) · [한국어](tutorials-korean-title-rendering.md) · [Italiano](../it/tutorials-korean-title-rendering.md)

애드온은 설치했고 목록은 한국어 제목으로 가득한데, 화면에는 빈 상자로만 나옵니다. 고장난 것은 아무것도
없습니다: 스킨이 그리는 폰트에 한글 글꼴이 없는 것뿐입니다. 이 페이지는 10분짜리 해결책이고, 기준
문서는 [문제 해결 → 한국어 제목이 빈 상자로 렌더링될 때](../ko/troubleshooting.md)에 있습니다.

## 왜 이런 일이 일어나나

Kodi 21은 라벨을 하나의 폰트로 그립니다 — 문자 단위 대체가 없습니다 — 그래서 그 폰트가 라벨의 모든
문자를 다 감당해야 합니다. Estuary의 기본 폰트는 라틴·그리스·키릴 문자는 있고 한글은 없습니다. 한국어
제목은 대체할 라틴 문자가 없으니 그냥 사라집니다. 한국어 언어 팩은 도움이 되지 않습니다: 번역을
더할 뿐 폰트는 더하지 않습니다. 애드온 자체가 스킨 폰트를 바꿀 수도 없습니다.

## 직접 고치기

1. **설정 → 인터페이스 → 스킨 → 글꼴.**
2. 스킨이 **Arial 기반**이라 부르는 폰트집을 고르세요. 실제로 Arial은 아니고 Kodi 자체의 전문자
   유니코드 폰트를 가리킵니다 — 한글과, 기본 폰트에 있던 구두점까지 그립니다.
3. Kodi를 재시작하세요. 설정은 즉시 적용되는 것처럼 보이지만, 설정 파일에 남는 사본은 깔끔하게
   종료할 때만 들어갑니다. 결국 재시작이 그것을 확정합니다.

이탈리아어 경로로는 **Impostazioni → Interfaccia → Skin → Caratteri**이고 항목은 *Basato su Arial*입니다.
영어 경로로는 **Settings → Interface → Skin → Fonts**이고 항목은 *Arial based*입니다.

## 스크립트로 고치기

`scripts/kodi-skin-font.sh`는 Kodi 자체의 JSON-RPC 인터페이스로 같은 선택을 합니다 — 리모컨이 필요
없습니다. **Kodi 기기에서 직접** 실행하세요(LibreELEC에서는 `/storage`만 쓸 수 있습니다) — 그리고
확실하게 재시작하세요:

```sh
curl -fsSLO https://raw.githubusercontent.com/blastbeng/krstream/main/scripts/kodi-skin-font.sh
sh kodi-skin-font.sh --restart
```

JSON-RPC 자격 증명은 실행 시 기기에 있는 값을 읽습니다 — 찍지도, 커밋하지도 않습니다. 다시 실행해도
안전합니다. 예전 설정이 `<kodi-home>/addons/skin.estuary`에 스킨 사용자 사본을 남겼았다면
`--remove-legacy-skin-copy`가 그것을 지우고, 기기는 내장 스킨과 이 설정으로 돌아갑니다. 폰트집은
`--fontset <id>`나 `KRSTREAM_SKIN_FONTSET` 변수로도 고정할 수 있으며, 기본값은 위 전문자 집입니다.

## 하지 말 것

- **한글 전용 폰트**는 한국어는 고치지만 구두점을 반대 방향으로 깨뜨립니다: 정렬 바닥줄은 칸을 `∙`
  (U+2219)로 나누는데 Noto Sans KR 같은 한글 빌드에는 그 글자가 없어서, 빈 상자가 "Sort by" 옆으로
  그냥 이사 갑니다.
- **OpenType `.otf`**는 Kodi 21이 오류 없이 열고 아무 텍스트도 그리지 않습니다. **TrueType
  (`.ttf`)**을 쓰세요.
- **가변 폰트**는 기본 인스턴스로 렌더링되는데, Noto Sans KR의 기본은 Thin입니다 — 인터페이스 전체가
  머리카락처럼 가늘어집니다. 정적 Regular(400)를 쓰세요.

## 다시 보기

애드온의 카테고리 메뉴를 여세요. 우리들의 발라드2 같은 제목이 한국어 문자로 읽혀야 합니다 — 인터페이스 언어를 한국어 또는
이탈리아어로 설정하면 메뉴까지 그렇게 나와야 합니다. [개요](../ko/index.md) 페이지의
스크린샷은 이 해결을 적용한 애드온 모습입니다.

콘텐츠 이용 권리는 사용자에게 있습니다.

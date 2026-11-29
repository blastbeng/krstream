# 스파이크 보고서 — 주요 소스 리졸버

언어: [English](../en/spike-primary-source.md) · [한국어](spike-primary-source.md) · [Italiano](../it/spike-primary-source.md)

로드맵 1단계. 범위: 주요 제3자 소스(YouPHPTube v7.8 인스턴스)에서 재생 가능한 비디오 소스 경로를
찾고, 세 가지 질문에 근거로 답한다: (가) 로그인이 필요한가, 무료인가; (나) 순수 HTTP 클라이언트 /
ffmpeg로 바로 재생 가능한가(브라우저 없이); (다) URL에 세션 바인딩 토큰이나 만료가 있는가.
이 단계에서 기능 코드는 없다. 사용자는 접근하는 콘텐츠의 권리에 대해 책임진다.

## 방법

모든 프로브는 스택을 호스팅할 머신의 일반 HTTP 클라이언트로 실행했고, 브라우저 비교는 이 개발
머신의 헤드리스 브라우저로 실행했다. 개발 머신과 Docker 호스트는 다른 박스이므로 도달성에 대한
결론은 박스별로 밝힌다. 아래 차단 요인을 제거한 뒤fixtures는 Docker 호스트에서 라이브로 다시
capture할 것이며, grid/page 응답에 세션 파생 값이 남아 있으므로 이번 세션의 원본은 저장소에
넣지 않는다.

## 요청 체인

| 단계 | 요청 | 익명 결과 |
| --- | --- | --- |
| 1 | `GET /cat/<category>` (서버 렌더링 grid) | 200, "today" / "1 hour ago" / "yesterday" 항목 → 당일 업로드 확인 |
| 2 | grid anchor `videos_id="aNNNNNN"` + `data-target="<opaque>"` | 서버가 발급한 불투명 토큰(항목 간 고정 접두 ⇒ 서버 비밀 기준 결정적 암호화), 클라이언트 복호 불가 |
| 3 | `GET /video/<data-target>` (URL-encoded 형태만 동작, raw base64는 404) | 200 페이지, 그러나 플레이어에는 소스가 없다 |
| 4 | `GET /view/PLAY.php?v=<id>&title=<t>&data=<data-target>` | 200, 실제 미디어가 여기 있다 |
| 5 | `GET https://eN.<site>/A/<YYYYMMDD>/<mediaId>.mp4/playlist.m3u8` | 일반 클라이언트 403, 헤드리스 브라우저도 403 |

4단계 응답이 재생 위치를 담는다. 익명 방문자에게 서버는 다음을 렌더링한다:

- 위 엣지 플레이리스트 URL을 담은 플레이어 `<source>` 요소(쿼리·서명 없음);
- `Cookies.set('dtrToken', '<11 bytes>', {path: '/', expires: 1})` — 페이지가 직접 쓰는 불투명
  토큰, 하루, 렌더마다 서버 발급;
- `var mediaId = "<REDACTED>"`, 엣지 경로 파일명의 반전 문자열과 정확히 일치(`/thumbs/YYYYMMDD/`
  파일명도 반전);
- `var isMember = ""`, `adtagurl = (isMember == "1") ? "" : "/<site-vmap>.php?cb=<n>"` — 비회원용
  광고 태그, 즉 익명의 정상 경로가 광고 지원 경로.

grid 레벨 JSON 엔드포인트(`/view/videosListRelate.json.php`)는 익명 GET/POST에 JSON(`200`, 본문
`[]`)으로 응답한다: 존재하지만 소스 리졸버가 아니다. 프robe한 다른 공개 JSON 엔드포인트(API, RSS,
opensearch, plugin ajax)는 모두 사이트의 styled 404 페이지를 반환한다. `POST /login`은 살아있는
JSON API다(빈 자격증명에 `{"error":"User and Password can not be blank"}`, 전체 카테고리 목록과
`isLogged:false` 반환).

## (가) 로그인이 필요한가, 무료인가

실제로 필요하다: 익명 렌더는 모두 빈 소스 목록이었고, 멤버십을 알리는 JSON 엔드포인트
(`/ZOHO/userGetMembershipInfo.json.php`)는 익명 방문자에게 styled 404로 응답한다, 즉 세션을
기대한다. 로그인 엔드포인트는 살아 있고 JSON이다.

무료: 이 인스턴스에서는 미증명 — 가입 라우트가 닫혀 있고(`/register`, `/signup`, `/join` 모두 404),
익명 내비게이션에 가입 입구가 없으므로 기존 계정이 필요하며 "가입 없음" 주장은 재현하지 못했다.
실제 계정으로, 머신 위에서, 저장소 밖의 자격증명으로 테스트할 때까지 열린다.

## (나) 순수 HTTP 클라이언트 / ffmpeg로 바로 재생 가능한가

아직 아니요 — 그리고 이유는 로컬이다, 사이트가 아니다. Docker 호스트에서 일반 HTTP 클라이언트
(쿠키 없이/없이, 페이지 발급 `dtrToken`, 브라우저 헤더, `Range`)와 `ffprobe` 모두 엣지 노드
(`e1`, `e8`, `e9`)에서 `403`을 받는다, `.mp4` 직접 요청 포함. 헤드리스 브라우저도 `403`을 받고,
콘솔은 브라우저에서도 흐름이 완료될 수 없는 이유를 보여준다: 플레이어가 미디어 URL을 광고 SDK에
넘긴다(`GET https://pagead2.googlesyndication.com/gampad/ads?...&media_url=https://e8...`
`.../playlist.m3u8`), 그리고 그 광고 요청은 이 네트워크에서 응답이 없다.

따라서 정직한 해석: 게시된 플레이리스트 URL은 광고 SDK에 먼저 건네지고, 미디어는 광고 단계 이후에
재생된다. 광고 단계를 건너뛰는 일반 클라이언트는 거부된다. 이것이 정확히 이 프로젝트가 존재하는
이유다 — 세션과 광고 단계를 서버 측에서 유지하고 Kodi에 재생 가능한 URL을 건넨다.

## (다) 세션 바인딩 토큰 / 만료

관측 가능한 두 레이어 모두 예:

- grid 토큰(`data-target`)은 불투명하고, 서버 비밀 기준 항목별로 결정적이며, 발급한 서버만 받아들인다;
- 페이지는 렌더마다 토큰 쿠키를 만료와 함께 발급한다(하루, 세션 간 갱신 관찰), 엣지 노드는 이를
  세션과 짝짓는다;
- 엣지는 페이지 흐름을 거치지 않은 클라이언트에게 서명 없는 게시 URL을 거부한다.

흐름을 거친 클라이언트에게 매니페스트가 추가로 서명 쿼리를 싣는지는 유일한 미결 항목이며, 아래
재테스트로 결정한다(추정 아님).

## AdGuard 관련(브라우저 테스트가 끝날 수 없었던 이유)

LAN resolver는 AdGuard Home(이 개발 머신)이다. 주요 소스 도메인을 차단하고 **않는다**: 관련 936개
DNS 질의 모두 해석됐고, 필터 규칙이_hits 한 적 없고, 엣지 이름은 실제 CDN 주소로 해석된다.
차단되는 것은 플레이어가 필요로 하는 광고 도메인이다(`||google-analytics.com^`, `||acscdn.com^`,
`||cleftplumous.com^`, `||alphonso.tv^`, `securepubads.g.doubleclick.net`,
`pagead2.googlesyndication.com`). 플레이어 광고 단계가 완료되도록 해당 도메인 예외를 적용하는 것이
합의된 조치다. 그 전까지는 이 네트워크에서 브라우저 기반 재생 결론은 유효하지 않다.

## 3단계 전 미결

1. AdGuard 예외 적용, 브라우저 흐름 재실행, 매니페스트가 200이 되는지와 URL에 서명이 붙는지 기록.
2. Docker 호스트에서 라이브로 sanitized fixtures 재capture: 카테고리 grid, 비디오 페이지, `PLAY`
   응답, JSON 엔드포인트 응답, 매니페스트 하나, 쿠키 없는 엣지 프로브 하나. 쿠키·세션 ID·계정
   식별자는 제거.
3. Docker 호스트에서 실제 커뮤니티 계정으로 로그인 테스트(자격증명은 저장소 밖).
4. 그 다음에만 파서(로드맵 3단계)를 작성하고 fixtures로 테스트.

## 세션 상태

이 브랜치에 커밋을 푸시했다. 이 단계의 GitHub 릴리스는 아직 게시하지 않았다 — 릴리스를 게시하는
도구에 이 머신의 자격증명이 없으므로, 2단계에서 도입할 워크플로우(또는 운영자 수동)로 발행한다.

이번 세션에서 기능 코드는 작성하지 않았다.

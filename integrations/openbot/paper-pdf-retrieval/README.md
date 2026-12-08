# paper-pdf-retrieval (OpenBot 논문 PDF 수집 스킬)

OpenBot 에이전트가 논문 제목, DOI 또는 출판사 URL을 받아 **사용자 본인의 합법적 접근 권한**(캠퍼스 IP, 기관 VPN, 기관 SSO/도서관 프록시, 오픈액세스)으로 PDF를 확보하고 검증한 뒤, PaperDesk 또는 지정한 로컬 폴더에 저장하도록 돕는 재사용 가능한 스킬 패키지입니다.

---

## 패키지 구성

```text
paper-pdf-retrieval/
├── SKILL.md                  # OpenBot 에이전트용 영문 실행 지침
├── README.md                 # 사용자 안내서 (한국어)
├── README.en.md              # 사용자 안내서 (English)
├── CHECK_ACCESS.md           # 설치 후 구독 논문 접근 점검 프롬프트 (한국어·English)
├── install_skill.ps1         # (선택) 에이전트 스킬 폴더 복사 및 SHA-256 검증 스크립트
└── scripts/
    ├── browser_fetch_pdf.py  # 브라우저 기반 PDF 수집기 (Chrome 우선, CDP/Ego/Downloads)
    ├── find_oa_pdf.py        # 오픈액세스 후보 조회 (OpenAlex, Semantic Scholar, arXiv, Crossref, Europe PMC)
    ├── verify_pdf.py         # PDF 무결성·쪽수·DOI/제목 일치 검증기
    └── tests/                # 단위 테스트 스위트 (가짜 CDP 서버·임시 폴더 기반)
```

모든 Python 스크립트는 **Python 3.12 표준 라이브러리만** 사용하며 외부 패키지가 필요 없습니다.

---

## 7단계 수집 흐름

에이전트는 검증을 통과한 PDF를 처음 확보하는 즉시 멈춥니다.

1. **논문 식별**: `find_oa_pdf.py --title "<제목>"` 등으로 DOI, 정확한 제목, 출판 연도, 제1저자, 저널을 확인합니다.
2. **기존 사본 확인**: PaperDesk 저장소 루트 또는 사용자가 지정한 논문 폴더에 이미 저장된 PDF가 있는지 먼저 찾습니다. 이미 있으면 경로만 알리고 다시 받지 않습니다.
3. **구독 논문 수집 (사용자 브라우저 우선)**: `browser_fetch_pdf.py`로 사용자의 브라우저 세션에서 DOI 페이지를 열고 PDF를 확보합니다.
   - 같은 호스트 PDF: 탭 내부 `fetch(url, {credentials: "include"})` (`inpage_fetch`)
   - 다른 호스트/뷰어 PDF(예: `pdf.sciencedirectassets.com`, IEEE `stamp.jsp`): 해당 호스트로 먼저 이동한 뒤 `location.href` 수집 (`navigate_fetch`)
   - 첨부 다운로드 방식: 브라우저 다운로드 이벤트 포착 (`download_event`)
4. **오픈액세스 경로 조회**: 구독 권한이 없거나(`no_entitlement`) 브라우저 경로가 실패하면 `find_oa_pdf.py`로 `published → accepted → submitted` 순의 오픈액세스 PDF 후보를 시도합니다(API 키 불필요).
5. **공개 페이지 조회**: 에이전트가 가진 일반 웹 조회 도구(환경에 설치된 경우 `insane-search` 등)로 공개 랜딩 페이지의 `citation_pdf_url`과 PDF 링크를 확인합니다. (봇 탐지 우회용 스텔스 브라우저는 사용하지 않습니다.)
6. **검증 및 저장**: `verify_pdf.py`에 `--doi`와 `--title`을 **함께** 넘겨 `%PDF-` 헤더, 쪽수(`> 0`), DOI 또는 제목 일치를 검증합니다.
   - **PaperDesk 사용 시**: PaperDesk의 로컬 `inbox` 전달 규약(`OPENBOT.md` / `paperdesk-handoff`)을 따릅니다. PaperDesk가 `<저장소 루트>/<카테고리>/` 분류를 직접 관리하므로 에이전트가 임의 폴더 구조를 만들지 않습니다.
   - **PaperDesk 미사용 시**: 사용자가 초기 설정에서 지정한 `<루트>/<카테고리>/` 폴더에 파일명 금지 문자를 정리해 저장하며, 기존 파일은 절대 덮어쓰지 않습니다.
7. **실패 보고**: 3~5단계가 모두 실패했을 때만 시도한 경로별 결과 코드와 사용자가 취할 수 있는 가장 작은 행동 1가지를 보고합니다.

---

## 접근 권한은 어떻게 동작하나요?

이 스킬은 **오직 사용자 본인의 합법적 접근 권한**만 사용합니다.

- **캠퍼스 IP / 기관 VPN**: 대학·연구소 네트워크나 기관 VPN에 연결되어 있으면 출판사 페이지에서 기관 구독 권한이 자동으로 인식됩니다.
- **기관 SSO / 도서관 프록시**: 교외에서는 출판사의 `Access through your institution`(OpenAthens, Shibboleth, SAML) 또는 도서관 프록시(예: EZproxy)를 통해 전용 브라우저 프로필에 한 번 로그인해 두면 됩니다.
- **오픈액세스**: 구독이 없는 논문은 합법적인 오픈액세스 저장소(OpenAlex, Semantic Scholar, arXiv, Crossref, Europe PMC)에서 찾습니다.
- **엄격한 금지 사항**: 타인의 계정·자격 증명 사용 금지, 섀도 라이브러리(Sci-Hub, LibGen, Anna's Archive 등) 사용 금지.

---

## 브라우저 지원 표 (Chrome 우선)

실행 시 `python scripts/browser_fetch_pdf.py detect`가 OS 기본 브라우저(Windows 레지스트리 `UrlAssociations\https\UserChoice` `ProgId`, macOS LaunchServices 등)와 설치된 브라우저를 자동 감지합니다.

| 브라우저 | 드라이버 옵션 | 동작 방식 | 권장 여부 |
|---|---|---|---|
| **Google Chrome** | `--driver chrome` (또는 `auto`) | 전용 프로필(`browser-profile`) + 루프백 CDP(`127.0.0.1`) | **권장 기본값** |
| **Microsoft Edge** | `--driver edge` | 전용 프로필 + 루프백 CDP | 지원 |
| **기타 Chromium** (Brave, Whale, Vivaldi 등) | `--driver chromium` / `--browser-path` | 전용 프로필 + 루프백 CDP | 지원 |
| **Ego Lite** | `--driver ego` | `ego-browser` CLI의 TaskSpace API 사용 | `ego-browser` 설치 시 지원 |
| **Firefox / Safari / 기타 모든 브라우저** | `--driver downloads` | 기본 브라우저로 페이지를 열고 `Downloads` 폴더 감시 → 검증 후 이동 | 범용 폴백 |

### 최초 1회 전용 프로필 로그인 (Chrome / Edge / Chromium)

최신 Chrome은 보안상 기본 사용자 프로필에 대한 원격 디버깅(`--remote-debugging-port`)을 거부합니다. 따라서 이 스킬은 사용자의 일상 브라우징 프로필을 건드리지 않는 **전용 프로필 폴더**(`<스킬 데이터 폴더>/browser-profile`)를 사용합니다.

이 전용 프로필은 처음에 로그인·쿠키가 비어 있습니다. 평소 쓰는 브라우저에서 학교 로그인이 되어 있어도 이 창에는 이어지지 않습니다.

- **학교 망(캠퍼스 유선·와이파이)에서 쓰는 경우**: 대개 학교 IP로 구독이 인정되므로 로그인은 필요 없습니다. 아래 명령으로 전용 창을 열고 유료 저널 논문 페이지 하나(예: ScienceDirect, IEEE Xplore)에 들어가 학교 이름의 접근 표시가 보이는지 확인하세요. 쿠키 동의나 사람 확인 화면이 나오면 직접 한 번 처리해 두면 됩니다.
- **학교 밖에서도 쓰는 경우**: 최초 1회 학교 도서관 로그인 주소(또는 도서관 프록시 주소)로 창을 열어 직접 로그인해 두세요.

```powershell
python scripts/browser_fetch_pdf.py login --url "<학교 도서관 로그인 또는 프록시 주소>"
```

`--url`을 빼면 Google Scholar가 열립니다. 한 번 로그인해 두면 이후 `browser_fetch_pdf.py` 실행 시 해당 세션 쿠키를 재사용합니다.

### 오픈액세스본만 받아질 때

유료 저널은 하나도 안 받아지고 arXiv·오픈액세스본만 받아진다면 대개 아래 중 하나입니다.

| 증상(결과 코드) | 흔한 원인 | 대처 |
|---|---|---|
| 브라우저 경로를 아예 시도하지 않음 | 에이전트가 오픈액세스부터 찾고 끝냄 | 유료 저널은 먼저 `browser_fetch_pdf.py`로 시도하고, 오픈액세스로 대신하면 결과 코드를 알리도록 `AGENTS.md`에 적어 둡니다(`AGENTS.snippet.md` 참고). |
| `no_entitlement` | 학교 망 밖에서 실행됐거나, 학교가 그 저널을 구독하지 않음 | 학교 망 연결을 확인합니다. 학교 밖이면 위의 도서관 로그인을 해 둡니다. |
| `challenge` | 새 전용 프로필이라 출판사가 사람 확인을 요구함 | 열린 창에서 사용자가 직접 한 번 통과시킵니다. 같은 출판사는 이후 대체로 다시 묻지 않습니다. 에이전트는 클릭하지 않습니다. |
| `needs_login` | 학교 SSO·프록시 로그인이 필요함 | 열린 창에서 사용자가 직접 로그인합니다. |
| `error` | Chrome을 찾지 못했거나 창을 띄우지 못함 | `python scripts/browser_fetch_pdf.py detect`로 감지 결과를 확인하고 `--driver` 또는 `--browser-path`를 지정합니다. |

이미 설치한 뒤 점검하려면 [`CHECK_ACCESS.md`](CHECK_ACCESS.md)의 프롬프트를 OpenBot 에이전트에게 그대로 주세요.

---

## 봇 확인(CAPTCHA) 및 로그인 화면 처리

- **절대 자동 클릭·우회하지 않습니다**: Cloudflare Turnstile 체크박스, 이미지 퍼즐, 슬라이더, 문자 CAPTCHA를 클릭하거나 풀지 않으며, 스텔스/탐지 회피 브라우저도 사용하지 않습니다.
- **수동 대기(Wait-only)**: 실제 브라우저에서 자동으로 통과하는 안내 화면("Just a moment", "Preparing your download")은 최대 30초까지 페이지 상태만 관찰하며 기다립니다.
- **사용자 인계**: 봇 확인(`challenge`)이나 기관 SSO/2FA 로그인(`needs_login`) 화면이 계속 남아 있으면 **해당 창을 닫지 않고 열어 둔 채** 한 줄로 안내합니다. 사용자가 확인하는 동안 에이전트는 오픈액세스 경로(4~5단계)를 계속 시도하며, 완료 후 같은 창/프로필에서 다시 받습니다.
- **속도 조절**: 한 번에 한 편씩만 받으며 병렬·대량 다운로드를 하지 않습니다.

---

## 약관 및 이용 지침 요약

> 아래 내용은 실무적 운영 지침이며 **법률 자문이 아닙니다**. 소속 기관의 전자저널 라이선스 및 사용 중인 AI 서비스의 최신 약관을 직접 확인하세요.

- **출판사 이용약관 / TDM(텍스트·데이터 마이닝) 규정**:
  - 개인 연구·학습 목적의 본인 구독 권한 범위 내에서만 사용합니다.
  - 체계적·대량·병렬 다운로드(bulk/systematic downloading)와 무단 재배포를 금지합니다.
  - 이미 저장한 논문은 다시 받지 않도록 2단계 중복 확인을 먼저 수행합니다.
- **AI 서비스 제공자 약관**:
  - 각 사용자는 본인의 AI 구독 계정으로 OpenBot을 실행합니다.
  - 무인(unattended) 논문 수집이나 제3자 보호 장치 우회 용도로 Google Gemini를 사용하지 않도록 구성하며, 모든 모델에서 봇 확인 자동 클릭/우회를 비활성화했습니다.

---

## 알려진 제한 사항 및 주의점

- **Chrome 기본 프로필 제한**: 최신 Chrome 정책상 기본 프로필에 CDP를 붙일 수 없으므로 전용 프로필(`--profile-dir`)을 사용해야 합니다.
- **Elsevier / ScienceDirect PDF의 DOI 누락**: Elsevier PDF는 텍스트 추출 시 본문에 DOI가 나타나지 않는 경우가 많습니다. `browser_fetch_pdf.py`와 `verify_pdf.py`를 호출할 때 반드시 `--title`을 함께 전달하세요.
- **출판사 반복 요청 제한**: 같은 논문을 짧은 시간에 여러 번 다운로드하면 출판사가 봇 확인이나 일시적 차단을 띄울 수 있습니다. 점검 테스트도 하루에 한 번 이하로만 실행하세요.
- **브라우저 확장 도구 재연결 오류**: 일부 브라우저 확장 기반 제어 도구는 자동 업데이트 뒤 재연결 루프에 빠질 수 있습니다. 이 경우 재시도를 반복하지 말고 전용 프로필 CDP(`--driver chrome`)나 `--driver downloads`로 전환하세요.
- **비-Chromium 브라우저**: Firefox·Safari 등에서는 CDP 자동 제어 대신 `--driver downloads` 폴백(브라우저에서 직접 다운로드 클릭 → 자동 검증·이동)을 사용합니다.

---

## 설치 및 운영 방법

### 방법 1 (권장): OpenBot 공식 스킬 등록 기능 사용

사용 중인 OpenBot 버전에 공식 스킬 등록 기능(예: `create_skill` 도구 또는 UI 스킬 가져오기)이 있다면, 이 `paper-pdf-retrieval/` 폴더를 원본으로 지정해 등록하세요.

### 방법 2: 에이전트 스킬 폴더에 직접 복사

OpenBot 에이전트가 읽는 스킬 디렉터리(예: `.agents/skills/`, `.claude/skills/` 등 환경에 맞는 폴더)에 `paper-pdf-retrieval/` 폴더를 복사합니다.

- **단일 원본(Single Source of Truth) 원칙**: 수정할 때는 항상 원본(예: PaperDesk 저장소의 `integrations/openbot/paper-pdf-retrieval/`)만 편집한 뒤, 설치된 모든 스킬 폴더로 다시 복사해 동기화하세요.
- 함께 제공되는 `install_skill.ps1`을 사용하면 지정한 에이전트 폴더에 복사하고 모든 파일의 SHA-256 해시를 자동 검증할 수 있습니다.

```powershell
# 예시: OpenBot 에이전트 루트 폴더로 설치 및 해시 검증
.\install_skill.ps1 -AgentDir "C:\path\to\your\OpenBot\Agents\<your-agent-folder>"
```

### 상시 지침(`AGENTS.md`) 추가

상위 폴더의 `AGENTS.snippet.md` 내용을 OpenBot 에이전트 루트의 `AGENTS.md`에 붙여 넣으면, 논문 찾기·받기 요청이 들어올 때 에이전트가 자동으로 이 스킬을 따릅니다.

### 단위 테스트 실행

```powershell
cd paper-pdf-retrieval
python -m unittest discover -s scripts/tests
```

---

## 설정 자가 점검 프롬프트 (Self-Check)

설치가 끝나면 아래 문장을 OpenBot 에이전트 채팅창에 그대로 붙여 넣어 동작을 확인하세요. (`<구독 저널 DOI>`와 `<구독 논문 제목>`은 본인 기관이 구독 중인 저널 논문 하나로 바꿔 넣습니다.)

> `paper-pdf-retrieval` 스킬 설정이 정상 동작하는지 점검하고, 항목별로 정상/이상과 근거를 표로 보고해줘.
> 1. 에이전트 루트의 `AGENTS.md`에 `paper-pdf-retrieval` 지침이 있고, 스킬 폴더에 `SKILL.md`와 `scripts/`(`browser_fetch_pdf.py`, `find_oa_pdf.py`, `verify_pdf.py`)가 모두 있는지 확인해줘.
> 2. `python scripts/browser_fetch_pdf.py detect`를 실행해 기본 브라우저, 설치된 브라우저, 권장 드라이버를 알려줘.
> 3. `python scripts/find_oa_pdf.py "10.1038/nature14539"`를 실행해 오픈액세스 후보 URL이 정상 반환되는지 확인해줘.
> 4. 오픈액세스 논문 1편(예: DOI `10.1371/journal.pone.0000308`, 제목 `Why Most Published Research Findings Are False`)을 임시 폴더로 받아 `verify_pdf.py` 통과 여부와 쪽수를 확인한 뒤 임시 파일을 지워줘.
> 5. 기관 구독 논문 1편(DOI `<구독 저널 DOI>`, 제목 `<구독 논문 제목>`)을 `browser_fetch_pdf.py`로 임시 폴더에 받아 `reason: "ok"`(또는 `needs_login`/`challenge` 상태)를 확인하고, 받은 임시 파일은 지워줘. (같은 논문으로 반복 테스트하지 마.)

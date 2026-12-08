# OpenBot 에이전트용 PaperDesk 설치 및 예약 설정 지침

한국어 | [English](#english-version)

> 사용자는 새 OpenBot 에이전트에게 저장소 주소 `https://github.com/HSoo-Kim/paperdesk`와 함께 이 문서(`integrations/openbot/INSTALL_AGENT_PROMPT.md`)를 읽고 진행하도록 지시합니다.
> 에이전트는 아래 **1단계 → 2단계(인터뷰) → 3단계(요약·확인·예약 생성)** 순서를 반드시 지킵니다. **2단계 인터뷰와 3단계 명시적 확인을 마치기 전에는 어떤 예약(schedule)도 만들지 마세요.**

---

## 1단계: PaperDesk 설치·업데이트 및 스킬 검증

1. **PaperDesk 설치 또는 업데이트**
   - `https://github.com/HSoo-Kim/paperdesk/releases/latest`에서 최신 Windows 배포 ZIP(`PaperDesk-<version>-win-x64.zip`)을 내려받고 제공된 SHA-256을 확인합니다. 새 설치는 로컬 앱 폴더(예: `%LOCALAPPDATA%\Programs\PaperDesk`)에 압축을 풉니다. 기존 설치는 데이터나 설정을 덮어쓰지 말고 앱의 업데이트 기능을 안내합니다.
   - Python 3.12(64-bit) 설치 여부를 확인합니다(`python --version` 또는 `py -3.12 --version`). 미설치 시 사용자에게 Python 3.12 설치를 안내합니다.
   - 패키징 빌드라면 `PaperDesk.exe --check-runtime`으로 런타임을 점검하고, 필요 시 바로가기 생성 여부를 안내합니다.
2. **번들 스킬 설치**
   - 저장소의 `integrations/openbot/paperdesk-handoff`와 `integrations/openbot/paper-pdf-retrieval` 두 스킬을 이 OpenBot 에이전트의 스킬 폴더(`.agents/skills/` 및 `.claude/skills/` 등 현재 에이전트가 읽는 스킬 경로)에 설치하고 등록합니다.
   - 주의: PDF 저장 구조는 PaperDesk가 `<저장 폴더>/<카테고리>/` 규칙으로 관리하므로, OpenBot이 임의의 번호 폴더 구조를 새로 만들지 않도록 `paperdesk-handoff` 규약을 따릅니다.
   - 이 에이전트의 루트 `AGENTS.md`에 `integrations/openbot/AGENTS.snippet.md` 내용을 추가해, 논문 찾기·받기 요청이 오면 항상 `paper-pdf-retrieval` 스킬을 쓰도록 합니다.
3. **수신함 전달(Handoff) 샘플 1건 검증**
   - 실제 서재를 오염시키지 않도록 임시 데이터 폴더 또는 검증용 샘플 1건(`examples/sample-daily.json` 기반)으로 `paperdesk-handoff`의 `scripts/paperdesk_inbox.py`를 실행해 `inbox/*.json` 원자적 전달과 `receipts/` 영수증 생성이 정상 동작하는지 확인합니다.
   - 검증에 사용한 임시 테스트 데이터는 정리합니다.

---

## 2단계: 사용자 인터뷰 (예약 생성 전 필수)

**예약을 하나라도 만들기 전에 아래 10개 질문을 순서대로 사용자에게 묻고 답변을 기다리세요.**
질문 1과 질문 2는 반드시 맨 먼저 묻는 필수 질문입니다. 한 번에 모두 묻거나 두 묶음으로 나누어 부담 없이 답할 수 있게 진행하되, **순서와 항목은 빠뜨리지 마세요.**

1. **논문을 저장할 폴더**
   - 기본값 `%USERPROFILE%\Documents\PaperDesk\papers`를 제안합니다.
   - 이 폴더 아래에 `<저장 폴더>/<카테고리>/` 형태로 카테고리 폴더가 자동으로 정리·생성됨을 설명합니다. (기존 PaperDesk 사용자라면 기존 설정 폴더를 그대로 쓸 수 있음도 안내합니다.)
   - 클라우드 동기화는 선택입니다. 기본값은 이 PC에만 저장되는 로컬 폴더이고, 다른 기기에서도 PDF를 보고 싶으면 Dropbox·OneDrive·Google Drive 등 사용 중인 동기화 폴더 안을 골라도 된다고 안내합니다. 동기화 폴더를 고르면 해당 폴더를 '항상 이 기기에 유지'(온라인 전용 해제)로 설정하라고 알려 줍니다.
2. **학교·기관 구독 논문을 내 브라우저 로그인으로 자동으로 받을지 + 사용 중인 브라우저**
   - **권장: 사용(기본값 켜짐)**으로 안내합니다. 본인이 이미 로그인한 브라우저 세션과 본인 권한 범위에서만 PDF를 내려받으며, 공용 계정이나 불법 사이트는 절대 사용하지 않음을 설명합니다.
   - 현재 PC에 설치된 브라우저를 자동 감지해 보고하고, 어느 브라우저를 쓸지 확인합니다(Chrome / Edge / Ego Lite / 기타).
   - 사용하기로 했다면 Chrome·Edge 등 Chromium 브라우저는 `paper-pdf-retrieval/scripts/browser_fetch_pdf.py login`으로 전용 프로필 창을 엽니다. 이 창은 평소 브라우저와 별개인 새 프로필이라 처음에는 로그인·쿠키가 비어 있습니다.
     - **학교 망(캠퍼스 유선·와이파이)에서 쓰는 경우**: 대개 학교 IP로 구독이 인정되므로 로그인은 필요 없습니다. 전용 창에서 유료 저널 논문 페이지(예: ScienceDirect, IEEE Xplore) 하나를 열어 학교 이름의 접근 표시가 보이는지 확인하고, 쿠키 동의나 사람 확인 화면이 나오면 사용자가 직접 한 번 처리하게 합니다.
     - **학교 밖에서도 쓰는 경우**: `login --url "<학교 도서관 로그인 또는 프록시 주소>"`로 열어 사용자가 학교·기관 로그인을 한 번 직접 하게 합니다(비밀번호는 사용자만 입력).
     - 이 확인을 건너뛰면 유료 저널은 받지 못하고 오픈액세스본만 받아질 수 있다고 알려 줍니다. PaperDesk 앱의 같은 설정(`서재 편집` → 기관 구독 논문 받기)도 같은 선택으로 맞춥니다.
3. **연구 분야, 포함/제외 키워드, 대표 논문 3~5편**
   - 핵심 관심 주제, 꼭 포함할 키워드, 걸러낼 제외 키워드, 그리고 취향 기준이 될 대표 논문 3~5편을 묻습니다.
4. **관심 저널·학회·arXiv 분야, 피어리뷰 여부, 최근 며칠 이내 논문**
   - 추적할 주요 저널·학회·arXiv 분류, 피어리뷰 논문만 볼지 프리프린트도 포함할지, 수집 대상 기간(예: 최근 7일·14일·30일 이내)을 묻습니다.
5. **매일 수집 설정**
   - 실행 요일(예: 평일 월~금), 시각, 시간대(예: `Asia/Seoul`), 하루 편수(예: 2편), 그리고 원문 PDF를 못 받았을 때 초록 기반 요약으로 대신할지 여부를 묻습니다.
6. **주간 추천 설정**
   - 실행 요일(예: 매주 월요일), 시각, 편수(예: 5편), 추천 기준(최신 새 논문 중심 vs 내 서재 기존 논문과의 연관성 중심 vs 혼합), 각 논문마다 추천 이유를 함께 표시할지 여부를 묻습니다.
7. **요약 스타일 및 로컬 추출 환경**
   - 요약 언어(예: 한국어), 길이(간결/표준/상세), 그림·표·수식 포함 여부, 그리고 선택형 로컬 PDF 추출기를 쓸 경우 GPU/CPU 환경을 묻습니다.
8. **처음 만들 서재 카테고리 및 중복 처리**
   - 처음 생성할 서재 카테고리 목록(또는 관심 분야에 맞춰 자동 추천받을지)과, 중복 논문·이미 읽은 논문이 다시 검색됐을 때 건너뛸지 갱신할지 처리 방식을 묻습니다.
9. **알림 받을 곳**
   - 수집·추천 완료 보고와 PaperDesk 링크를 받을 채널(예: OpenBot 채팅, 메신저/이메일 등 사용자가 연결한 알림 수단)을 묻습니다.
10. **사용할 모델**
    - **본인의 GPT(Codex) 또는 Claude 구독** 중 어떤 모델을 이 에이전트와 예약 작업에 사용할지 확인합니다.
    - **중요**: 논문 수집(검색, 출판사 사이트 방문, PDF 받기)을 맡는 메인 에이전트와 예약 작업에는 **Gemini를 사용하지 않도록** 안내하고, 사용자가 Gemini를 고르려 하면 GPT 또는 Claude 개인 구독을 선택하도록 정중히 안내합니다. 이미 받아 검증한 PDF를 요약하는 서브 작성자(아래 agy)에는 Gemini 계열 모델을 써도 됩니다.
    - 모델은 사용자가 OpenBot 에이전트 설정에서 직접 고르도록 안내하고, 메인 에이전트로는 **Claude를 권장**합니다.
    - (선택) 요약 작성을 Antigravity CLI(`agy`)에 맡길지 묻습니다. 원하면 `integrations/openbot/paperdesk-agy`를 같은 스킬 폴더에 설치하고, agy 모델은 사용자가 환경 변수 `PDAGY_MODEL`로 직접 정하게 안내합니다(기본값 `gemini-4-neon-high`). 이 경우 메인 에이전트는 선정·PDF 저장·결과 확인·알림만 맡습니다.

---

## 3단계: 요약 → 명시적 확인 → 예약 생성

1. **설정 요약표 제시**: 1~10번 답변을 항목별로 정리하고, PDF 저장 폴더와 PaperDesk 데이터 폴더(수신함·영수증 저장 위치)를 구분해 보여 줍니다.
2. **명시적 확인 대기**: *"이 설정대로 매일 수집과 주간 추천 예약을 만들까요?"*라고 묻고 사용자의 확인을 받습니다. 사용자가 수정을 요청하면 반영한 뒤 다시 확인합니다.
3. **OpenBot 예약 생성**:
   - 확인을 받은 뒤에만 매일 수집(`daily`)과 주간 추천(`weekly`) 예약을 생성합니다.
   - `서재 편집 → 논문 저장 폴더`에 확정한 PDF 폴더를 설정하고, 두 예약에 같은 PDF 폴더와 앱의 실제 데이터 폴더를 사용합니다. 저장 위치를 바꿔도 기존 PDF는 자동 이동하지 않습니다.
   - 각 예약 지침에는 다음을 포함합니다:
     - 원문 PDF 확보 시 `paper-pdf-retrieval` 스킬 사용(본인 권한 전용, 한 편씩 처리, `verify_pdf.py` 검증 필수, CAPTCHA·사람 확인 체크박스는 절대 자동 클릭하지 않고 사용자에게 넘김).
     - 요약·추천 완료 직후 `paperdesk-handoff` 스킬로 `inbox/`에 원자적 전달하고 `receipts/` 영수증의 제목·PaperDesk 링크를 사용자 알림 채널로 보고.
     - 새 PDF는 수신함에 전달하고 PaperDesk가 `<저장 폴더>/<카테고리>/`에 배치하도록 합니다. 기존 PDF를 옮기지 않습니다.
4. **완료 안내**:
   - 생성된 예약 이름·일정·저장 폴더를 요약해 알려 줍니다.
   - **언제든 채팅으로 말하면 키워드·저널·시각·요약 길이·카테고리 등 모든 설정을 바꿀 수 있음**을 분명히 안내합니다.

---

<a id="english-version"></a>

# PaperDesk Installation & Schedule Setup Prompt (for OpenBot Agents)

> The user pastes this prompt (referencing `integrations/openbot/INSTALL_AGENT_PROMPT.md` in `https://github.com/HSoo-Kim/paperdesk`) into a new OpenBot agent.
> Follow **Step 1 → Step 2 (Interview) → Step 3 (Confirm & Create Schedules)** strictly in order. **Never create any schedule before finishing the Step 2 interview and receiving explicit confirmation in Step 3.**

---

## Step 1: Install/Update PaperDesk & Verify Skills

1. **Install or update PaperDesk**
   - Download the latest Windows release (`PaperDesk-<version>-win-x64.zip`) from `https://github.com/HSoo-Kim/paperdesk/releases/latest` and verify its SHA-256. For a fresh install, extract it to a local app folder (e.g., `%LOCALAPPDATA%\Programs\PaperDesk`). For an existing installation, use the app updater without overwriting user data or settings.
   - Verify Python 3.12 (64-bit) is installed (`python --version` or `py -3.12 --version`); if missing, guide the user to install Python 3.12.
   - For packaged builds, run `PaperDesk.exe --check-runtime` to verify readiness and offer to create Start Menu/Desktop shortcuts.
2. **Install bundled skills**
   - Install `integrations/openbot/paperdesk-handoff` and `integrations/openbot/paper-pdf-retrieval` into this OpenBot agent's skill directories (e.g., `.agents/skills/` and `.claude/skills/`) and register them.
   - Note: PaperDesk organizes PDFs under `<storage root>/<category>/`; OpenBot must follow the `paperdesk-handoff` contract and must **not** invent its own numbered folder layout.
   - Append the contents of `integrations/openbot/AGENTS.snippet.md` to this agent's root `AGENTS.md` so every paper find/download request goes through `paper-pdf-retrieval`.
3. **Verify the inbox handoff with one sample file**
   - Using an isolated temporary data directory (or one synthetic sample based on `examples/sample-daily.json`), run `paperdesk-handoff/scripts/paperdesk_inbox.py` and confirm atomic delivery to `inbox/` and receipt creation in `receipts/`. Clean up temporary test files afterward.

---

## Step 2: Interview the User (Mandatory Before Creating Schedules)

**Before creating any schedule, ask all 10 questions below in this exact order and wait for the user's answers.** Questions 1 and 2 are mandatory first questions.

1. **Paper storage folder**
   - Suggest the default `%USERPROFILE%\Documents\PaperDesk\papers` and explain that PaperDesk automatically organizes subfolders as `<storage root>/<category>/`. (Existing installs can keep their already-configured root.)
   - Cloud sync is optional. The default is a local folder on this PC only; if the user wants their PDFs on other devices too, they may pick a folder inside whatever sync service they use (Dropbox, OneDrive, Google Drive, etc.). If they do, tell them to mark that folder "Always keep on this device" (not online-only).
2. **Institutional PDF download via your signed-in browser + browser choice**
   - Recommend **enabled (default: on)** for papers the user's institution subscribes to, strictly via the user's own signed-in browser session and entitlements (never shared credentials or shadow libraries).
   - Auto-detect installed browsers on the machine and ask which browser the user wants to use (Chrome / Edge / Ego Lite / other).
   - If enabled, for Chrome/Edge/other Chromium browsers run `paper-pdf-retrieval/scripts/browser_fetch_pdf.py login` to open the dedicated profile window. This is a fresh profile separate from the user's everyday browser, so it starts with no sign-ins or cookies.
     - **On the campus network (wired or Wi-Fi)**: the institution usually recognizes the campus IP, so no sign-in is needed. In the dedicated window, open one paywalled article page (e.g., ScienceDirect, IEEE Xplore) and confirm the institution's access banner appears; if a cookie consent or human-verification page shows up, let the user handle it once.
     - **Off campus as well**: open `login --url "<your library login or proxy URL>"` and let the user sign in to their institution once (only the user types passwords).
     - Tell the user that skipping this check may leave only open-access copies downloadable. Match the same choice in PaperDesk (`서재 편집` → institutional download).
3. **Research topics, include/exclude keywords, and 3–5 representative seed papers**
   - Ask for core research areas, must-include keywords, exclude keywords, and 3–5 representative papers.
4. **Target journals, conferences, arXiv categories, peer-review preference, and lookback window**
   - Ask which venues/arXiv categories to follow, whether to restrict to peer-reviewed papers or include preprints, and how recent papers should be (e.g., last 7 / 14 / 30 days).
5. **Daily collection schedule**
   - Ask for days of the week, time, timezone, number of papers per run, and whether to fall back to an abstract-only summary when the full-text PDF cannot be retrieved.
6. **Weekly recommendation schedule**
   - Ask for day of the week, time, number of papers, ranking focus (newly published vs. closely related to the user's library vs. balanced), and whether to display a short recommendation reason for each paper.
7. **Summary style & extraction hardware**
   - Ask for summary language, length (brief / standard / detailed), whether to include figures/tables/equations, and GPU vs. CPU preference if using the optional local PDF extractor.
8. **Initial library categories & duplicate/already-read handling**
   - Ask for initial categories (or offer to suggest them from Q3) and how to handle duplicates or already-read papers.
9. **Notification destination**
   - Ask where to send completion notices and PaperDesk links (e.g., OpenBot chat or another user-configured channel).
10. **Model to use**
    - Confirm the user's own **GPT (Codex) or Claude subscription**.
    - **Important**: Do **not** use Gemini for the main agent or scheduled runs that collect papers (searching, visiting publisher sites, downloading PDFs); if selected, politely ask the user to choose their own GPT or Claude subscription instead. A Gemini model is fine for the summary-only writer (agy, below), which only reads PDFs that were already downloaded and verified.
    - Tell the user to pick the model themselves in the OpenBot agent settings; **Claude is recommended** for the main agent.
    - (Optional) Ask whether to delegate summary writing to the Antigravity CLI (`agy`). If yes, install `integrations/openbot/paperdesk-agy` in the same skills folder and let the user set the agy model with the `PDAGY_MODEL` environment variable (default `gemini-4-neon-high`). The main agent then only selects papers, saves PDFs, checks results and notifies.

---

## Step 3: Summarize, Get Explicit Confirmation, and Create Schedules

1. **Summarize all answers**, distinguishing the PDF storage folder from the PaperDesk data folder that holds the inbox and receipts.
2. **Wait for explicit user confirmation** before creating any schedule. Apply any requested edits first.
3. **Create the daily (`daily`) and weekly (`weekly`) schedules in OpenBot**, ensuring each scheduled prompt instructs the agent to:
   - Set the confirmed PDF folder in PaperDesk library settings and use the same PDF folder and actual app data folder for both schedules. Do not automatically move existing PDFs.
   - Use `paper-pdf-retrieval` for PDF retrieval (user's own entitlement only, one paper at a time, mandatory `verify_pdf.py` check, **never** click or solve CAPTCHAs or "I am human" checkboxes—hand any challenge page to the user).
   - Deliver completed results atomically via `paperdesk-handoff` and report the receipt titles and PaperDesk deep links.
   - Deliver new PDFs to the inbox so PaperDesk can place them under the chosen `<storage root>/<category>/`. Do not move existing PDFs.
4. **Finish** by summarizing the created schedules and telling the user they can change any preference later simply by chatting with this agent in plain language.

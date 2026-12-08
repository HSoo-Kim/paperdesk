# 구독 논문 접근 점검 / Subscribed-Paper Access Check

이미 PaperDesk OpenBot 키트를 설치했는데 유료 저널은 안 받아지고 오픈액세스·arXiv본만 받아질 때, 아래 프롬프트를 OpenBot 에이전트에게 그대로 붙여 넣으세요.

If you already installed the PaperDesk OpenBot kit but only open-access or arXiv copies download, paste the prompt below into your OpenBot agent as is.

---

## 한국어 프롬프트

> 공개 저장소 `https://github.com/HSoo-Kim/paperdesk`의 `integrations/openbot/` 최신 문서(특히 `paper-pdf-retrieval/SKILL.md`, `paper-pdf-retrieval/README.md`의 "오픈액세스본만 받아질 때", `AGENTS.snippet.md`)를 읽고, 내 구독 논문 받기 설정을 아래 순서로 점검해 줘. 비밀번호 입력, 사람 확인(CAPTCHA) 클릭은 절대 직접 하지 말고 나에게 넘겨.
>
> 1. 설치된 `paper-pdf-retrieval` 스킬이 공개 저장소 최신본과 같은지 확인하고, 다르면 `install_skill.ps1`로 다시 설치해 줘.
> 2. `python scripts/browser_fetch_pdf.py detect` 결과로 어떤 브라우저와 드라이버를 쓰는지 알려 줘.
> 3. 지금 이 PC가 학교 망에 연결돼 있는지 내게 물어봐.
>    - 학교 망이면: `login --url "<유료 저널 논문 주소 하나>"`로 전용 창을 열어 줘. 내가 학교 이름 접근 표시를 확인하고, 쿠키 동의나 사람 확인이 나오면 직접 처리할게.
>    - 학교 밖이면: 학교 도서관 로그인 주소를 내게 물어보고 그 주소로 전용 창을 열어 줘. 로그인은 내가 직접 할게.
> 4. 내가 끝났다고 하면, 학교가 구독하는 유료 저널 논문 1편을 `browser_fetch_pdf.py`로 임시 폴더에 받아 결과 코드(`ok`, `challenge`, `needs_login`, `no_entitlement`, `error` 등)를 알려 주고, `verify_pdf.py` 통과 여부를 확인한 뒤 임시 파일을 지워 줘. 같은 논문으로 반복하지 마.
> 5. `ok`가 아니면 README 표에 따라 원인과 내가 할 일을 한 줄로 알려 줘.
> 6. 내 `AGENTS.md`에 `AGENTS.snippet.md`의 "논문 원문" 절이 최신으로 들어 있는지 확인하고, 빠진 줄(유료 저널은 브라우저 경로 먼저, 오픈액세스로 대신하면 결과 코드 알리기, Gemini는 수집에 쓰지 않기)이 있으면 추가해도 되는지 물어본 뒤 추가해 줘.
> 7. 예약 작업(매일 수집·주간 추천)이 있으면 그 지시문에도 같은 기준이 들어 있는지 확인하고, 바꿀 내용을 보여 준 뒤 내 확인을 받고 고쳐 줘.
> 8. 수집을 맡는 메인 에이전트 모델이 Gemini라면 GPT(Codex)나 Claude로 바꾸라고 알려 줘. 이미 받은 PDF를 요약하는 agy에는 Gemini를 써도 괜찮아.

---

## English Prompt

> Read the latest docs under `integrations/openbot/` in the public repository `https://github.com/HSoo-Kim/paperdesk` (especially `paper-pdf-retrieval/SKILL.md`, the "When Only Open-Access Copies Download" section of `paper-pdf-retrieval/README.en.md`, and `AGENTS.snippet.md`), then check my subscribed-paper download setup in this order. Never type passwords or click human checks (CAPTCHAs) yourself; hand them to me.
>
> 1. Check that the installed `paper-pdf-retrieval` skill matches the latest version in the public repository; if not, reinstall it with `install_skill.ps1`.
> 2. Tell me which browser and driver `python scripts/browser_fetch_pdf.py detect` reports.
> 3. Ask me whether this PC is on the campus network right now.
>    - On campus: open the dedicated window with `login --url "<one paywalled article URL>"`. I will confirm the institution's access banner and handle any cookie consent or human check myself.
>    - Off campus: ask me for my library login URL and open the dedicated window there. I will sign in myself.
> 4. When I say I am done, download one paywalled article my institution subscribes to with `browser_fetch_pdf.py` into a temp folder, report the result code (`ok`, `challenge`, `needs_login`, `no_entitlement`, `error`, etc.), check whether it passes `verify_pdf.py`, then delete the temp file. Do not repeat with the same article.
> 5. If the result is not `ok`, tell me the cause and what I should do in one line, following the README table.
> 6. Check that my `AGENTS.md` contains the latest "논문 원문" section from `AGENTS.snippet.md`. If lines are missing (browser route first for paywalled articles, report the result code when falling back to open access, do not use Gemini for collection), ask me before adding them.
> 7. If I have scheduled runs (daily collection, weekly recommendations), check that their instructions include the same rules; show me the proposed changes and edit them after I confirm.
> 8. If the main agent that collects papers runs on Gemini, tell me to switch it to GPT (Codex) or Claude. Gemini is fine for agy, which only summarizes PDFs that were already downloaded.

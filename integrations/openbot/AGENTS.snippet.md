<!-- Paste this section into your OpenBot agent's root AGENTS.md -->

## 논문 원문

- 논문 찾기, 원문 PDF 다운로드, PDF 검증 요청이 오면 설치된 `paper-pdf-retrieval` 스킬(`.agents/skills/paper-pdf-retrieval/SKILL.md`, 또는 에이전트 스킬 경로)의 절차와 스크립트를 따른다.
- 사용자 본인의 합법적 접근 권한(캠퍼스 IP, 기관 VPN, 기관 SSO/도서관 프록시, 오픈액세스)만 사용하며, 섀도 라이브러리나 타인 계정은 사용하지 않는다.
- 유료 저널 논문은 오픈액세스로 바로 넘어가지 말고 먼저 사용자 브라우저 경로(`browser_fetch_pdf.py`)로 시도한다. 결국 오픈액세스본·arXiv본으로 대신하면 알림에 그 사실과 브라우저 경로의 결과 코드(`challenge`, `needs_login`, `no_entitlement` 등)를 함께 적는다.
- 논문 수집(검색, 출판사 사이트 방문, PDF 받기)은 메인 에이전트가 맡고 Gemini 모델에는 맡기지 않는다. 이미 받아 검증한 PDF의 요약은 Gemini 계열(agy)에 맡겨도 된다.
- 봇 확인(CAPTCHA)이나 기관 로그인·2FA 화면이 뜨면 클릭하거나 우회하지 않고 해당 창을 열어 둔 채 사용자에게 한 줄로 알리고, 그동안 오픈액세스 경로를 병행한다.
- 모든 PDF는 `verify_pdf.py`로 검증(`--doi`와 `--title` 함께 전달)을 통과한 경우에만 저장하거나 PaperDesk `inbox` 규약으로 전달하며, 이미 저장된 파일은 덮어쓰지 않는다.

## 논문 요약 작성 (선택: paperdesk-agy를 설치한 경우)

- PDF를 저장·검증한 뒤의 추출, 상세 요약 초안, 원문 대조, PaperDesk 전달은 `paperdesk-agy` 스킬로 agy에 맡긴다. 메인 에이전트는 결과 JSON을 확인하고 논문별 제목(PaperDesk 링크)과 분야·주제·방법론을 채팅에 알린다.
- 메인 에이전트와 agy의 모델은 사용자가 설정한 값을 따른다(메인은 Claude 권장, agy는 `PDAGY_MODEL`). 사용자가 정하지 않은 모델로 바꾸지 않는다.
- agy가 실패하거나 확인하지 못한 항목은 지어내지 않고 사유와 함께 알린다.

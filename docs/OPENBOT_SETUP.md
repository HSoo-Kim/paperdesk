# OpenBot으로 PaperDesk 설정하기

한국어 | [English](OPENBOT_SETUP.en.md)

PaperDesk는 앱 안에 자체 스케줄러를 두지 않습니다. 대신 **OpenBot** 에이전트에 매일 논문 수집과 주간 추천을 맡기면, 필요할 때마다 OpenBot 채팅으로 "이 키워드 빼 줘", "오전 8시로 바꿔 줘", "수식 풀이를 더 자세히 써 줘"처럼 자연어로 수정할 수 있고 다음 예약 실행부터 바로 반영됩니다.

---

## 1. 전용 에이전트 만들기

1. [OpenBot 릴리스 페이지](https://github.com/nightly-labs/openbot/releases)에서 Windows용 설치 파일을 내려받아 OpenBot을 설치합니다.
2. OpenBot에서 PaperDesk 전용 에이전트를 하나 새로 만듭니다(예: 이름 `PaperDesk 논문 비서`).
3. 에이전트가 로컬 파일 쓰기와 브라우저 도구(선택)를 사용할 수 있도록 기본 워크스페이스 권한을 확인합니다.

---

## 2. 어떤 모델을 골라야 하나요?

> [!IMPORTANT]
> **메인 에이전트는 반드시 본인의 GPT(Codex) 또는 Claude 구독 모델로 고르세요.**
> **Gemini는 논문 수집(검색, 출판사 사이트 방문, PDF 내려받기)에 쓰지 마세요.** 이미 받아 검증한 PDF를 요약하는 데는 써도 됩니다(아래 agy 절).

- **권장 모델**: 본인의 **OpenAI GPT(Codex)** 또는 **Anthropic Claude** 개인 구독.
- **이유**:
  - 모든 수집·요약은 공용 계정이나 대리 중계 없이 사용자 본인의 구독으로만 실행해야 합니다.
  - 무인 예약 수집과 스킬 실행(`paperdesk-handoff`, `paper-pdf-retrieval`)은 GPT(Codex)와 Claude 환경을 기준으로 설계·검증되었습니다.
  - **수집을 맡는 메인 에이전트에는 Gemini를 쓰지 마세요.** 요약만 맡는 서브 작성자(agy)는 예외입니다.

### 선택: 요약 작성을 agy에 맡길 때

[`paperdesk-agy`](../integrations/openbot/paperdesk-agy/README.md) 키트를 쓰면 메인 에이전트는 논문 선정과 PDF 저장, 결과 확인만 맡습니다. 추출, 초안, 원문 대조, PaperDesk 전달은 Antigravity CLI(`agy`)가 맡습니다.

- 두 모델 모두 **사용자가 직접 설정**합니다. PaperDesk가 모델을 정하지 않습니다.
- **메인 에이전트**: OpenBot에서 고릅니다. **Claude를 권장합니다.**
- **agy(서브 작성자)**: 환경 변수 `PDAGY_MODEL`로 정합니다(기본값 `gemini-4-neon-high`). agy는 메인 에이전트가 이미 받아 검증한 PDF만 읽고 요약하며 웹사이트에 접속하지 않습니다. 메인 에이전트가 결과를 다시 확인하고 알리는 구조라, 여기서는 Gemini 계열 모델을 써도 됩니다.

---

## 3. 설치·예약 프롬프트 복사해 보내기

새로 만든 OpenBot 에이전트 채팅창에 아래 문장을 그대로 복사해 보내세요.

```text
https://github.com/HSoo-Kim/paperdesk 의 integrations/openbot/INSTALL_AGENT_PROMPT.md 를 읽고 그 지침대로 PaperDesk를 설치하고, 매일 논문 수집과 주간 추천을 설정해 줘. 설정 전에 필요한 질문을 먼저 해 줘.
```

에이전트는 다음 순서로 진행합니다:
1. PaperDesk 최신 릴리스를 설치(또는 업데이트)하고 번들 스킬(`paperdesk-handoff`, `paper-pdf-retrieval`)을 등록한 뒤 샘플 파일 1건으로 수신함 전달을 검증합니다.
2. 예약을 만들기 전에 **10가지 설정 질문**(논문 저장 폴더, 학교·기관 구독 PDF 자동 다운로드 여부와 사용 브라우저, 연구 분야·키워드·대표 논문, 저널·학회·arXiv, 매일 수집·주간 추천 일정, 요약 스타일, 카테고리, 알림 채널, 모델)을 차례대로 묻습니다.
3. 답변을 요약해 최종 확인을 받은 뒤 OpenBot 예약을 생성합니다.

---

## 4. 설정 후 바꾸고 싶을 때

설정이 끝난 뒤에도 에이전트에게 편하게 말로 요청하면 됩니다:

- *"관심 키워드에 'diffusion models'를 추가하고, 제외 키워드에 'survey'를 넣어 줘."*
- *"매일 수집 시각을 평일 오전 8시 30분으로 바꾸고 편수는 2편으로 줄여 줘."*
- *"주간 추천은 매주 월요일 오전 9시에 내 서재와 연관된 논문 위주로 5편 추천해 줘."*
- *"요약에 핵심 수식의 기호 설명을 꼭 넣어 줘."*

PaperDesk 수신 규약과 수동 검증 방법은 [`OPENBOT.md`](../OPENBOT.md)를 참고하세요.

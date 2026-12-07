# paperdesk-agy — 논문 요약 작성을 agy에 맡기기 (선택)

한국어 | [English](README.en.md)

OpenBot 메인 에이전트가 논문을 찾고 PDF를 저장하면, 그 뒤의 일은 Antigravity CLI(`agy`)가 맡습니다. 원문 추출, 상세 요약 초안, 원문 대조와 확정, PaperDesk 전달까지 agy가 처리합니다. 메인 에이전트는 결과를 확인하고 채팅으로 알립니다.

| 단계 | 담당 |
|---|---|
| 논문 검색·선정, PDF 저장, 제목·DOI 확인, 실행 파일 작성 | 메인 에이전트 |
| PDF 추출(MinerU·PyMuPDF), 그림 렌더링 | agy 초안 세션 |
| 상세 요약 초안 | agy 초안 세션 |
| 원문과 수치·수식·그림·근거 대조, 확정본 | agy 검증 세션(새 세션) |
| 형식 검사, PaperDesk `inbox` 전달, 수신·그림·PDF 확인 | agy 전달 세션(새 세션) |
| 결과 확인과 채팅 알림 | 메인 에이전트 |

이 키트는 선택 사항입니다. 쓰지 않아도 메인 에이전트가 `paperdesk-handoff`로 직접 요약을 전달할 수 있습니다.

---

## 1. 모델은 사용자가 직접 설정합니다

PaperDesk는 모델을 정해 두지 않습니다. 두 모델 모두 사용자 본인의 구독·로그인으로 설정하세요.

- **메인 에이전트(OpenBot)**: OpenBot 에이전트 설정에서 고릅니다. **Claude를 권장합니다.** 논문 선정, PDF 검증, 결과 재확인과 알림처럼 판단이 필요한 일을 맡기 때문입니다. GPT(Codex)도 쓸 수 있습니다. 무인 예약의 메인 에이전트로 Gemini는 권장하지 않습니다([OpenBot 설정 안내](../../../docs/OPENBOT_SETUP.md) 참고).
- **서브 작성자(agy)**: 환경 변수 `PDAGY_MODEL`로 정합니다. 기본값은 `gemini-4-neon-high`이며, 본인 agy 계정에서 쓸 수 있는 다른 모델로 바꿀 수 있습니다.

```powershell
# 예: agy 모델을 바꿀 때 (사용자 환경 변수)
[Environment]::SetEnvironmentVariable("PDAGY_MODEL", "<내 agy 모델 이름>", "User")
```

---

## 2. 준비물

- Windows, Python 3.12
- 로그인된 `agy` CLI (`agy --help`가 동작해야 합니다)
- 실행 중인 PaperDesk (기본 `http://127.0.0.1:8765`)
- PaperDesk PDF 추출기(`extractor\extract.ps1`과 `extractor\.venv`)
- 같은 스킬 폴더에 설치된 [`paperdesk-handoff`](../paperdesk-handoff/README.md)

## 3. 설치

이 폴더를 OpenBot 에이전트의 스킬 폴더에 `paperdesk-handoff`와 나란히 복사합니다.

```text
<에이전트 작업공간>\.agents\skills\
  paperdesk-handoff\
  paperdesk-agy\        ← 이 폴더
```

그다음 에이전트에게 "paperdesk-agy 스킬로 오늘 논문 요약을 agy에 맡겨 줘"처럼 요청하거나, 예약 루틴 지시문에 [`SKILL.md`](SKILL.md)의 절차를 넣습니다.

## 4. 실행

메인 에이전트가 PDF를 저장하고 확인한 뒤 실행 파일(JSON)을 만들고 실행합니다.

```json
{
  "kind": "daily",
  "date": "2026-12-08",
  "runId": "openbot-2026-12-08-daily",
  "deliverBy": "08:50",
  "papers": [{
    "rank": 1, "title": "...", "authors": ["..."], "journal": "...", "year": 2026,
    "doi": "10.xxxx/...", "url": "https://...", "published": "2026-12-03", "codeUrl": "",
    "pdf": "D:\\papers\\paper.pdf", "pdfPath": "paper.pdf", "topic": "..."
  }]
}
```

```powershell
python -X utf8 .agents\skills\paperdesk-agy\scripts\paperdesk_agy.py --manifest run.json
```

- `deliverBy`(KST, 선택): 이 시각 전에 전달을 마치도록 세션 시간을 줄입니다.
- `kind: weekly`에서는 `reuse`(기존 요약 재사용)와 `noPdf`(원문 미확보) 편을 함께 넣을 수 있습니다. 이때 `reason`과 `tags`를 직접 넣습니다.
- 결과는 JSON 한 개로 출력됩니다. 전달 상태, 논문별 캘린더 3항목(분야·주제·방법론), PaperDesk 링크, 검증에서 고친 수, 확인하지 못한 항목, 세션 삭제 여부가 들어 있습니다. 메인 에이전트는 이 값으로 알림을 씁니다.
- 논문 한 편에 약 25분이 걸립니다(초안 10~12분, 원문 대조 12~14분, 전달 1분). 여러 편은 동시에 처리합니다.

## 5. 안전 장치

- agy는 `PDAGY_WORK_ROOT` 아래 회차별 작업 폴더만 읽고 씁니다. 사용자 폴더, Windows, Program Files 접근은 세션 설정으로 막습니다. 그래서 작업 폴더는 사용자 프로필 밖(기본 `C:\PaperDeskAgy`)에 둡니다.
- 인터넷, URL 읽기, MCP 도구는 막혀 있습니다. 셸 명령은 단계별로 정해진 `pd_*.py` 명령만 허용합니다.
- 검증은 초안과 다른 새 세션이 원문으로 다시 합니다. 확인하지 못한 항목은 결과에 그대로 남깁니다.
- 전달은 회차당 한 번만 됩니다. agy 전달이 실패하면 스크립트가 형식 검사를 통과한 편만 직접 전달합니다.
- 모든 agy 대화 기록은 끝날 때 지우고 삭제를 확인합니다. 작업 폴더도 지웁니다(`--keep`으로 남길 수 있음).

## 6. 환경 변수 (모두 선택)

| 이름 | 뜻 | 기본값 |
|---|---|---|
| `PDAGY_MODEL` | agy 모델 | `gemini-4-neon-high` |
| `PDAGY_AGY` | agy 실행 파일 | `agy` |
| `PDAGY_WORK_ROOT` | agy 작업 폴더(사용자 프로필 밖) | `C:\PaperDeskAgy` |
| `PAPERDESK_DATA_DIR` | PaperDesk 데이터 폴더(`inbox`, `local\extracted`) | `PAPERDESK_DIR`, 없으면 `%LOCALAPPDATA%\PaperDesk` |
| `PDAGY_EXTRACTOR_DIR` | PaperDesk 추출기 폴더 | `PAPERDESK_APP_ROOT` 또는 데이터 폴더 아래 `extractor` |
| `PAPERDESK_PDF_ROOT` | `pdfPath`의 기준 폴더 | `paperdesk-handoff` 기본값 |
| `PAPERDESK_URL` | PaperDesk 주소 | `http://127.0.0.1:8765` |
| `PDAGY_AUDIENCE` | 요약 독자 설명 | `해당 분야 연구자` |

## 7. 요약 형식 바꾸기

작성 규칙은 [`scripts/prompts.py`](scripts/prompts.py) 한 곳에 있습니다. 형식 검사는 [`scripts/pd_deliver.py`](scripts/pd_deliver.py)의 `check_summary`가 합니다. 규칙을 바꾸면 두 파일을 함께 고치세요.

기본 규칙은 다음과 같습니다.

- `[ 30초 아침 브리핑 ]` 아래에 캘린더용 `- 분야:`, `- 주제:`, `- 방법론:`을 둡니다.
- 1~6절은 개조식으로 쓰고 문장은 `~다`로 끝냅니다.
- 처리 단계는 `- 1단계(…):` 글머리로 씁니다. PaperDesk는 줄 맨 앞의 `1. `을 절 제목으로 읽습니다.
- 근거는 `표 3 · PDF 8쪽` 형식으로 답니다.
- 수식은 `\( \)`·`\[ \]` LaTeX로 씁니다.
- 그림은 5개 이하로 넣습니다.
- 분량은 공백 제외 2,800~4,200자입니다.

## 8. 테스트

```powershell
python -X utf8 -m unittest discover -s integrations\openbot\paperdesk-agy\tests -v
```

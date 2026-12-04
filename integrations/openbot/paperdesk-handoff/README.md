# paperdesk-handoff

OpenBot 논문 에이전트가 일일 상세 요약(`daily`)과 주간 추천(`weekly`)을 마친 뒤, 결과를 PaperDesk 로컬 `inbox/`에 원자적으로 전달하고 `receipts/` 영수증으로 반영 결과를 확인하는 스킬입니다.

## 폴더 구성

- `SKILL.md` — OpenBot 에이전트용 지침(호출 시점, JSON 스키마, 스크립트 실행, 영수증 보고, 실패 대응)
- `scripts/paperdesk_inbox.py` — 검증·`pdfPath` 정규화·원자적 쓰기·영수증 대기 CLI (Python 3.10+ 표준 라이브러리만 사용)
- `tests/test_paperdesk_inbox.py` — 임시 디렉터리 기반 `unittest` 테스트 스위트
- `README.md` — 설치 및 사용 안내

## 설치 방법

가장 쉬운 방법은 [`../INSTALL_AGENT_PROMPT.md`](../INSTALL_AGENT_PROMPT.md)를 사용해 OpenBot 에이전트가 자동으로 설치·검증하도록 하는 것입니다. 수동으로 설치하려면 아래 절차를 따르세요.

### 1. 스킬 폴더 복사

`paperdesk-handoff` 폴더를 사용 중인 OpenBot 에이전트의 스킬 경로(`.agents/skills/` 및 `.claude/skills/`)에 복사합니다.

```powershell
$agentDir = "<OpenBot 에이전트 폴더 경로>"
Copy-Item -Recurse -Force ".\paperdesk-handoff" (Join-Path $agentDir ".agents\skills\paperdesk-handoff")
Copy-Item -Recurse -Force ".\paperdesk-handoff" (Join-Path $agentDir ".claude\skills\paperdesk-handoff")
```

### 2. OpenBot에 스킬 등록

OpenBot 채팅에서 `paperdesk-handoff` 스킬을 등록하고, 일일 수집·주간 추천 예약 지침에 다음 한 줄을 포함합니다:

```text
요약/추천을 끝낸 뒤 paperdesk-handoff 스킬로 PaperDesk에 전달하고 영수증의 제목과 링크를 알려줘
```

## CLI 사용법 및 기본 경로

```powershell
python scripts/paperdesk_inbox.py --input run.json [--paperdesk-dir DIR] [--pdf-root DIR] [--wait SECONDS]
```

| 옵션 | 환경 변수 | 기본값 |
|---|---|---|
| `--paperdesk-dir` | `PAPERDESK_DATA_DIR` / `PAPERDESK_DIR` | `%LOCALAPPDATA%\PaperDesk` |
| `--pdf-root` | `PAPERDESK_PDF_ROOT` | 설정된 `논문 저장 폴더` (신규 설치 기본값: `%USERPROFILE%\Documents\PaperDesk\papers`) |
| `--wait` | — | `15` (초; `0`이면 대기 생략) |

## PDF 배치 원칙

- OpenBot은 PDF 파일을 PaperDesk `inbox/`에 내려놓거나 기존 저장 폴더 내 경로를 참조하기만 합니다.
- PaperDesk가 수집 시점에 카테고리 하위 폴더(`<논문 저장 폴더>/<카테고리 폴더>/<파일명>`, 미분류는 `미분류`)로 복사·검증(크기+SHA-256)한 뒤 `inbox/` 스테이징 원본만 정리합니다.
- 앱이 꺼져 있을 때 전달된 항목은 다음 PaperDesk 시작 시 자동 배치됩니다.

## 검증 방법

```powershell
cd paperdesk-handoff
python -B -m unittest discover -s tests -v
```

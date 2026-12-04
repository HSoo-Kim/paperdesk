---
name: paperdesk-handoff
description: Deliver OpenBot's completed daily paper summaries (daily) and weekly paper recommendations (weekly) atomically to PaperDesk's local inbox, verify ingestion via receipts, and report PaperDesk deep links. Use immediately after finishing a daily summary or weekly recommendation run.
example-prompt: 방금 작성한 일일 논문 상세 요약을 PaperDesk에 전달하고 영수증의 제목과 링크를 알려줘.
---

# PaperDesk 로컬 전달(Handoff)

일일 상세 요약(`daily`)과 주간 추천(`weekly`) 결과를 PaperDesk의 로컬 `inbox/`에 원자적으로 전달하고, `receipts/` 영수증으로 반영 결과를 확인한 뒤 사용자에게 논문 제목과 PaperDesk 링크를 보고하는 스킬이다.

`scripts/...` 경로는 이 `SKILL.md`가 위치한 스킬 폴더 기준 상대 경로이다(설치 경로 예: `.agents/skills/paperdesk-handoff/scripts/` 또는 `.claude/skills/paperdesk-handoff/scripts/`).

## 언제 사용하는가

1. **일일 상세 요약** 작성을 마친 직후 `kind: "daily"`로 호출한다.
2. **주간 추천** 작성을 마친 직후 `kind: "weekly"`로 호출한다.
3. 추가 상세 요약을 작성해 PaperDesk에 반영해야 할 때도 `kind: "daily"`로 호출할 수 있다.
4. **실제로 요약하거나 추천한 논문만** 포함한다.
   - 검증되지 않았거나 이번 회차에 다루지 않은 가짜 항목을 절대 만들어 넣지 않는다.
   - 1편만 요약/추천했으면 1개만 넣고, 해당 날짜에 새 논문이 없으면 `papers: []`로 빈 날을 그대로 전달한다.

## PDF 저장 폴더 규칙

- PDF 저장 구조는 PaperDesk가 `<저장 폴더>/<카테고리>/` 규칙으로 관리한다(기본 저장 폴더: `PAPERDESK_PDF_ROOT`, 미설정 시 `%USERPROFILE%\Documents\PaperDesk\papers`).
- **OpenBot이 임의의 번호 폴더 구조(예: `1. Topic/1_[...]`)를 새로 만들어 쓰지 않는다.** 사용자의 기존 카테고리 이름에 맞춰 `<저장 폴더>/<카테고리>/<파일명>.pdf`로 두고, JSON의 `pdfPath`에는 저장 폴더 기준 상대 POSIX 경로(`<카테고리>/<파일명>.pdf`)를 적는다.

## 전달할 JSON 구성 규칙

임시 파일(예: 시스템 임시 폴더의 `paperdesk-run-<date>-<kind>.json`)을 **UTF-8(BOM 없음)**으로 작성한다. 전달이 끝나면 임시 입력 파일은 삭제한다.

```json
{
  "schemaVersion": 1,
  "kind": "daily",
  "date": "2026-12-03",
  "runId": "openbot-2026-12-03-daily-0900",
  "source": "OpenBot",
  "papers": [
    {
      "title": "SparseGraphFormer: Linear-Time Attention for Large-Scale Graph Representation Learning",
      "topic": "머신러닝",
      "year": 2025,
      "journal": "Journal of Machine Learning Research",
      "doi": "10.1000/jmlr.2025.000001",
      "url": "https://doi.org/10.1000/jmlr.2025.000001",
      "authors": ["A. Kim", "B. Park"],
      "pdfPath": "머신러닝/2025_SparseGraphFormer.pdf",
      "rank": 1,
      "reason": "대규모 그래프에서 선형 시간 어텐션을 달성하면서 장거리 의존성을 정량 검증함",
      "tags": ["머신러닝", "그래프 신경망", "어텐션"],
      "summary": "### 0. 핵심 브리핑\n...(방금 작성한 전체 Markdown 요약 본문)..."
    }
  ]
}
```

### 최상위 필드

| 필드 | 필수 | 규칙 |
|---|---|---|
| `schemaVersion` | 필수 | 정수 `1` |
| `kind` | 필수 | `"daily"` (일일 상세 요약) 또는 `"weekly"` (주간 추천) |
| `date` | 필수 | `"YYYY-MM-DD"`, 사용자 시간대 기준 발행일 |
| `runId` | 필수 | 비어 있지 않은 문자열(1~128자). 예: `openbot-2026-12-03-daily-0900`, `openbot-2026-12-03-weekly-0900` |
| `source` | 선택 | 기본값 `"OpenBot"` |
| `papers` | 필수 | 논문 객체 배열. 빈 날은 `[]` 허용 |

### `papers[]` 항목 필드

- `title` (필수): 논문 원제(비어 있지 않은 문자열).
- `topic` (권장): 서재 카테고리 이름(예: `"머신러닝"`, `"자연어 처리"`, `"컴퓨터 비전"`).
- `year` (권장): 출판 연도 정수(1900~2100). 미상이면 생략 또는 `null`.
- `journal` (권장): 저널 또는 학회명.
- `doi` (권장): DOI 문자열(`10.xxxx/...` 권장; `https://doi.org/...` 형식도 PaperDesk가 정규화).
- `url` (권장): 공식 논문 URL.
- `authors` (권장): 저자 이름 문자열 배열(예: `["A. Kim", "B. Park"]`).
- `pdfPath` (선택): OpenBot이 내려받은 PDF를 `inbox/` 스테이징 폴더에 두고 상대 경로(예: `pdfs/paper.pdf`)를 적거나, 이미 저장 폴더(`PAPERDESK_PDF_ROOT`) 안에 있는 파일의 상대 POSIX 경로(`/` 구분자)를 기록한다.
  - `inbox/` 스테이징 경로로 전달하면 PaperDesk가 수집 시 `<논문 저장 폴더>/<카테고리 폴더>/<파일명>`으로 복사·검증(크기+SHA-256)해 배치한 뒤 `inbox/` 스테이징 원본만 정리한다. 앱이 꺼져 있으면 다음 시작 시 자동 배치된다.
  - 허용 폴더 바깥 경로나 `..` 상위 탐색 경로는 오류로 거부한다.
  - 원문 PDF를 저장하지 않았으면 `""`로 둔다.
- `rank` (선택): 1부터 시작하는 순위 정수(생략 시 배열 순서 1, 2, … 자동 부여).
- `reason` (권장): 정독 또는 추천 이유(1~2문장).
- `tags` (선택): 핵심 키워드·태그 문자열 배열.
- `summary` (선택):
  - `daily`: 방금 작성한 **전체 Markdown 상세 요약 원문 그대로**를 넣는다. 축약하거나 일부만 넣지 않는다.
  - `weekly`: 상세 요약이 없으면 빈 문자열 `""`을 넣는다(PaperDesk는 `weekly`의 빈 `summary: ""`로 기존 `daily` 상세 요약을 지우지 않는다).

## 스크립트 호출 방법

```powershell
python scripts/paperdesk_inbox.py --input "<임시-run.json 경로>" --wait 15
```

### 주요 옵션

- `--input` (필수): 전달할 run JSON 파일 경로.
- `--paperdesk-dir` (선택): PaperDesk 데이터 디렉터리. 생략 시 환경변수 `PAPERDESK_DATA_DIR`, `PAPERDESK_DIR`, 미설정 시 `%LOCALAPPDATA%\PaperDesk`.
- `--pdf-root` (선택): 원문 PDF 저장 폴더. 생략 시 환경변수 `PAPERDESK_PDF_ROOT` 또는 설정된 `논문 저장 폴더`.
- `--wait` (선택): PaperDesk가 실행 중(`GET http://127.0.0.1:8765/api/state` 응답)일 때 수집을 1회 트리거하고 `receipts/` 영수증을 대기할 최대 시간(초, 기본 `15`, 0.5초 간격 폴링). `0`이면 대기하지 않고 즉시 종료한다. PaperDesk 주소가 다르면 환경변수 `PAPERDESK_URL`로 바꾼다.

스크립트는 사전 검증 → `pdfPath` 정규화 → `inbox/<date>-<kind>-<runId-slug>.json.tmp` 원자적 기록(`flush` + `fsync` + `os.replace`) → 영수증 확인을 수행한 뒤, 표준출력(stdout)으로 단일 JSON 객체를 출력한다.

## 결과 해석 및 사용자 보고

stdout JSON 구조:

```json
{
  "status": "delivered | queued | failed",
  "inboxFile": "C:/.../PaperDesk/inbox/2026-12-03-daily-....json",
  "receipt": { "...PaperDesk 영수증 원본..." },
  "titles": ["..."],
  "deepLinks": ["http://127.0.0.1:8765/#paper/p-..."],
  "warnings": [],
  "errors": []
}
```

1. **`status: "delivered"` (종료 코드 0)**:
   - 영수증(`receipt`)의 `titles`와 `deepLinks`를 짝지어 사용자에게 보고한다.
   - 논문별로 제목, PaperDesk 바로가기 링크(`deepLink`), 신규/갱신 여부(`receipt.papers[].action`), PDF 연결 여부(`pdfLinked`)를 간결하게 안내한다.
   - `papers: []`인 빈 날이면 해당 날짜에 새 논문 0편으로 정상 기록되었음을 알린다.
   - `warnings`가 있으면(예: `pdfPath` 파일 미존재 경고) 함께 알린다.
2. **`status: "queued"` (종료 코드 0)**:
   - `inboxFile`에 안전하게 전달되었음을 알리고, PaperDesk가 현재 실행 중이 아니므로 다음 PaperDesk 시작 시 자동 수집된다고 안내한다.
   - 아직 영수증이 없으므로 PaperDesk 딥링크를 임의로 만들어 적지 않는다.
3. **`status: "failed"` (종료 코드 1)**:
   - 아래 실패 대응 규칙을 따른다.

## 실패 시 대응 및 절대 금지 규칙

- `status: "failed"`이거나 종료 코드가 0이 아니면 `errors`(및 영수증이 있는 경우 `receipt.errors`)를 **있는 그대로 사용자에게 보고**한다.
- **내용을 임의로 수정해 조용히 재시도하지 않는다.** 특히 검증 실패나 동일 파일명 충돌이 났을 때 논문 제목·요약·메타데이터를 바꾸거나 기존 `inbox/*.json`을 강제로 덮어쓰지 않는다.
- **PaperDesk의 `library/` 또는 `mine/` 하위 파일(`meta.json`, `original.json`, `original.md`, `mine/overlay.md`, `issues/*.json` 등)을 절대 직접 읽거나 수정·삭제하지 않는다.** (사용자 메모·수정본 보호)
- **PaperDesk 소스 코드나 설정, OpenBot 예약 작업(schedule)을 임의로 수정하지 않는다.**
- PaperDesk 관리 폴더 바깥의 사용자 파일은 이동·수정·삭제하지 않는다. PDF 최종 폴더 배치는 PaperDesk에 맡긴다.

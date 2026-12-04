# OpenBot → PaperDesk 로컬 전달(Handoff) 가이드

이 문서는 OpenBot의 일일 상세 요약(`daily`)과 주간 추천(`weekly`) 결과를 PaperDesk 로컬 데이터 서비스에 안전하게 전달하는 규약을 설명합니다.

처음 설정하는 경우 [`docs/OPENBOT_SETUP.md`](docs/OPENBOT_SETUP.md)와 [`integrations/openbot/INSTALL_AGENT_PROMPT.md`](integrations/openbot/INSTALL_AGENT_PROMPT.md)를 사용하면, OpenBot 에이전트가 인터뷰를 거쳐 사용자 맞춤 수집·추천 예약을 자동으로 만들어 줍니다.

> **중요 원칙**
> - PaperDesk에는 앱 내 스케줄러가 없으며, 정기 수집·추천 예약은 사용자가 OpenBot에서 직접 관리합니다.
> - PaperDesk 백엔드는 OpenBot 예약 작업을 등록하거나 수정하지 않습니다.
> - OpenBot은 `inbox/`에 결과 JSON을 **원자적으로 전달**하고 `receipts/`의 영수증만 확인합니다. `library/papers/*/mine/`(사용자 메모·수정본)은 절대 직접 수정하지 않습니다.
> - PDF 저장 구조는 `<저장 폴더>/<카테고리>/` 규칙을 따르며, OpenBot이 별도의 임의 번호 폴더 구조를 새로 만들지 않습니다.

---

## 1. 경로와 환경 변수

| 항목 | 기본 경로 | 환경 변수 | 비고 |
|---|---|---|---|
| 데이터 루트 | 패키지 설치: `%LOCALAPPDATA%\PaperDesk`<br>소스 실행: `server.py`가 있는 폴더 | `PAPERDESK_DATA_DIR` | `inbox/`, `receipts/`, `library/`, `custom/`, `local/`이 위치 |
| 원문 PDF 저장 폴더 | `%USERPROFILE%\Documents\PaperDesk\papers` (신규 설치 기본값; 기존 설치는 설정 유지) | `PAPERDESK_PDF_ROOT` 또는 설정 `논문 저장 폴더` | `<저장 폴더>/<카테고리 폴더>/<파일명>` 규칙으로 PaperDesk가 배치 |
| 수신함 | `<DATA_DIR>/inbox/` | — | OpenBot이 완성된 `*.json`과 전달할 PDF를 내려놓는 스테이징 폴더 |
| 수신 영수증 | `<DATA_DIR>/receipts/` | — | PaperDesk가 처리 성공/실패 결과를 JSON으로 기록 |

> `extractor/` 및 `local/extracted/` 폴더는 원문 탐색 대상에서 항상 제외됩니다.

---

## 2. 원자적 파일 전달 규칙 (필수)

PaperDesk는 서버 시작 시점, `GET /api/state`, `POST /api/refresh` 호출 시 `inbox/*.json`을 자동 수집합니다. 반쯤 쓰인 파일을 읽지 않도록 반드시 **임시 확장자로 작성 후 이름 변경(atomic rename)** 절차를 따르세요.

1. 임시 파일에 UTF-8(BOM 없음) JSON 전체를 기록합니다.
   - 예: `inbox/2026-12-03-daily.json.tmp`
   - PaperDesk는 `.tmp`, `.part`, `.writing` 및 `.` 또는 `~`로 시작하는 파일을 무시합니다.
2. 파일 버퍼를 플러시(`flush` / `fsync`)하고 닫습니다.
3. 완성된 파일을 `.json`으로 이름 변경합니다.
   - 예: `inbox/2026-12-03-daily.json`
4. **원본 보존 & 멱등성(Idempotence):**
   - PaperDesk는 `inbox/*.json` 원본 파일을 삭제하거나 수정하지 않고 그대로 보존합니다.
   - 같은 파일(동일 내용 SHA-256)이나 같은 `runId`/`(date, kind)`가 다시 들어와도 논문, 발행 기록, 영수증이 중복 생성되지 않습니다.

---

## 3. 입력 JSON 스키마 (`schemaVersion: 1`)

예시 파일은 `inbox/` 바깥의 [`examples/sample-daily.json`](examples/sample-daily.json)과 [`examples/sample-weekly.json`](examples/sample-weekly.json)을 참고하세요.

```json
{
  "schemaVersion": 1,
  "kind": "daily",
  "date": "2026-12-03",
  "runId": "openbot-2026-12-03-daily-0900",
  "source": "OpenBot",
  "papers": [
    {
      "title": "논문 원제 (필수, 비어 있지 않은 문자열)",
      "topic": "머신러닝",
      "year": 2025,
      "journal": "Journal of Machine Learning Research",
      "doi": "10.1000/jmlr.2025.000001",
      "url": "https://doi.org/10.1000/jmlr.2025.000001",
      "authors": ["A. Kim", "B. Park"],
      "pdfPath": "머신러닝/2025_SparseGraphFormer.pdf",
      "rank": 1,
      "reason": "정독 또는 추천 이유 (1~2문장)",
      "tags": ["머신러닝", "그래프 신경망"],
      "summary": "Markdown 본문 (weekly 추천만 있는 경우 빈 문자열 \"\" 허용)"
    }
  ]
}
```

### 최상위 필드 규칙

| 필드 | 필수 | 형식 | 설명 |
|---|---|---|---|
| `schemaVersion` | 예 | `1` | 현재 지원 버전은 `1` |
| `kind` | 예 | `"daily"` \| `"weekly"` | 일일 상세 요약(`daily`) 또는 주간 추천(`weekly`) |
| `date` | 예 | `"YYYY-MM-DD"` | 사용자 시간대 기준 발행일 |
| `runId` | 예 | 문자열 (1~128자) | 실행 식별자 (예: `openbot-2026-12-03-daily-0900`) |
| `source` | 아니오 | 문자열 | 기본값 `"OpenBot"` |
| `papers` | 예 | 배열 (`[]` 허용) | 빈 날은 `[]`, 1편만 있으면 1개만 전달 (가짜 항목 금지) |

### `papers[]` 항목 규칙

- `title` (필수): 논문 제목.
- `topic` (권장): 서재 카테고리 이름(예: `"머신러닝"`, `"자연어 처리"`).
- `doi` (권장): `https://doi.org/...` 또는 `doi:...` 형태여도 자동 정규화됩니다.
- `pdfPath` (선택): 아래 두 가지 중 하나를 지정합니다.
  1. **수신함 스테이징 PDF** (`inbox/` 내부 상대 경로, 예: `staged/paper.pdf` 또는 `paper.pdf`): OpenBot이 PDF를 `inbox/`에 내려놓으면 PaperDesk가 `<논문 저장 폴더>/<카테고리 폴더>/[연도_저널약어] 제목.pdf`로 안전하게 복사·검증(크기+SHA-256)한 뒤 스테이징 원본만 정리합니다. 기존 파일은 덮어쓰지 않고 ` (2)` 접미사를 붙입니다.
  2. **기존 저장 폴더 내 PDF** (`PAPERDESK_PDF_ROOT` 기준 상대 경로, 예: `머신러닝/2025_SparseGraphFormer.pdf`): 이미 저장 폴더에 있는 파일은 그대로 연결하며, PaperDesk 관리 폴더 바깥의 사용자 파일은 절대 삭제하지 않습니다.
  - 앱이 꺼져 있을 때 `inbox/`에 내려놓은 JSON과 PDF는 다음 PaperDesk 시작 시 자동으로 수집·배치됩니다.
  - `..` 등 상위 경로 탐색이나 허용 폴더 바깥 경로는 보안상 연결이 거부되며, 영수증 `warnings`에 기록됩니다.
- `summary` (선택): `daily`에는 상세 요약(0~6절 Markdown)을 넣고, `weekly`에서 상세 요약이 없으면 `""`로 비워 둡니다.
  - 원문 그림을 요약 안에 표시하려면 선택형 로컬 PDF 추출기가 기본 출력 폴더 `local/extracted/`에 생성한 PNG를 독립 문단에 `![그림 4 · PDF 6쪽](/figures/<manifest.slug>/figures/fig_04_p06.png)`처럼 참조합니다. 실제 추출 목록의 파일 이름을 그대로 쓰고, 수신 후 그림 URL과 PDF 연결을 확인합니다.
- `reason` / `rank` (선택): 추천 이유와 1부터 시작하는 순위. `rank`를 생략하면 배열 순서(1, 2, …)가 부여됩니다.
- `tags` 또는 `keywords` (선택): 문자열 배열.

---

## 4. 중복 병합·사용자 메모 보호·이력 보존 규칙

1. **안정 ID(Stable ID) 병합 순서:** `정규화 DOI` → `정규화 pdfPath` → `정규화 제목`.
2. **일일/주간 동시 출현 보호:**
   - 같은 논문이 같은 날 `daily`와 `weekly`에 모두 들어와도 논문 레코드는 **1건의 안정 ID**로 유지됩니다.
   - 발행 기록은 `library/issues/<YYYY-MM-DD>_daily.json`과 `library/issues/<YYYY-MM-DD>_weekly.json`으로 분리 저장되며, 과거 날짜 발행 기록은 삭제되지 않습니다.
   - `weekly` 항목의 빈 `summary: ""`가 기존 `daily` 원본 요약을 지우지 않습니다.
3. **사용자 편집 파일 분리:**
   - OpenBot 원본은 `library/papers/<id>/source/` (`original.json`, `original.md`, `runs/*.json`)에만 저장됩니다.
   - 사용자의 메모·요약 수정본·태그·저장 여부는 `library/papers/<id>/mine/overlay.md`에 분리 저장되므로, OpenBot 재수신이나 재실행이 사용자 메모를 절대 덮어쓰지 않습니다.

---

## 5. 수신 영수증(`receipts/`) 확인 방법

`inbox/<이름>.json`이 처리되면 `receipts/<이름>_<sha256앞12자>.json`에 영수증이 생성됩니다.

### 성공 영수증 예시

```json
{
  "schemaVersion": 1,
  "status": "success",
  "processedAt": "2026-12-03T09:01:02+09:00",
  "sourceFile": "2026-12-03-daily.json",
  "sourceSha256": "...",
  "kind": "daily",
  "date": "2026-12-03",
  "runId": "openbot-2026-12-03-daily-0900",
  "counts": {
    "received": 2,
    "created": 2,
    "updated": 0,
    "skipped": 0,
    "failed": 0
  },
  "papers": [
    {
      "id": "p-...",
      "title": "SparseGraphFormer: ...",
      "action": "created",
      "pdfLinked": true,
      "deepLink": "http://127.0.0.1:8765/#paper/p-...",
      "apiLink": "/api/paper/p-...",
      "pdfLink": "/pdf/p-..."
    }
  ],
  "titles": ["SparseGraphFormer: ..."],
  "deepLinks": ["http://127.0.0.1:8765/#paper/p-..."],
  "warnings": [],
  "errors": []
}
```

### 실패 영수증

JSON 문법 오류, 지원하지 않는 `schemaVersion`, 필수 필드 누락 등이 있으면 `status: "failure"`, `counts.failed: 1`, `errors: ["..."]`가 기록됩니다. 원본 `inbox/*.json`은 그대로 보존되므로 내용을 고쳐 다시 저장(새 해시)하면 자동 재처리됩니다.

---

## 6. 격리 환경 수동 검증 방법 (실제 서재 비접촉)

실제 서재나 OpenBot 예약을 건드리지 않고 임시 디렉터리에서 먼저 검증하세요.

```powershell
$tmpData = Join-Path $env:TEMP "paperdesk-test-data"
$tmpPdf  = Join-Path $env:TEMP "paperdesk-test-pdf"
New-Item -ItemType Directory -Force (Join-Path $tmpData "inbox") | Out-Null
New-Item -ItemType Directory -Force $tmpPdf | Out-Null

# 1) 예시 JSON을 .tmp로 복사한 뒤 .json으로 원자적 이름 변경
Copy-Item .\examples\sample-daily.json (Join-Path $tmpData "inbox\sample-daily.json.tmp")
Rename-Item (Join-Path $tmpData "inbox\sample-daily.json.tmp") "sample-daily.json"

# 2) 격리된 환경 변수로 서버 실행 (브라우저 자동 열기 끄기)
$env:PAPERDESK_DATA_DIR = $tmpData
$env:PAPERDESK_PDF_ROOT = $tmpPdf
python .\server.py --port 8765 --no-browser
```

서버가 시작되면 `<tmpData>\receipts\`의 영수증 JSON과 `http://127.0.0.1:8765/api/state` 응답에서 논문 수·제목·딥링크가 정상 반영되었는지 확인할 수 있습니다.

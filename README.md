한국어 | [English](README.en.md)

<div align="center">

<img src="docs/images/paperdesk-icon.png" width="96" height="96" alt="PaperDesk 앱 아이콘">

# PaperDesk

**내 PC에만 저장하고 읽는 로컬 논문 서재. 매일 들어오는 요약부터 원문 PDF 정독, 메모, AI 질문, 모바일 읽기까지 한 곳에서.**

<p>
  <a href="https://github.com/HSoo-Kim/paperdesk/releases/latest"><img src="https://img.shields.io/github/v/release/HSoo-Kim/paperdesk?style=for-the-badge&label=Release&color=007ec6" alt="Latest release" /></a>
  <a href="https://github.com/HSoo-Kim/paperdesk/releases"><img src="https://img.shields.io/github/downloads/HSoo-Kim/paperdesk/total?style=for-the-badge&label=Downloads&color=1E90FF" alt="Total downloads" /></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/License-MIT-3DA639?style=for-the-badge" alt="License MIT" /></a>
</p>

</div>

PaperDesk는 Windows용 로컬 논문 서재 앱입니다. 내 PC(`127.0.0.1`)에서만 실행되며, OpenBot이 모아 준 매일·주간 논문 브리핑과 내 PDF를 한 서재에 정리해 그림·표·수식이 포함된 요약과 원문 PDF를 나란히 읽고, `논문 검색`·`즐겨찾기`·카테고리·캘린더·`폴더 정리`·본인 구독 기반 `AI와 이해하기` 채팅·Tailscale 모바일 읽기까지 지원합니다.

---

> [!TIP]
> ### OpenBot으로 설치하기 (가장 쉬운 방법)
>
> 직접 압축을 풀고 폴더·예약을 일일이 설정하지 않아도, OpenBot 에이전트에게 아래 문장 한 줄만 보내면 설치부터 매일 논문 수집·주간 추천 예약까지 대화로 끝납니다.
>
> 1. **OpenBot을 설치한다** — 이 PC에서 파일 다운로드와 프로그램 실행이 가능한 AI 에이전트에게 아래 문장을 보내 설치를 맡기거나, [OpenBot 공식 릴리스](https://github.com/nightly-labs/openbot/releases)에서 Windows 설치 파일을 직접 받습니다.
>
> ```text
> https://github.com/nightly-labs/openbot/releases 에서 내 Windows PC에 맞는 공식 OpenBot 설치 파일을 찾아 설치해 줘. 설치 중 Windows 승인이나 로그인이 필요하면 내가 직접 할 수 있게 알려 줘.
> ```
> 2. **OpenBot에서 기본 에이전트를 하나 만든다** — 모델은 **본인 GPT(Codex) 또는 Claude 구독**을 선택합니다.
> 3. **아래 문장을 그대로 복사해 그 에이전트에게 보낸다:**
>
> ```text
> https://github.com/HSoo-Kim/paperdesk 의 integrations/openbot/INSTALL_AGENT_PROMPT.md 를 읽고 그 지침대로 PaperDesk를 설치하고, 매일 논문 수집과 주간 추천을 설정해 줘. 설정 전에 필요한 질문을 먼저 해 줘.
> ```
>
> 4. **에이전트의 질문에 답하면 설치·예약까지 끝난다** — 저장 폴더, 소속 기관 구독 PDF 다운로드 여부, 관심 분야·저널·수집 시각 등을 확인한 뒤 자동으로 세팅합니다.
>
> 자세한 설정 안내와 모델 선택 기준은 [`docs/OPENBOT_SETUP.md`](docs/OPENBOT_SETUP.md)를 참고하세요.

---

## 앱 화면

**홈** · 날짜별 논문 브리핑과 즐겨찾기를 한곳에서 봅니다.

![PaperDesk 홈 화면: 왼쪽 탐색 메뉴, 논문 캘린더와 오늘의 데모 논문](docs/images/overview-ko.png)

**정독** · 왼쪽에서 요약·표·수식을 읽고, 오른쪽에서 원문 PDF를 확인합니다.

![PaperDesk 정독 화면: 왼쪽의 요약·계산량 비교표와 오른쪽의 PDF 뷰어](docs/images/reader-split-ko.png)

두 화면 모두 데모 논문으로 촬영했습니다.

## 핵심 기능

| 기능 | 설명 |
|---|---|
| **매일 수집 · 주간 추천 브리핑** | OpenBot이 `inbox/` 규약으로 전달한 일일 상세 요약과 주간 추천 목록을 날짜별 캘린더와 브리핑 화면에서 확인합니다. 같은 논문이 중복 도착해도 내 메모를 덮어쓰지 않습니다. |
| **PDF 정독기와 그림·표·수식 요약** | 내장 PDF.js 뷰어와 KaTeX 수식 렌더링을 오프라인으로 제공합니다. 요약의 그림·표·수식과 근거 인용을 누르면 원문 PDF의 해당 쪽으로 바로 이동하고, 문단마다 내 메모를 남길 수 있습니다. |
| **논문 검색 및 자동 분류 저장** | `논문 검색`에서 키워드·제목·DOI로 학술 논문을 찾고 초록을 미리 본 뒤, 고른 카테고리의 `<저장 폴더>/<카테고리>/` 아래에 PDF와 서지 정보를 저장합니다. |
| **기관 구독 PDF 다운로드 (선택)** | 첫 실행 시 사용 여부를 묻습니다(기본 켜짐). 켜 두면 학교·기관이 구독 중인 논문을 사용자가 직접 로그인한 본인 브라우저 세션으로 내려받습니다. |
| **즐겨찾기 · 카테고리 · 캘린더 · 폴더 정리** | 서재에서 `즐겨찾기` 옆의 `직접 추가`를 누르면 직접 올린 PDF와 검색해서 추가한 논문만 모아 봅니다. 카테고리나 즐겨찾기와 함께 쓸 수 있고 파일은 이동하지 않습니다. 저널별 묶음과 달력으로도 탐색하고 `폴더 정리`에서 실제 PDF 폴더와 서재 분류를 맞출 수 있습니다. |
| **AI와 이해하기 (본인 구독 우선)** | 본인이 설치·로그인한 공식 Antigravity CLI(`agy`), Codex CLI(`codex`), Claude Code(`claude`)로 논문별 대화를 이어갑니다. 공용 계정이나 API 키 중계는 없습니다. ‘새 대화’를 누르거나 24시간 동안 대화하지 않으면 연결이 끊깁니다. Codex와 Claude Code가 PC에 저장한 본문 발췌와 대화는 앱의 보관 설정과 별개로 남을 수 있습니다. |
| **AI가 본문에서 근거 찾기** | Codex와 Claude는 대화와 발췌만으로 답하기 어려울 때 검색어나 쪽 번호를 직접 고릅니다. PaperDesk는 현재 PDF의 텍스트만 찾아 같은 대화에 전달합니다. 다른 파일을 열거나 명령을 실행할 권한은 주지 않습니다. 질문당 최대 3회 추가 호출할 수 있어 사용량이 늘 수 있습니다. 선택 구절 번역에는 추가 검색이 없습니다. |
| **모바일 읽기 (선택 · Tailscale)** | 기본 꺼짐. 켜면 트레이 상시 실행과 신뢰 기기 관리를 지원하며, Tailscale HTTPS 같은 신뢰된 경로에서 QR·1회용 코드 + PC 승인으로 스마트폰에서 읽기 전용으로 열람합니다. |
| **서명 검증 기반 안전 업데이트** | `HSoo-Kim/paperdesk` 공개 릴리스의 Ed25519 분리 서명을 검증한 뒤 스테이징 점검을 거쳐 업데이트하며, 실패 시 자동 롤백하고 사용자 데이터는 건드리지 않습니다. |

## OpenBot과 함께 쓰기 (권장)

PaperDesk는 앱 안에 자체 스케줄러를 두지 않고, **OpenBot과 함께 쓰는 구성**을 권장합니다.

- **말로 계속 바꿀 수 있는 자동화**: "이번 주부터 이 키워드 빼 줘", "매일 아침 8시에 3편만 요약해 줘", "요약에 수식 풀이를 더 자세히 넣어 줘"처럼 OpenBot 채팅으로 자연어 지시를 수정하면 다음 예약 실행에 바로 반영됩니다.
- **단독 사용도 가능**: OpenBot 없이 PaperDesk만 설치해도 수동 PDF 추가, `논문 검색`, PDF 정독, 메모, `AI와 이해하기`, 모바일 읽기를 모두 그대로 쓸 수 있습니다.
- 자세한 구성 방법은 [`docs/OPENBOT_SETUP.md`](docs/OPENBOT_SETUP.md)와 전달 규약 문서 [`OPENBOT.md`](OPENBOT.md)를 참고하세요.

## 설치 및 빠른 시작 (직접 설치)

### 요구 사항

- **운영체제**: Windows 10 (2004 이상) 또는 Windows 11 (64-bit)
- **Python 3.12**: [python.org](https://www.python.org/downloads/windows/)에서 Python 3.12(64-bit) 설치 필요 (표준 라이브러리만 사용하므로 별도 `pip install` 불필요)
- **Microsoft Edge WebView2 런타임**: Windows 11 및 최신 Windows 10에 기본 포함 (없어도 Edge/Chrome 앱 창으로 자동 전환)
- **Tailscale (선택)**: 스마트폰에서 모바일 읽기를 쓸 때만 필요 ([`docs/MOBILE_READING.md`](docs/MOBILE_READING.md))
- **로컬 PDF 추출기 (선택)**: 그림·표·수식 정밀 추출이 필요할 때만 사용자가 별도로 설치하는 선택 구성요소이며, PaperDesk 릴리스 ZIP에는 포함되지 않습니다.

### 설치 순서

1. [GitHub Releases](https://github.com/HSoo-Kim/paperdesk/releases/latest)에서 `PaperDesk-<버전>-win-x64.zip`을 내려받습니다.
2. 압축을 원하는 로컬 폴더(예: `%LOCALAPPDATA%\Programs\PaperDesk` 또는 `D:\Apps\PaperDesk`)에 풉니다.
3. `PaperDesk.exe`를 더블클릭해 실행합니다.
   - **Windows SmartScreen 안내**: `PaperDesk.exe`에 Windows 코드 서명이 없어 첫 실행 때 경고가 뜰 수 있습니다. 실행하기 전에 공식 릴리스에서 받은 파일인지 확인하고 SHA-256을 대조하세요.
4. 시작 메뉴·바탕 화면 바로가기를 만들려면 압축 해제 폴더의 PowerShell에서 한 번 실행합니다:
   ```powershell
   .\PaperDesk.exe --install-shortcuts
   ```
5. 첫 실행에서 기관 구독 PDF 다운로드 사용 여부를 확인합니다(기본 선택: 사용). 논문 저장 위치는 `서재 편집 → 논문 저장 폴더`에서 바꿀 수 있습니다. 기본은 `%USERPROFILE%\Documents\PaperDesk\papers`이며 동기화 서비스는 필요하지 않습니다.

## 데이터와 개인정보 보호

- **완전 로컬 우선**: 데스크톱 서버는 `127.0.0.1` 루프백에서만 동작하며 클라우드 백엔드나 원격 텔레메트리가 없습니다.
- **저장 경로 분리**:
  - **PDF 저장 폴더**: 신규 설치 기본값은 `%USERPROFILE%\Documents\PaperDesk\papers`입니다. `PAPERDESK_PDF_ROOT`로 원하는 폴더를 지정할 수 있으며, 기존 설치는 기존에 설정한 루트를 그대로 유지합니다.
  - **서재 데이터·메모·설정**: 패키지 설치는 `%LOCALAPPDATA%\PaperDesk` (`PAPERDESK_DATA_DIR`로 변경 가능)에 저장되어 앱을 업데이트해도 보존됩니다.
- **본인 구독·본인 권한 원칙**: PaperDesk는 AI 계정이나 API 키, 유료 논문 접근 권한을 공유하거나 중계하지 않습니다. 모든 AI 질문은 사용자의 개인 구독으로만 실행하며, 기관 구독 PDF 역시 본인이 접근 권한을 가진 논문을 개인 연구·열람 목적으로만 내려받습니다.

## 업데이트

좌측 사이드바 하단의 버전 버튼 또는 **서재 편집 → 버전 및 업데이트**에서 새 버전을 확인하고 적용할 수 있습니다.

- `HSoo-Kim/paperdesk`의 `update-manifest.json`과 분리 서명(`update-manifest.json.sig`)을 고정 공개키(Ed25519)로 검증합니다.
- 서명되지 않은 패키지나 다운그레이드는 거부하며, 적용 중 오류가 나면 이전 버전으로 자동 롤백합니다.
- 자세한 내용은 [`docs/UPDATES_AND_RELEASES.md`](docs/UPDATES_AND_RELEASES.md)를 참고하세요.

**0.3.0 이하에서 업데이트가 "사용자 데이터 보호 검증 실패"로 계속 롤백되면** (열려 있는 앱 창이 적용 중에 브라우저 기록을 써서 생기는 문제로, 0.3.1에서 고쳤습니다) 한 번만 직접 바꿔 주세요.

1. 트레이 아이콘을 오른쪽 클릭해 PaperDesk를 **종료**합니다.
2. [최신 릴리스](https://github.com/HSoo-Kim/paperdesk/releases/latest)에서 `PaperDesk-<버전>-win-x64.zip`을 받습니다.
3. 기존 앱 폴더(예: `%LOCALAPPDATA%\Programs\PaperDesk`) 안의 파일을 지우고, 압축 안 `PaperDesk` 폴더의 내용을 그 폴더에 넣습니다. 서재·메모·설정은 `%LOCALAPPDATA%\PaperDesk`에 따로 있어 그대로 남습니다.
4. 바로가기로 PaperDesk를 다시 켭니다. 그다음 업데이트부터는 앱 안에서 그대로 받을 수 있습니다.

## 제거 (Uninstall)

1. 바로가기 제거:
   ```powershell
   .\PaperDesk.exe --remove-shortcuts
   ```
   *(소스 체크아웃: `.\install-shortcuts.ps1 -Remove`)*
2. PaperDesk 앱 폴더를 삭제합니다.
3. 메모·설정 데이터까지 완전히 지우려면 `%LOCALAPPDATA%\PaperDesk`(또는 설정한 `PAPERDESK_DATA_DIR`)를 삭제합니다. PDF 저장 폴더(`%USERPROFILE%\Documents\PaperDesk\papers` 등)의 논문 파일은 삭제되지 않습니다.

## 라이선스

PaperDesk 본체는 [MIT 라이선스](LICENSE)입니다. 개인과 기관 모두 무료로 사용·수정·배포할 수 있으며, 배포 시 저작권 및 라이선스 고지를 포함하면 됩니다.

- 동봉된 클라이언트 라이브러리(`pdf.js`, `KaTeX`) 및 `PaperDesk.exe`의 WebView2 SDK 로더·Rust 크레이트 고지는 [`docs/THIRD_PARTY_NOTICES.md`](docs/THIRD_PARTY_NOTICES.md)에 정리되어 있습니다.
- **선택형 로컬 PDF 추출기(`extractor/`)는 PaperDesk 릴리스 ZIP에 포함되지 않으며**, 별도로 설치해 사용할 경우 해당 외부 도구(PyMuPDF / pymupdf4llm: AGPL-3.0 또는 Artifex 상용 라이선스, MinerU: MinerU Open Source License)의 라이선스를 따릅니다.

## 크레딧

- [PDF.js](https://mozilla.github.io/pdf.js/) (Apache-2.0) — 오프라인 PDF 렌더링
- [KaTeX](https://katex.org/) (MIT) — 오프라인 수학 수식 렌더링
- [webview2-com](https://github.com/wravery/webview2-rs) (MIT) & Microsoft Edge WebView2 SDK — Windows 네이티브 데스크톱 호스트
- [OpenBot](https://github.com/nightly-labs/openbot) — 로컬 에이전트 기반 자동 논문 수집·추천 연동

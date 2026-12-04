# PaperDesk 업데이트 / Updates

## 한국어

- 공식 Windows 배포 파일은 [GitHub 릴리스](https://github.com/HSoo-Kim/paperdesk/releases)에 올라옵니다. 첫 설치는 Windows x64 ZIP을 내려받아 압축을 풀고 `PaperDesk.exe`를 실행합니다. 내려받은 ZIP의 SHA-256은 릴리스에 함께 올라온 `.sha256` 또는 `SHA256SUMS.txt`로 확인할 수 있습니다.
- 공식 배포본은 시작할 때 공개 릴리스에 새 버전이 있는지 확인합니다. 새 버전이 있으면 변경점 최대 3개를 표시하며, 왼쪽 아래의 **업데이트** 버튼이나 **서재 편집 → 버전 및 업데이트**에서 다시 열 수 있습니다. 확인 요청에는 서재나 구독 정보를 보내지 않습니다.
- 다운로드와 설치는 **업데이트 적용**을 누를 때만 진행됩니다. 앱은 내장된 Ed25519 공개키로 `update-manifest.json.sig`를 검증하고 ZIP의 크기·해시를 확인합니다. ZIP과 체크섬만으로는 앱 업데이트에 필요한 서명 검증을 통과할 수 없습니다.
- 업데이트는 앱 파일만 교체합니다. 서재, PDF, 메모, 사용자 설정은 그대로 유지하며 적용 실패 시 이전 앱 버전으로 되돌립니다. OpenBot의 수집·추천 일정은 OpenBot에서 관리합니다.
- Windows 실행 파일 자체에는 Authenticode 서명이 없습니다. 처음 실행할 때 SmartScreen 경고가 나타날 수 있으므로, 공식 릴리스에서 받았는지와 체크섬을 먼저 확인하세요.

## English

- Official Windows releases are hosted on [GitHub Releases](https://github.com/HSoo-Kim/paperdesk/releases). For a fresh install, download the Windows x64 ZIP, extract it, and run `PaperDesk.exe`. Check the ZIP against the SHA-256 supplied in the release's `.sha256` file or `SHA256SUMS.txt`.
- The official build checks for a newer public release on startup. A notification shows up to three changes; reopen it from the lower-left **Update** button or library settings. The check does not send library or subscription information.
- The app downloads and applies an update only after you select **Apply update**. It verifies the detached signature using its pinned Ed25519 public key, then checks the archive size and hash. A ZIP and checksum alone are not enough for an in-app update.
- Updates replace app files only and roll back if applying the update fails. They leave your library, PDFs, notes, settings, and OpenBot schedules alone.
- The executable does not carry a Windows Authenticode signature. If SmartScreen warns on first launch, confirm the archive came from the official release and verify its checksum before running it.

[한국어](README.md) | English

<div align="center">

<img src="docs/images/paperdesk-icon.png" width="96" height="96" alt="PaperDesk app icon">

# PaperDesk

**A local-first research paper library on your PC. Daily briefs, PDF reading with figure/table/formula summaries, personal notes, AI Q&A, and mobile reading in one place.**

<p>
  <a href="https://github.com/HSoo-Kim/paperdesk/releases/latest"><img src="https://img.shields.io/github/v/release/HSoo-Kim/paperdesk?style=for-the-badge&label=Release&color=007ec6" alt="Latest release" /></a>
  <a href="https://github.com/HSoo-Kim/paperdesk/releases"><img src="https://img.shields.io/github/downloads/HSoo-Kim/paperdesk/total?style=for-the-badge&label=Downloads&color=1E90FF" alt="Total downloads" /></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/License-MIT-3DA639?style=for-the-badge" alt="License MIT" /></a>
</p>

</div>

PaperDesk is a local-first Windows research library that runs strictly on `127.0.0.1`. It brings together daily and weekly paper briefs delivered by OpenBot alongside your own PDFs—featuring a built-in PDF viewer with figure/table/formula summaries, Paper Search (`논문 검색`), Favorites (`즐겨찾기`), categories, a calendar view, Folder Organizer (`폴더 정리`), personal-subscription AI Q&A (`AI와 이해하기`), and optional mobile reading over Tailscale.

---

> [!TIP]
> ### Install with OpenBot (easiest)
>
> Instead of manually extracting archives and wiring up folders and schedules, paste one prompt into an OpenBot agent and answer its setup questions.
>
> 1. **Install OpenBot** — If your AI agent can download files and run programs on your PC, give it the prompt below. Otherwise, download the Windows installer from the [official OpenBot Releases page](https://github.com/nightly-labs/openbot/releases).
>
> ```text
> Find the official OpenBot installer for my Windows PC at https://github.com/nightly-labs/openbot/releases and install it. If Windows asks for approval or you reach a sign-in screen, let me handle it.
> ```
> 2. **Create a default agent in OpenBot** — Choose your own **GPT (Codex) or Claude subscription** as the model.
> 3. **Copy and paste this exact prompt to that agent:**
>
> ```text
> Read integrations/openbot/INSTALL_AGENT_PROMPT.md in https://github.com/HSoo-Kim/paperdesk, install PaperDesk following those instructions, and set up my daily paper collection and weekly recommendations. Ask me the required setup questions first before creating any schedules.
> ```
>
> 4. **Answer the agent's questions** — Confirm your storage folder, institutional PDF download preference, research topics, journals, and schedule times, and the agent completes the installation and schedules for you.
>
> See [`docs/OPENBOT_SETUP.en.md`](docs/OPENBOT_SETUP.en.md) for detailed instructions and model guidance.

---

## Screenshots

**Home** · Browse daily paper briefs and find your favorites from the sidebar.

![PaperDesk home with sidebar navigation, a paper calendar, and today's demo papers](docs/images/overview-ko.png)

**Reader** · Read a paper's summary, tables, and formulas alongside the PDF.

![PaperDesk split reader with a summary and comparison table on the left and the PDF viewer on the right](docs/images/reader-split-ko.png)

Both screenshots use synthetic demo papers.

## Key Capabilities

| Feature | What it does |
|---|---|
| **Daily collection & weekly recommendations** | Receive daily detailed summaries and weekly recommendations from OpenBot via the local `inbox/` contract, browsable by date and calendar. Re-deliveries never overwrite your notes. |
| **PDF reader with figure, table & formula summaries** | Built-in offline PDF.js viewer and KaTeX math rendering. Click citations or figure/table references to jump directly to the source page and attach paragraph-level personal notes. |
| **Paper Search & categorized saving** | Search academic papers by keyword, title, or DOI (`논문 검색`), inspect abstracts, and save PDFs directly into `<storage root>/<category>/`. |
| **Institutional PDF download (optional)** | Asked on first launch (default: on). Downloads articles your institution subscribes to through your own signed-in browser session, strictly within your own entitlement. |
| **Favorites, categories, calendar & folder organizer** | Select `Added by me` next to `Favorites` to see papers you uploaded or added from search. Combine it with categories or favorites without moving files. Group by journal, browse by calendar date, or use the folder organizer to align PDF folders with library categories. |
| **AI Q&A ("AI와 이해하기")** | Continue per-paper conversations through your own signed-in Antigravity CLI (`agy`), Codex CLI (`codex`), or Claude Code (`claude`). No shared accounts or API-key proxy. Starting a new chat or 24 hours of inactivity disconnects the session. Codex and Claude Code may keep excerpts and messages on this PC independently of PaperDesk’s retention settings. |
| **Finding evidence in the paper** | When the conversation and excerpts are insufficient, Codex and Claude can choose search terms or page numbers. PaperDesk returns text from the current PDF to the same session without granting file or shell access. Up to three additional model calls per question may increase usage. Translating a selection skips these lookups. |
| **Mobile reading (optional, Tailscale)** | Off by default. Supports system-tray always-on mode, trusted device management, and read-only mobile reading over Tailscale HTTPS with QR/one-time pairing and explicit PC approval. |
| **Signed, rollback-safe updates** | Verifies detached Ed25519 signatures from `HSoo-Kim/paperdesk` Releases, runs a pre-cutover runtime check, rolls back automatically on failure, and preserves all user data. |

## Using with OpenBot (Recommended)

PaperDesk intentionally has no built-in scheduler and is designed to pair with **OpenBot**:

- **Plain-language schedules you can keep refining**: Ask OpenBot in plain language to adjust keywords, journals, summary depth, or run times, and future scheduled runs follow automatically.
- **Standalone works too**: Without OpenBot, PaperDesk remains fully usable for manual PDF imports, Paper Search, PDF reading, notes, AI Q&A, and mobile reading.
- See [`docs/OPENBOT_SETUP.en.md`](docs/OPENBOT_SETUP.en.md) and [`OPENBOT.md`](OPENBOT.md) for details.

## Install & Quick Start (Manual)

### Requirements

- **OS**: Windows 10 (2004 or later) or Windows 11 (64-bit)
- **Python 3.12**: Install Python 3.12 (64-bit) from [python.org](https://www.python.org/downloads/windows/). Standard library only—no `pip install` needed.
- **Microsoft Edge WebView2 Runtime**: Pre-installed on Windows 11 and updated Windows 10 (automatically falls back to an Edge/Chrome `--app` window if unavailable).
- **Tailscale (optional)**: Only needed if you want mobile reading over a private tailnet ([`docs/MOBILE_READING.md`](docs/MOBILE_READING.md)).
- **Local PDF extractor (optional)**: An optional, separately installed component for deep figure/table/formula extraction. It is **not** bundled in PaperDesk release ZIPs.

### Steps

1. Download `PaperDesk-<version>-win-x64.zip` from [GitHub Releases](https://github.com/HSoo-Kim/paperdesk/releases/latest).
2. Extract it to a local folder (for example, `%LOCALAPPDATA%\Programs\PaperDesk` or `D:\Apps\PaperDesk`).
3. Double-click `PaperDesk.exe`.
   - **Windows SmartScreen note**: `PaperDesk.exe` does not have a Windows code signature, so SmartScreen may warn on first launch. Verify that the archive came from the official release and check its SHA-256 before running it.
4. *(Optional)* Create Start Menu and Desktop shortcuts from PowerShell in the extracted folder:
   ```powershell
   .\PaperDesk.exe --install-shortcuts
   ```
5. On first run, confirm whether to enable institutional PDF downloads via your own signed-in browser (recommended choice: enabled). You can change the paper storage folder under library settings. The default is `%USERPROFILE%\Documents\PaperDesk\papers`; no sync service is required.

## Data & Privacy

- **Local-only by default**: The desktop server binds strictly to `127.0.0.1` with no cloud backend and no telemetry.
- **Clean storage separation**:
  - **PDF storage root**: Defaults to `%USERPROFILE%\Documents\PaperDesk\papers` for new installs (`PAPERDESK_PDF_ROOT` overrides it; existing installs keep their configured root).
  - **Library state, notes & settings**: Stored in `%LOCALAPPDATA%\PaperDesk` (`PAPERDESK_DATA_DIR`) for packaged installs, preserved across updates.
- **Personal subscriptions & authorized access only**: PaperDesk never shares accounts, collects API keys, or proxies credentials. AI Q&A uses only your own subscription, and downloaded PDFs are strictly for personal reading within your own institutional or open-access entitlements.

## Updates

Check and apply updates from the version button at the bottom-left of the sidebar or **서재 편집 → 버전 및 업데이트**.

- Releases from `HSoo-Kim/paperdesk` are verified with a detached Ed25519 signature (`update-manifest.json` + `update-manifest.json.sig`) against a pinned public key.
- Unsigned bundles and downgrades are rejected; failed upgrades roll back automatically without touching user data.
- See [`docs/UPDATES_AND_RELEASES.md`](docs/UPDATES_AND_RELEASES.md) for details.

**On 0.3.0 or earlier, if an update keeps rolling back with "사용자 데이터 보호 검증 실패" (user data protection check failed)** — the open app window writes browser state during the update; fixed in 0.3.1 — switch versions by hand once:

1. Right-click the tray icon and **quit** PaperDesk.
2. Download `PaperDesk-<version>-win-x64.zip` from the [latest release](https://github.com/HSoo-Kim/paperdesk/releases/latest).
3. Delete the files in your existing app folder (e.g. `%LOCALAPPDATA%\Programs\PaperDesk`) and copy the contents of the ZIP's `PaperDesk` folder into it. Your library, notes and settings live separately in `%LOCALAPPDATA%\PaperDesk` and stay as they are.
4. Start PaperDesk from its shortcut. Later updates work from inside the app again.

## Uninstall

1. Remove shortcuts:
   ```powershell
   .\PaperDesk.exe --remove-shortcuts
   ```
   *(Source checkout: `.\install-shortcuts.ps1 -Remove`)*
2. Delete the PaperDesk application folder.
3. *(Optional)* Delete `%LOCALAPPDATA%\PaperDesk` (or your `PAPERDESK_DATA_DIR`) to remove notes and settings. Your PDF storage folder is never deleted.

## License

PaperDesk is licensed under the [MIT License](LICENSE).

- Bundled client-side libraries (`pdf.js`, `KaTeX`) and `PaperDesk.exe` dependencies (Microsoft Edge WebView2 SDK loader and permissive Rust crates) are listed in [`docs/THIRD_PARTY_NOTICES.md`](docs/THIRD_PARTY_NOTICES.md).
- **Optional PDF extractor (`extractor/`)**: Excluded from PaperDesk release archives (`tools/release_manifest.json` / `tools/lab_dist_manifest.json`). If installed separately by the user, its dependencies carry their own licenses (PyMuPDF / pymupdf4llm: AGPL-3.0 or Artifex Commercial License; MinerU: MinerU Open Source License).

## Credits

- [PDF.js](https://mozilla.github.io/pdf.js/) (Apache-2.0) — offline PDF rendering
- [KaTeX](https://katex.org/) (MIT) — offline math rendering
- [webview2-com](https://github.com/wravery/webview2-rs) (MIT) & Microsoft Edge WebView2 SDK — native Windows desktop host
- [OpenBot](https://github.com/nightly-labs/openbot) — local agent workspace for automated daily/weekly paper routines

# paper-pdf-retrieval (OpenBot Academic Paper PDF Retrieval Skill)

A reusable OpenBot skill package that lets an agent locate, download, and verify academic paper PDFs using **the user's own legitimate access** (campus IP, institutional VPN, institutional SSO/library proxy, or open access), then hand them off to PaperDesk or save them into a local folder.

---

## Package Layout

```text
paper-pdf-retrieval/
├── SKILL.md                  # Agent-facing operational instructions (English)
├── README.md                 # Human-facing guide (Korean)
├── README.en.md              # Human-facing guide (English)
├── CHECK_ACCESS.md           # Post-install subscribed-paper access check prompt (Korean & English)
├── install_skill.ps1         # Optional PowerShell installer with SHA-256 verification
└── scripts/
    ├── browser_fetch_pdf.py  # Browser PDF fetcher (Chrome-first CDP, Ego Lite, Downloads fallback)
    ├── find_oa_pdf.py        # Keyless OA lookup (OpenAlex, Semantic Scholar, arXiv, Crossref, Europe PMC)
    ├── verify_pdf.py         # PDF magic bytes, page count, and DOI/title text verifier
    └── tests/                # Unit tests (fake loopback CDP WebSocket server + temp fixtures)
```

All scripts use **Python 3.12 standard library only**—no third-party packages required.

---

## 7-Step Retrieval Flow

The agent stops at the first verified PDF:

1. **Identify the paper**: Resolve DOI, exact title, year, first author, and journal (e.g., via `find_oa_pdf.py --title "..."`).
2. **Check for an existing copy**: Search the PaperDesk PDF storage root or the user's chosen paper directory first. If already present, report the path and stop without re-downloading.
3. **Subscribed article via the user's browser (primary)**: Run `browser_fetch_pdf.py` to open the DOI in the user's browser session and fetch the PDF:
   - Same-origin PDF: in-tab `fetch(url, {credentials: "include"})` (`inpage_fetch`)
   - Cross-host / viewer PDF (e.g., `pdf.sciencedirectassets.com`, IEEE `stamp.jsp`): navigate to the PDF host first, then fetch `location.href` (`navigate_fetch`)
   - Attachment download: capture browser download event (`download_event`)
4. **Open-access routes**: If not entitled (`no_entitlement`) or browser fetch fails, run `find_oa_pdf.py` and try candidates in version order: `published` → `accepted` → `submitted` (OpenAlex, Semantic Scholar, arXiv, Crossref links, Europe PMC; no API keys).
5. **Public page fetch**: Use whatever public web-fetch tool the agent has (for example, `insane-search` if installed) to inspect `citation_pdf_url` and direct PDF links. Stealth/anti-detection browsers are not used.
6. **Verify and save**: Run `verify_pdf.py` with **both `--doi` and `--title`** (validates `%PDF-`, `pages > 0`, and DOI or title match).
   - **With PaperDesk**: Hand off through the PaperDesk inbox contract (`OPENBOT.md` / `paperdesk-handoff`). PaperDesk organizes `<storage root>/<category>/` itself.
   - **Without PaperDesk**: Save under `<root>/<category>/` chosen by the user at setup, sanitize filenames, never overwrite, and delete temp files.
7. **Failure report**: Only after steps 3–5 all fail, report each route attempted, its decisive error/result code, and the single smallest action for the user.

---

## How Access Works

This skill uses **only the user's own entitlement**:

- **Campus IP / Institutional VPN**: When connected to a campus network or institutional VPN, publishers recognize institutional entitlement automatically.
- **Institutional SSO / Library Proxy**: Off-campus, sign in once via the publisher's "Access through your institution" (OpenAthens, Shibboleth, SAML) or your library's EZproxy in the dedicated browser profile.
- **Open Access**: Keyless lookup across OpenAlex, Semantic Scholar, arXiv, Crossref, and Europe PMC.
- **Strictly prohibited**: Using other people's credentials or shadow libraries (Sci-Hub, LibGen, Anna's Archive, etc.).

---

## Browser Support (Chrome-First)

Run `python scripts/browser_fetch_pdf.py detect` to detect the OS default HTTPS browser (Windows registry `UrlAssociations\https\UserChoice` `ProgId`, macOS LaunchServices, Linux `xdg-settings`) and installed browsers.

| Browser | Driver Flag | Mechanism | Recommendation |
|---|---|---|---|
| **Google Chrome** | `--driver chrome` (or `auto`) | Dedicated profile (`browser-profile`) + loopback CDP (`127.0.0.1`) | **Recommended default** |
| **Microsoft Edge** | `--driver edge` | Dedicated profile + loopback CDP | Supported |
| **Other Chromium** (Brave, Whale, Vivaldi) | `--driver chromium` / `--browser-path` | Dedicated profile + loopback CDP | Supported |
| **Ego Lite** | `--driver ego` | `ego-browser` CLI TaskSpace API | Supported when `ego-browser` is installed |
| **Firefox / Safari / any browser** | `--driver downloads` | Opens default browser and watches `Downloads` folder → verify & move | Universal fallback |

### First-Time Login for the Dedicated Profile (Chrome / Edge / Chromium)

Recent Chrome versions refuse `--remote-debugging-port` on the default user profile. This skill therefore uses a dedicated profile directory (`<skill data dir>/browser-profile`) so your everyday browser profile is never touched.

This dedicated profile starts with no sign-ins or cookies. Being signed in to your library in your everyday browser does not carry over to it.

- **On the campus network (wired or Wi-Fi)**: the campus IP usually grants access, so no sign-in is needed. Open the dedicated window with the command below, visit one paywalled article page (e.g., ScienceDirect, IEEE Xplore), and confirm the institution's access banner appears. If a cookie consent or human-verification page appears, handle it yourself once.
- **Off campus as well**: open the window once at your library login (or library proxy) URL and sign in yourself.

```powershell
python scripts/browser_fetch_pdf.py login --url "<your library login or proxy URL>"
```

Without `--url`, Google Scholar opens. Subsequent runs reuse that session automatically.

### When Only Open-Access Copies Download

If no paywalled journal article ever downloads and you only get arXiv or open-access copies, it is usually one of these:

| Symptom (result code) | Common cause | Fix |
|---|---|---|
| Browser route never tried | The agent searched open access first and stopped there | Tell the agent in `AGENTS.md` to try `browser_fetch_pdf.py` first for paywalled articles and to report the result code when it falls back to open access (see `AGENTS.snippet.md`). |
| `no_entitlement` | Ran off the campus network, or the institution does not subscribe to that journal | Check the campus network connection. Off campus, do the library sign-in above. |
| `challenge` | The publisher asks a fresh dedicated profile for human verification | Pass it yourself once in the open window. The same publisher usually stops asking afterwards. The agent never clicks it. |
| `needs_login` | Institutional SSO or proxy sign-in required | Sign in yourself in the open window. |
| `error` | Chrome not found or the window could not launch | Check `python scripts/browser_fetch_pdf.py detect` and pass `--driver` or `--browser-path`. |

To check an existing install, give your OpenBot agent the prompt in [`CHECK_ACCESS.md`](CHECK_ACCESS.md).

---

## Bot Checks & CAPTCHA Handling

- **Zero interaction with bot checks**: Never clicks Cloudflare/Turnstile checkboxes, never solves puzzles/sliders/image CAPTCHAs, and never uses stealth/anti-detection browser flags or builds.
- **Wait-only on interstitials**: Passively waits on page state (up to ~30 s) so routine browser checks can finish on their own.
- **Human handoff**: If a challenge (`challenge`) or SSO/2FA login page (`needs_login`) remains, the window is left open and the agent tells you in one line which window needs your attention, while continuing open-access routes in the meantime.
- **Human-like pacing**: One paper at a time; no bulk or parallel downloading.

---

## Terms & Policy Guidance

> This section is practical operational guidance, **not legal advice**. Always verify your institution's journal license terms and your AI provider's current terms of service.

- **Publisher ToS & TDM rules**:
  - Personal research use under your own institutional or individual entitlement only.
  - No bulk or systematic downloading; no redistribution of subscribed PDFs.
  - Always check for existing local copies before downloading to avoid redundant requests.
- **AI provider terms**:
  - Each user runs OpenBot under their own subscription/account.
  - Do not use Google Gemini for unattended automated collection or anything touching abuse-protection/CAPTCHA flows; automated CAPTCHA interaction is disabled across all models.

---

## Known Issues & Limitations

- **Chrome default-profile restriction**: Remote debugging requires the dedicated `--profile-dir` rather than Chrome's default profile.
- **Elsevier / ScienceDirect DOI extraction**: Elsevier PDFs often omit the DOI from extractable text streams. Always pass `--title` alongside `--doi` to `browser_fetch_pdf.py` and `verify_pdf.py`.
- **Publisher rate limits**: Fetching the same article repeatedly in a short window can trigger bot checks or temporary blocks. Limit self-checks to occasional runs.
- **Browser extension reconnect loops**: Extension-based browser control tools can break after auto-updates. If an extension fails to maintain a session, switch directly to `--driver chrome` (dedicated CDP) or `--driver downloads`.
- **Non-Chromium browsers**: Firefox and Safari use the `--driver downloads` fallback (you click Download in your browser; the script verifies and moves the new PDF).

---

## Installation & Operations

### Option 1 (Recommended): OpenBot's Official Skill Registration

If your OpenBot version provides an official skill registration mechanism (such as `create_skill` or UI import), register the `paper-pdf-retrieval/` folder through it.

### Option 2: Copy into Your Agent's Skill Directories

Copy `paper-pdf-retrieval/` into the skill folders your OpenBot agent reads (for example `.agents/skills/paper-pdf-retrieval/` and `.claude/skills/paper-pdf-retrieval/`).

- **Single source of truth**: Always edit the source copy first, then re-copy to every installed skill directory so copies never drift.
- On Windows, the included `install_skill.ps1` copies the skill into your agent directory and verifies SHA-256 hashes of every file:

```powershell
.\install_skill.ps1 -AgentDir "C:\path\to\your\OpenBot\Agents\<your-agent-folder>"
```

### Add the Standing Instruction (`AGENTS.md`)

Paste the contents of `../AGENTS.snippet.md` into your OpenBot agent's root `AGENTS.md` so paper lookup/download requests invoke this skill automatically.

### Run Unit Tests

```powershell
cd paper-pdf-retrieval
python -m unittest discover -s scripts/tests
```

---

## Self-Check Prompt

Paste this prompt to your OpenBot agent after installation (replace `<subscribed-DOI>` and `<subscribed-title>` with one article your institution subscribes to):

> Please check whether the `paper-pdf-retrieval` skill setup is working properly and report each item in a table (Pass/Fail + evidence):
> 1. Confirm `AGENTS.md` references `paper-pdf-retrieval` and the installed skill folder contains `SKILL.md` plus `scripts/browser_fetch_pdf.py`, `scripts/find_oa_pdf.py`, and `scripts/verify_pdf.py`.
> 2. Run `python scripts/browser_fetch_pdf.py detect` and report the detected default browser, installed browsers, and recommended driver.
> 3. Run `python scripts/find_oa_pdf.py "10.1038/nature14539"` and confirm candidate OA URLs are returned.
> 4. Download one open-access paper (e.g., DOI `10.1371/journal.pone.0000308`, title `Why Most Published Research Findings Are False`) into a temp directory, verify it with `verify_pdf.py`, report the page count, and delete the temp file.
> 5. Download one subscribed paper (DOI `<subscribed-DOI>`, title `<subscribed-title>`) into a temp directory using `browser_fetch_pdf.py`, report the JSON `reason` (`ok`, `needs_login`, or `challenge`), and delete the temp file. Do not repeat on the same article.

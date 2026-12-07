# paperdesk-agy — Delegate Summary Writing to agy (Optional)

[한국어](README.md) | English

After your main OpenBot agent finds papers and saves their PDFs, the Antigravity CLI (`agy`) does the rest. It extracts the PDF, drafts the detailed summary, verifies it against the original, and delivers it to PaperDesk. The main agent checks the result and posts the chat notification.

| Step | Owner |
|---|---|
| Search and select papers, save PDFs, verify title and DOI, write the run file | Main agent |
| Extract the PDF (MinerU, PyMuPDF), render figures, write the draft | agy draft session |
| Check numbers, equations, figures and citations against the PDF; finalize | agy verification session (fresh) |
| Format check, atomic PaperDesk `inbox` delivery, receipt/figure/PDF check | agy delivery session (fresh) |
| Review the result and notify in chat | Main agent |

The kit is optional. Without it, the main agent can still deliver summaries directly with `paperdesk-handoff`.

## 1. You choose the models

PaperDesk does not fix any model. Set both with your own subscription or sign-in.

- **Main agent (OpenBot)**: choose it in the OpenBot agent settings. **Claude is recommended.** The main agent makes the judgment calls: it selects papers, verifies PDFs, re-checks results and writes notifications. GPT (Codex) also works. Gemini is not recommended as the main agent for unattended schedules (see [OpenBot setup](../../../docs/OPENBOT_SETUP.en.md)).
- **Writer sub-agent (agy)**: set `PDAGY_MODEL`. The default is `gemini-4-neon-high`. You can use any model your agy account offers.

## 2. Requirements

- Windows and Python 3.12
- A signed-in `agy` CLI
- PaperDesk running (default `http://127.0.0.1:8765`)
- The PaperDesk PDF extractor (`extractor\extract.ps1` and `extractor\.venv`)
- [`paperdesk-handoff`](../paperdesk-handoff/README.md) installed in the same skills folder

## 3. Install and run

Copy this folder next to `paperdesk-handoff` under `<agent workspace>\.agents\skills\`. Then write a run file as shown in [README.md](README.md#4-실행) and run:

```powershell
python -X utf8 .agents\skills\paperdesk-agy\scripts\paperdesk_agy.py --manifest run.json
```

The script prints one JSON result for the main agent. It includes the delivery status, each paper's calendar fields, the PaperDesk link, how many items verification fixed, anything it could not confirm, and whether every agy session was removed. A paper takes about 25 minutes. Several papers run in parallel.

## 4. Safety

- agy reads and writes only its per-run folder under `PDAGY_WORK_ROOT`. Keep that folder outside your user profile, because session rules block the profile, Windows and Program Files.
- Network, URL reads and MCP tools are blocked. Each session may run only its listed `pd_*.py` commands.
- A fresh session verifies the draft against the PDF and lists anything it could not confirm.
- Each run delivers once. If the agy delivery session fails, the script delivers only the papers that pass the format check.
- Every agy conversation is deleted and the deletion is confirmed. Work files are removed unless you pass `--keep`.

## 5. Environment variables

See the table in [README.md](README.md#6-환경-변수-모두-선택). The writing rules are in [`scripts/prompts.py`](scripts/prompts.py). The format checker is `check_summary` in [`scripts/pd_deliver.py`](scripts/pd_deliver.py).

## 6. Tests

```powershell
python -X utf8 -m unittest discover -s integrations\openbot\paperdesk-agy\tests -v
```

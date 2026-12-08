# Setting Up PaperDesk with OpenBot

[한국어](OPENBOT_SETUP.md) | English

PaperDesk intentionally has no built-in scheduler. Pairing it with an **OpenBot** agent lets OpenBot run your daily paper collection and weekly recommendations while you keep adjusting topics, journals, summary depth, or run times in plain language at any time.

---

## 1. Create a Dedicated OpenBot Agent

1. Download and install OpenBot for Windows from the [OpenBot Releases page](https://github.com/nightly-labs/openbot/releases).
2. Create a new dedicated agent in OpenBot (for example, `PaperDesk Research Assistant`).
3. Keep the agent's local workspace enabled so it can install skills and write to PaperDesk's local `inbox/`.

---

## 2. Which Model to Choose

> [!IMPORTANT]
> **Use your own GPT (Codex) or Claude subscription for the main agent.**
> **Do NOT use Gemini for paper collection (searching, visiting publisher sites, downloading PDFs).** Using it to summarize PDFs that were already downloaded and verified is fine (see the agy section below).

- **Supported models**: Your own personal **OpenAI GPT (Codex)** or **Anthropic Claude** subscription.
- **Why**:
  - PaperDesk and its OpenBot workflow rely strictly on each user's own personal subscription (no shared accounts or proxies).
  - Unattended scheduled runs and the bundled skills (`paperdesk-handoff`, `paper-pdf-retrieval`) are designed and verified for GPT (Codex) and Claude agents.
  - **Do not assign Gemini** to the main agent that runs collection. A summary-only writer sub-agent (agy) is the exception.

### Optional: delegate summary writing to agy

With the [`paperdesk-agy`](../integrations/openbot/paperdesk-agy/README.en.md) kit, the main agent only selects papers, saves PDFs and checks results. The Antigravity CLI (`agy`) handles extraction, drafting, PDF verification and PaperDesk delivery.

- **You set both models yourself.** PaperDesk does not choose them.
- **Main agent**: choose it in OpenBot. **Claude is recommended.**
- **agy (writer sub-agent)**: set `PDAGY_MODEL` (default `gemini-4-neon-high`). agy only reads and summarizes PDFs that the main agent already downloaded and verified, and it does not visit websites. Because the main agent re-checks and reports every result, a Gemini-family model is fine in this sub-agent role.

---

## 3. Copy-Paste the Installer Prompt

Paste the prompt below directly into your new OpenBot agent chat:

```text
Read integrations/openbot/INSTALL_AGENT_PROMPT.md in https://github.com/HSoo-Kim/paperdesk, install PaperDesk following those instructions, and set up my daily paper collection and weekly recommendations. Ask me the required setup questions first before creating any schedules.
```

The agent will:
1. Install or update PaperDesk from the latest release, install the bundled skills (`paperdesk-handoff` and `paper-pdf-retrieval`), and verify the `inbox/` handoff with one sample file.
2. Interview you with **10 structured questions** (storage folder, institutional PDF download via your signed-in browser, research topics/keywords/seed papers, journals/conferences/arXiv, daily collection settings, weekly recommendation settings, summary format & GPU/CPU, initial categories & deduplication, notification channel, and model) before creating any schedule.
3. Summarize your answers, wait for your explicit confirmation, and then create the schedules in OpenBot.

---

## 4. Adjusting Later by Chat

After setup, you can update any preference by chatting with the agent in plain language:

- *"Add 'graph transformers' to my keywords and exclude 'medical imaging'."*
- *"Move the daily brief to weekdays at 08:30 local time and limit it to 2 papers."*
- *"For weekly recommendations, pick 5 papers closely related to my existing library every Monday at 09:00."*
- *"Always explain every symbol in the key equations."*

For the local JSON handoff contract and manual verification steps, see [`OPENBOT.md`](../OPENBOT.md).

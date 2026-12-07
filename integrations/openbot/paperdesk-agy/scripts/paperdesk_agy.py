"""Hand every step after PDF retrieval to Antigravity CLI (agy) and deliver to PaperDesk.

Usage:
  python paperdesk_agy.py --manifest run.json [--paperdesk-data DIR] [--paperdesk-url URL] [--keep]

run.json (written by the main agent after it selected papers and saved/verified PDFs):
{
  "kind": "daily" | "weekly", "date": "YYYY-MM-DD", "runId": "openbot-YYYY-MM-DD-daily-0900",
  "deliverBy": "08:50",                      # optional KST time; paper sessions stop before it
  "papers": [{
    "rank": 1, "title": "...", "authors": ["..."], "journal": "...", "year": 2026,
    "doi": "...", "url": "https://...", "published": "2026-11-24", "volume": "", "codeUrl": "",
    "pdf": "C:\\...\\paper.pdf", "pdfPath": "<relative to the PaperDesk PDF root or empty>",
    "topic": "1. Traffic Signal Control",
    "reuse": false,                          # weekly only: existing PaperDesk summary is reused
    "noPdf": false,                          # weekly only: recommended without PDF, summary stays empty
    "reason": "", "tags": []                 # only needed when reuse or noPdf is true
  }]
}

Per new paper: session 1 (agy) extracts and drafts, session 2 (agy, fresh) verifies against the PDF and
finalizes. Then session 3 (agy) validates and delivers once. Every session is deleted after it ends.
agy may read/write only its own folder under PDAGY_WORK_ROOT and run only the fixed pd_*.py helpers.

Environment (all optional):
  PDAGY_MODEL          agy model (user's choice; default gemini-4-neon-high)
  PDAGY_AGY            agy executable (default agy)
  PDAGY_WORK_ROOT      agy work folder; keep it outside the user profile (default C:\\PaperDeskAgy)
  PAPERDESK_DATA_DIR   PaperDesk data folder (inbox/, local/extracted/); falls back to PAPERDESK_DIR,
                       then %LOCALAPPDATA%\\PaperDesk
  PDAGY_EXTRACTOR_DIR  PaperDesk extractor folder with extract.ps1 and .venv
                       (default <PAPERDESK_APP_ROOT or data folder>\\extractor)
  PAPERDESK_PDF_ROOT   root that pdfPath is relative to (passed to paperdesk-handoff)
  PDAGY_AUDIENCE       reader description used in the writing rules
Prints one JSON result for the main agent, which posts the chat notification.
"""
import argparse
import datetime as dt
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import agy_session  # noqa: E402
import prompts  # noqa: E402

WORK_ROOT = Path(os.environ.get("PDAGY_WORK_ROOT") or r"C:\PaperDeskAgy")


def default_data_dir():
    for key in ("PAPERDESK_DATA_DIR", "PAPERDESK_DIR"):
        if os.environ.get(key, "").strip():
            return Path(os.environ[key].strip()).expanduser()
    return Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local") / "PaperDesk"


def default_extractor_dir(data_dir):
    if os.environ.get("PDAGY_EXTRACTOR_DIR", "").strip():
        return Path(os.environ["PDAGY_EXTRACTOR_DIR"].strip()).expanduser()
    app_root = os.environ.get("PAPERDESK_APP_ROOT", "").strip()
    return (Path(app_root) if app_root else data_dir) / "extractor"


KST = dt.timezone(dt.timedelta(hours=9))
TOOLS = str(HERE)
DENY_ROOTS = (r"C:\Users", r"C:\Windows", r"C:\Program Files", r"C:\Program Files (x86)", r"C:\ProgramData")
DENY = [f"{op}({root})" for op in ("read_file", "write_file") for root in DENY_ROOTS]


def rx(path):
    return path.replace("\\", "\\\\").replace(".", "\\.")


FIGURE_ALLOW = [
    f"command(regex:python {rx(TOOLS)}\\\\pd_figure\\.py --fig [0-9]+ --page [0-9]+)",
    f"command(regex:python {rx(TOOLS)}\\\\pd_figure\\.py --fig [0-9]+ --page [0-9]+ --clip [0-9.]+,[0-9.]+,[0-9.]+,[0-9.]+)",
]
DRAFT_ALLOW = [f"command(python {TOOLS}\\pd_extract.py)", *FIGURE_ALLOW]
VERIFY_ALLOW = [f"command(python {TOOLS}\\pd_deliver.py --check-paper)", *FIGURE_ALLOW]
DELIVER_ALLOW = [f"command(python {TOOLS}\\pd_deliver.py --dry-run)", f"command(python {TOOLS}\\pd_deliver.py)"]


def parse_json_line(text):
    for line in reversed(text.strip().splitlines()):
        line = line.strip().strip("`")
        if line.startswith("{"):
            try:
                return json.loads(line)
            except ValueError:
                continue
    return {}


class Runner:
    def __init__(self, manifest, args):
        self.m = manifest
        self.args = args
        self.sessions = []
        self.lock = threading.Lock()
        stamp = dt.datetime.now(KST).strftime("%H%M%S")
        self.run_root = WORK_ROOT / f"{manifest['runId']}-{stamp}"
        self.ctl = Path(tempfile.mkdtemp(prefix="pdagy-ctl-"))
        self.data_dir = Path(args.paperdesk_data) if args.paperdesk_data else default_data_dir()
        self.extractor = default_extractor_dir(self.data_dir)
        self.deadline = None
        if manifest.get("deliverBy"):
            h, mnt = map(int, manifest["deliverBy"].split(":"))
            now = dt.datetime.now(KST)
            self.deadline = now.replace(hour=h, minute=mnt, second=0, microsecond=0).timestamp()

    def env(self, extra):
        env = dict(os.environ)
        env.update({
            "PDAGY_EXTRACTED_ROOT": str(self.data_dir / "local" / "extracted"),
            "PDAGY_EXTRACTOR_DIR": str(self.extractor),
            "PDAGY_CTL": str(self.ctl),
            "PDAGY_MANIFEST": str(self.ctl / "manifest.json"),
            "PDAGY_RUN": str(self.run_root),
            "PAPERDESK_DIR": str(self.data_dir),
            "PYTHONIOENCODING": "utf-8",
        })
        env.pop("PAPERDESK_DATA_DIR", None)  # the handoff gets --paperdesk-dir explicitly
        if self.args.paperdesk_url:
            env["PAPERDESK_URL"] = self.args.paperdesk_url
        env.update(extra)
        return env

    def timeout(self, default):
        if not self.deadline:
            return default
        return max(30, min(default, int(self.deadline - time.time() - 20)))

    def session(self, name, prompt, cwd, allow, timeout, env):
        started = time.time()
        rec = {"name": name, "status": "failed", "cleaned": False}
        try:
            text, _ = agy_session.run(prompt, str(cwd), agy_session.build_settings(allow, DENY),
                                      timeout, env=env, log_path=str(self.ctl / f"{name}.log"))
            rec.update(status="ok", response=parse_json_line(text))
            rec["cleaned"] = True
        except agy_session.AgyError as exc:
            rec["error"] = str(exc)
            rec["cleaned"] = "Could not verify removal" not in str(exc)
        rec["seconds"] = round(time.time() - started)
        with self.lock:
            self.sessions.append(rec)
        return rec

    def paper(self, p, result):
        folder = self.run_root / p["dir"]
        env = self.env({"PDAGY_PDF": p["pdf"], "PDAGY_WORK": str(folder)})
        draft = self.session(f"{p['dir']}-draft", prompts.render(prompts.DRAFT, TOOLS), folder, DRAFT_ALLOW,
                             self.timeout(1500), env)
        if not (folder / "draft.md").is_file():
            result.update(status="failed", reason=f"draft session: {draft.get('error') or 'no draft.md'}")
            return
        if self.deadline and time.time() > self.deadline - 120:
            result.update(status="failed", reason="no time left for independent verification")
            return
        verify = self.session(f"{p['dir']}-verify", prompts.render(prompts.VERIFY, TOOLS), folder, VERIFY_ALLOW,
                              self.timeout(1200), env)
        if not (folder / "final.md").is_file():
            result.update(status="failed", reason=f"verify session: {verify.get('error') or 'no final.md'}")
            return
        review = {}
        try:
            review = json.loads((folder / "review.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            pass
        result.update(status="ready", fixed=len(review.get("fixed", []) or []),
                      unresolved=review.get("unresolved", []))

    def run(self):
        papers = self.m["papers"]
        self.run_root.mkdir(parents=True)
        results, threads = {}, []
        for p in papers:
            p["dir"] = f"paper-{p.get('rank', papers.index(p) + 1)}"
            results[p["dir"]] = {"rank": p.get("rank"), "title": p["title"]}
            if p.get("reuse"):
                results[p["dir"]]["status"] = "reuse"
                continue
            if p.get("noPdf"):
                results[p["dir"]].update(status="failed", reason="original PDF not obtained")
                continue
            folder = self.run_root / p["dir"]
            folder.mkdir()
            shutil.copy2(p["pdf"], folder / "source.pdf")
            meta = {k: p.get(k) for k in ("title", "authors", "journal", "year", "volume", "published", "doi", "url",
                                          "codeUrl", "topic")}
            meta["kind"] = self.m["kind"]
            meta["pdfStatus"] = "로컬 PDF 저장·제목/DOI 확인" if p.get("pdfPath") else "로컬 PDF 연결 없음"
            (folder / "meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8")
            t = threading.Thread(target=self.paper, args=(p, results[p["dir"]]))
            t.start()
            threads.append(t)
        for t in threads:
            t.join()

        for p in papers:
            if results[p["dir"]].get("status") == "failed":
                p["failed"] = True
        ctl_manifest = {k: self.m[k] for k in ("kind", "date", "runId")}
        ctl_manifest["papers"] = papers
        (self.ctl / "manifest.json").write_text(json.dumps(ctl_manifest, ensure_ascii=False, indent=1), encoding="utf-8")

        deliverable = [p for p in papers if not p.get("failed") or self.m["kind"] == "weekly"]
        delivered_by = None
        if deliverable:
            env = self.env({})
            self.session("deliver", prompts.render(prompts.DELIVER, TOOLS), self.run_root, DELIVER_ALLOW,
                         self.timeout(900) if self.deadline else 900, env)
            if (self.ctl / "delivery.json").is_file():
                delivered_by = "agy"
            elif not (self.ctl / "delivered.marker").exists():
                delivered_by = self.fallback_deliver(papers, env)
        delivery = {}
        if (self.ctl / "delivery.json").is_file():
            delivery = json.loads((self.ctl / "delivery.json").read_text(encoding="utf-8"))
        return self.report(papers, results, delivery, delivered_by)

    def fallback_deliver(self, papers, env):
        """agy could not finish delivery: drop papers that stay invalid and deliver the rest deterministically."""
        tool = [sys.executable, str(HERE / "pd_deliver.py")]
        dry = subprocess.run([*tool, "--dry-run"], capture_output=True, env=env, timeout=120)
        try:
            check = json.loads(dry.stdout.decode("utf-8"))
        except ValueError:
            return None
        bad = {i["title"] for i in check.get("papers", []) if i.get("status") == "invalid"}
        for p in papers:
            if p["title"] in bad:
                p["failed"] = True
                p["failedReason"] = "format check still failing after agy delivery session"
        ctl_manifest = json.loads((self.ctl / "manifest.json").read_text(encoding="utf-8"))
        ctl_manifest["papers"] = papers
        (self.ctl / "manifest.json").write_text(json.dumps(ctl_manifest, ensure_ascii=False, indent=1), encoding="utf-8")
        if not [p for p in papers if not p.get("failed") or self.m["kind"] == "weekly"]:
            return None
        subprocess.run(tool, capture_output=True, env=env, timeout=300)
        return "wrapper-fallback"

    def report(self, papers, results, delivery, delivered_by):
        checks = {c["title"]: c for c in delivery.get("checks", [])}
        items = {i["title"]: i for i in delivery.get("papers", [])}
        out = []
        for p in papers:
            r = results[p["dir"]]
            item, chk = items.get(p["title"], {}), checks.get(p["title"], {})
            out.append({
                "rank": p.get("rank"), "title": p["title"],
                "summary": r.get("status") if not p.get("failedReason") else "failed",
                "failReason": r.get("reason") or p.get("failedReason"),
                "deliveryItem": item.get("status"), "formatErrors": item.get("errors", []),
                "calendar": item.get("calendar"), "reason": item.get("reason") or p.get("reason"),
                "verifyFixed": r.get("fixed"), "unresolved": r.get("unresolved"),
                "deepLink": chk.get("deepLink"), "pdfLinked": chk.get("pdfLinked"),
                "figuresChecked": chk.get("figures"), "problems": chk.get("problems", []),
            })
        return {
            "kind": self.m["kind"], "date": self.m["date"], "runId": self.m["runId"],
            "delivery": {k: delivery.get(k) for k in ("status", "receiptStatus", "counts", "inboxFile", "warnings", "errors")},
            "deliveredBy": delivered_by, "papers": out,
            "sessions": [{k: s.get(k) for k in ("name", "status", "seconds", "cleaned", "error", "response")}
                         for s in self.sessions],
            "allSessionsCleaned": all(s.get("cleaned") for s in self.sessions),
        }

    def cleanup(self):
        if self.args.keep:
            return {"kept": [str(self.run_root), str(self.ctl)]}
        removed = True
        for path in (self.run_root, self.ctl):
            shutil.rmtree(path, ignore_errors=True)
            removed &= not path.exists()
        return {"workFilesRemoved": removed}


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser()
    parser.add_argument("--manifest", required=True)
    parser.add_argument("--paperdesk-data", help="PaperDesk data dir (default: $PAPERDESK_DATA_DIR, $PAPERDESK_DIR, or %%LOCALAPPDATA%%/PaperDesk).")
    parser.add_argument("--paperdesk-url", help="PaperDesk URL (default http://127.0.0.1:8765). Use for tests.")
    parser.add_argument("--keep", action="store_true", help="Keep work files for debugging.")
    args = parser.parse_args()
    manifest = json.loads(Path(args.manifest).read_text(encoding="utf-8-sig"))
    if manifest.get("kind") not in ("daily", "weekly"):
        parser.error("kind must be daily or weekly")
    for p in manifest["papers"]:
        if p.get("noPdf") and manifest["kind"] != "weekly":
            parser.error("noPdf is only for weekly recommendations")
        if not (p.get("reuse") or p.get("noPdf")) and not Path(p.get("pdf", "")).is_file():
            parser.error(f"PDF not found for: {p.get('title')}")
    runner = Runner(manifest, args)
    try:
        result = runner.run()
    except Exception as exc:  # noqa: BLE001
        result = {"status": "error", "error": repr(exc), "sessions": runner.sessions}
    result.update(runner.cleanup())
    print(json.dumps(result, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()

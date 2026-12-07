"""agy tool: validate final summaries, deliver one PaperDesk run, and check what PaperDesk shows.

  pd_deliver.py --dry-run   validate only (fix reported problems, then run again)
  pd_deliver.py             validate, deliver once, then check receipt, detail API, figures and PDF
"""
import json
import os
import re
import subprocess
import sys
import tempfile
import urllib.request
from pathlib import Path

from pd_common import emit, env_path, extracted_root, fail

HEADER = "## [ 30초 아침 브리핑 ]"
FIG_RE = re.compile(r"!\[[^\]]*\]\((/figures/([\w-]{1,64}_[0-9a-f]{8})/figures/(fig_[0-9]+_p[0-9]+(?:_b)?\.png))\)")
# paperdesk-handoff sits next to this kit both in the repo (integrations/openbot/) and when installed
# as OpenBot skills (.agents/skills/). PDAGY_HANDOFF overrides the path.
HANDOFF = Path(os.environ.get("PDAGY_HANDOFF") or Path(__file__).resolve().parents[2] / "paperdesk-handoff"
               / "scripts" / "paperdesk_inbox.py")


def check_summary(md, strict_length=False):
    errors, warnings = [], []
    lines = md.splitlines()
    try:
        start = next(i for i, line in enumerate(lines) if line.strip() == HEADER)
    except StopIteration:
        return [f"Missing the exact heading line '{HEADER}'."], warnings, None
    rest = [line for line in lines[start + 1:]]
    while rest and not rest[0].strip():
        rest.pop(0)
    cal = {"field": None, "topic": None, "method": []}
    if len(rest) < 3 or not rest[0].startswith("- 분야: "):
        errors.append("First line under the briefing heading must be '- 분야: ...'.")
    else:
        cal["field"] = rest[0][len("- 분야: "):].strip()
    if len(rest) < 2 or not rest[1].startswith("- 주제: "):
        errors.append("Second line under the briefing heading must be '- 주제: ...'.")
    else:
        cal["topic"] = rest[1][len("- 주제: "):].strip()
        if cal["topic"].endswith("."):
            errors.append("'- 주제:' must not end with a period.")
        if cal["topic"].endswith("함"):
            errors.append("'- 주제:' must end with a noun such as 평가/비교/추정/분석, not '~함'.")
    if len(rest) < 3 or not rest[2].startswith("- 방법론:"):
        errors.append("Third line under the briefing heading must start with '- 방법론:'.")
    else:
        inline = rest[2][len("- 방법론:"):].strip()
        if inline:
            cal["method"] = [inline]
            if inline != "원문에서 확인되지 않음" and not inline.endswith("함"):
                errors.append("One-line '- 방법론:' must end with '함' and no period.")
        else:
            for line in rest[3:]:
                if re.match(r"^\s{2,}- ", line):
                    item = line.strip()[2:].strip()
                    cal["method"].append(item)
                    if not item.endswith("함"):
                        errors.append(f"방법론 sub-bullet must end with '함' and no period: {item[:60]}")
                else:
                    break
            if not cal["method"]:
                errors.append("'- 방법론:' with no inline text needs indented '  - ...함' sub-bullets.")
    for digit in range(1, 7):
        if not re.search(rf"^#{{2,3}}\s*{digit}\.", md, re.M):
            errors.append(f"Missing numbered section heading '## {digit}. ...'.")
    for line in lines:
        if re.match(r"[0-6]\.\s", line):
            errors.append(f"Line starts with a number and period, so PaperDesk reads it as a section heading: '{line[:50]}'. Write '- 1단계: ...' instead.")
    if "```" in md:
        errors.append("Remove code blocks; formulas must be \\( ... \\) or \\[ ... \\] without backticks.")
    if re.search(r"`[^`]*\\[A-Za-z(\[]", md):
        errors.append("A LaTeX expression is wrapped in backticks; remove the backticks.")
    if re.search(r"(?<!\\)\$[^$\n]+(?<!\\)\$", md):
        errors.append("Use \\( ... \\) or \\[ ... \\] instead of $...$ math.")
    body_text = FIG_RE.sub("", md)
    for bad in sorted(set(re.findall(r"PDF \d+(?:[–~-]\d+)?(?:, ?\d+)+쪽", body_text)))[:5]:
        errors.append(f"Citation '{bad}' groups separate pages; write one '표 N · PDF M쪽' per page.")
    for bad in sorted(set(re.findall(r"(?:표|그림) \d+[a-z]\b", body_text)))[:5]:
        errors.append(f"Citation '{bad}' has a letter suffix; write '표 N · PDF M쪽' and name the panel in the sentence.")
    for bad in sorted(set(re.findall(r"(?:표|그림) \d+(?! · PDF \d)(?=[),])", body_text)))[:5]:
        errors.append(f"Citation '{bad}' has no page; write '{bad} · PDF M쪽'.")
    figs = FIG_RE.findall(md)
    if len(figs) > 5:
        errors.append(f"{len(figs)} figures embedded; use at most 5.")
    for url, slug, name in figs:
        if not (extracted_root() / slug / "figures" / name).is_file():
            errors.append(f"Figure file not found for {url}; use a file listed by pd_extract.py or made by pd_figure.py.")
    if re.search(r"!\[[^\]]*\]\((?!/figures/)", md):
        errors.append("Images must use /figures/<slug>/figures/<file>.png URLs.")
    body = FIG_RE.sub("", md)
    length = len(re.sub(r"\s+", "", body))
    hard = (2500, 4500) if strict_length else (1800, 6500)
    message = (f"Length {length} non-space characters (formulas included, figure lines excluded); "
               "target 2,800-4,200. Rewrite by dropping whole minor points, keep full readable sentences.")
    if length < hard[0] or length > hard[1]:
        errors.append(message)
    elif length < 2800 or length > 4200:
        warnings.append(message)
    return errors, warnings, cal


def load():
    manifest = json.loads(env_path("PDAGY_MANIFEST").read_text(encoding="utf-8"))
    run_root = env_path("PDAGY_RUN")
    return manifest, run_root


def build(manifest, run_root):
    papers, report, all_ok = [], [], True
    for p in manifest["papers"]:
        entry = {k: p.get(k) for k in ("title", "authors", "journal", "year", "doi", "url", "rank")}
        entry["pdfPath"] = p.get("pdfPath") or ""
        item = {"rank": p.get("rank"), "title": p["title"], "errors": [], "warnings": []}
        if p.get("reuse") or p.get("failed"):
            if manifest["kind"] != "weekly":
                item["status"] = "excluded"
                report.append(item)
                continue
            entry.update(topic=p.get("topic", ""), tags=p.get("tags", []), reason=p.get("reason", ""), summary="")
            item["status"] = "reuse" if p.get("reuse") else "no-summary"
            papers.append(entry)
            report.append(item)
            continue
        folder = run_root / p["dir"]
        final, meta_file = folder / "final.md", folder / "paper-meta.json"
        if not final.is_file():
            item["errors"].append(f"{p['dir']}/final.md is missing.")
        if not meta_file.is_file():
            item["errors"].append(f"{p['dir']}/paper-meta.json is missing.")
        meta = {}
        if meta_file.is_file():
            try:
                meta = json.loads(meta_file.read_text(encoding="utf-8"))
            except ValueError as exc:
                item["errors"].append(f"paper-meta.json is not valid JSON: {exc}")
        for key in ("reason", "tags"):
            if meta_file.is_file() and not meta.get(key):
                item["errors"].append(f"paper-meta.json needs a non-empty '{key}'.")
        if final.is_file():
            md = final.read_text(encoding="utf-8").strip()
            errs, warns, cal = check_summary(md)
            item["errors"] += errs
            item["warnings"] += warns
            item["calendar"] = cal
            entry["summary"] = md
        entry.update(topic=p.get("topic") or meta.get("topic", ""), tags=meta.get("tags", []), reason=meta.get("reason", ""))
        item["reason"] = entry["reason"]
        item["status"] = "ready" if not item["errors"] else "invalid"
        all_ok &= not item["errors"]
        papers.append(entry)
        report.append(item)
    run = {"schemaVersion": 1, "kind": manifest["kind"], "date": manifest["date"], "runId": manifest["runId"],
           "source": "OpenBot", "papers": papers}
    return run, report, all_ok


def http_get(url, timeout=10):
    with urllib.request.urlopen(url, timeout=timeout) as resp:
        return resp.status, resp.headers.get("Content-Type", ""), resp.read()


def post_check(receipt, run, base):
    checks = []
    by_title = {p["title"]: p for p in run["papers"]}
    for rp in receipt.get("papers", []):
        entry = by_title.get(rp.get("title"), {})
        c = {"title": rp.get("title"), "deepLink": rp.get("deepLink"), "pdfLinked": rp.get("pdfLinked"),
             "action": rp.get("action"), "problems": []}
        try:
            status, _, body = http_get(base + rp["apiLink"])
            text = body.decode("utf-8", "replace")
            summary = entry.get("summary", "")
            if summary and json.dumps(summary[:120], ensure_ascii=False)[1:-1] not in text:
                c["problems"].append("Detail API does not show the delivered summary text.")
        except Exception as exc:  # noqa: BLE001
            c["problems"].append(f"Detail API check failed: {exc}")
        figs = FIG_RE.findall(entry.get("summary", ""))
        c["figures"] = len(figs)
        for url, _, _ in figs:
            try:
                status, ctype, _ = http_get(base + url)
                if status != 200 or "image/png" not in ctype:
                    c["problems"].append(f"{url} returned {status} {ctype}")
            except Exception as exc:  # noqa: BLE001
                c["problems"].append(f"{url} failed: {exc}")
        if rp.get("pdfLinked"):
            try:
                status, ctype, body = http_get(base + rp["pdfLink"], timeout=20)
                if status != 200 or not body.startswith(b"%PDF"):
                    c["problems"].append(f"PDF link returned {status} {ctype}")
            except Exception as exc:  # noqa: BLE001
                c["problems"].append(f"PDF link failed: {exc}")
        elif entry.get("pdfPath"):
            c["problems"].append("pdfPath was sent but PaperDesk did not link the PDF.")
        checks.append(c)
    return checks


def check_paper():
    """Verification-session check of this paper's final.md and paper-meta.json (strict length)."""
    work = env_path("PDAGY_WORK")
    errors, warnings, cal = [], [], None
    final, meta_file = work / "final.md", work / "paper-meta.json"
    if not final.is_file():
        errors.append("final.md is missing.")
    else:
        errors, warnings, cal = check_summary(final.read_text(encoding="utf-8").strip(), strict_length=True)
    try:
        meta = json.loads(meta_file.read_text(encoding="utf-8"))
        for key in ("reason", "tags"):
            if not meta.get(key):
                errors.append(f"paper-meta.json needs a non-empty '{key}'.")
    except (OSError, ValueError) as exc:
        errors.append(f"paper-meta.json missing or invalid: {exc}")
    emit({"status": "valid" if not errors else "invalid", "errors": errors, "warnings": warnings, "calendar": cal})


def main():
    if sys.argv[1:] == ["--check-paper"]:
        check_paper()
        return
    dry = "--dry-run" in sys.argv[1:]
    if sys.argv[1:] not in ([], ["--dry-run"]):
        fail("Usage: pd_deliver.py [--dry-run | --check-paper]")
    manifest, run_root = load()
    run, report, ok = build(manifest, run_root)
    marker = env_path("PDAGY_CTL") / "delivered.marker"
    if dry or not ok:
        emit({"status": "valid" if ok else "invalid", "dryRun": dry, "papers": report,
              "next": "Fix every listed error, then run again." if not ok else "Run pd_deliver.py without --dry-run once."})
        return
    if marker.exists():
        fail("This run was already delivered once; do not deliver again.")
    marker.write_text("1", encoding="utf-8")
    fd, path = tempfile.mkstemp(prefix="pdagy-run-", suffix=".json")
    with os.fdopen(fd, "w", encoding="utf-8") as handle:
        json.dump(run, handle, ensure_ascii=False)
    try:
        call = subprocess.run([sys.executable, str(HANDOFF), "--input", path, "--wait", "30",
                               "--paperdesk-dir", str(env_path("PAPERDESK_DIR"))],
                              capture_output=True, timeout=120)
    finally:
        os.remove(path)
    out = call.stdout.decode("utf-8", "replace")
    try:
        result = json.loads(out)
    except ValueError:
        fail(f"Handoff gave no JSON (exit {call.returncode}): {call.stderr.decode('utf-8', 'replace')[-600:]}")
    receipt = result.get("receipt") or {}
    base = (os.environ.get("PAPERDESK_URL") or "http://127.0.0.1:8765").rstrip("/")
    checks = post_check(receipt, run, base) if result.get("status") == "delivered" else []
    final = {"status": result.get("status"), "inboxFile": result.get("inboxFile"),
             "receiptStatus": receipt.get("status"), "counts": receipt.get("counts"),
             "warnings": result.get("warnings", []) + receipt.get("warnings", []),
             "errors": result.get("errors", []) + receipt.get("errors", []),
             "papers": report, "checks": checks}
    (env_path("PDAGY_CTL") / "delivery.json").write_text(json.dumps(final, ensure_ascii=False, indent=1),
                                                         encoding="utf-8")
    emit(final)


if __name__ == "__main__":
    main()

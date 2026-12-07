"""agy tool: run the PaperDesk extractor on this session's PDF and copy the outputs into the workspace."""
import json
import shutil
import subprocess

from pd_common import emit, env_path, extracted_root, extractor_dir, fail

pdf = env_path("PDAGY_PDF")
work = env_path("PDAGY_WORK")
out_root = extracted_root()
script = extractor_dir() / "extract.ps1"
shell = shutil.which("pwsh") or shutil.which("powershell")
if not shell:
    fail("PowerShell not found.")
try:
    call = subprocess.run([shell, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(script), str(pdf),
                           "--json", "--out-root", str(out_root)], capture_output=True, timeout=1200)
except subprocess.TimeoutExpired:
    fail("Extractor timed out after 1200s.")
text = call.stdout.decode("utf-8", "replace")
try:
    data = json.loads(text[text.index("{"):])
except ValueError:
    fail(f"Extractor gave no JSON (exit {call.returncode}): {call.stderr.decode('utf-8', 'replace')[-800:]}")
if data.get("errors") or not data.get("results"):
    fail(f"Extractor errors: {data.get('errors')}")
res = data["results"][0]
files = res["files"]
dest = work / "extraction"
if dest.exists():
    shutil.rmtree(dest)
(dest / "figures").mkdir(parents=True)
for key, name in (("markdown", "paper_for_llm.md"), ("figures_json", "figures_filtered.json"),
                  ("pages_index", "pages_index.json")):
    shutil.copy2(files[key], dest / name)
src_dir = files["figures_dir"]
figures = json.loads((dest / "figures_filtered.json").read_text(encoding="utf-8"))
for fig in figures:
    shutil.copy2(f"{res['output_dir']}/{fig['file']}", dest / fig["file"])
summary = {
    "status": "ok",
    "slug": res["slug"],
    "text_engine": res.get("text_engine"),
    "figure_engine": res.get("figure_engine"),
    "fallback_reason": res.get("fallback_reason"),
    "cached": res.get("cached"),
    "page_count": (res.get("pdf_info") or {}).get("page_count"),
    "md_chars": (res.get("stats") or {}).get("md_chars"),
    "figures": [{"file": f["file"], "fig_num": f.get("fig_num"), "page": f.get("page"),
                 "caption": (f.get("caption") or "")[:160]} for f in figures],
    "workspace_files": ["extraction/paper_for_llm.md", "extraction/figures_filtered.json",
                        "extraction/pages_index.json", "extraction/figures/"],
    "figure_url_prefix": f"/figures/{res['slug']}/figures/",
}
(dest / "extract_report.json").write_text(json.dumps(summary, ensure_ascii=False, indent=1), encoding="utf-8")
emit(summary)

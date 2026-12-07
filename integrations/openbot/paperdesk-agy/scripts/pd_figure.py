"""agy tool: render a figure region of this session's PDF at 200 DPI into the PaperDesk figure folder.

Usage: pd_figure.py --fig N --page P [--clip x0,y0,x1,y1]   (page is 1-based; clip is page fractions 0..1)
"""
import argparse
import shutil
import subprocess

from pd_common import emit, env_path, extractor_dir, fail, find_slug_dir

RENDER = r"""
import sys, fitz
pdf, page, out, clip = sys.argv[1], int(sys.argv[2]), sys.argv[3], sys.argv[4]
doc = fitz.open(pdf)
if not 1 <= page <= doc.page_count:
    sys.exit(f"page {page} out of range 1..{doc.page_count}")
p = doc[page - 1]
r = p.rect
rect = r
if clip:
    x0, y0, x1, y1 = [float(v) for v in clip.split(",")]
    rect = fitz.Rect(r.x0 + x0 * r.width, r.y0 + y0 * r.height, r.x0 + x1 * r.width, r.y0 + y1 * r.height)
pix = p.get_pixmap(dpi=200, clip=rect)
pix.save(out)
print(pix.width, pix.height)
"""

parser = argparse.ArgumentParser()
parser.add_argument("--fig", type=int, required=True)
parser.add_argument("--page", type=int, required=True)
parser.add_argument("--clip", default="")
args = parser.parse_args()
if not (1 <= args.fig <= 99 and 1 <= args.page <= 999):
    fail("fig must be 1..99 and page 1..999")
if args.clip:
    try:
        vals = [float(v) for v in args.clip.split(",")]
    except ValueError:
        fail("clip must be x0,y0,x1,y1 fractions")
    if len(vals) != 4 or not all(0 <= v <= 1 for v in vals) or vals[0] >= vals[2] or vals[1] >= vals[3]:
        fail("clip must be x0,y0,x1,y1 with 0<=x0<x1<=1 and 0<=y0<y1<=1")

pdf = env_path("PDAGY_PDF")
work = env_path("PDAGY_WORK")
slug_dir = find_slug_dir(pdf)
if not slug_dir:
    fail("Run pd_extract.py first; no extraction found for this PDF.")
fig_dir = slug_dir / "figures"
base = f"fig_{args.fig:02d}_p{args.page:02d}"
name = f"{base}.png"
if (fig_dir / name).exists():
    name = f"{base}_b.png"
    if (fig_dir / name).exists():
        fail(f"{base}.png and {base}_b.png already exist; reuse one of them.")
venv_python = extractor_dir() / ".venv" / "Scripts" / "python.exe"
call = subprocess.run([str(venv_python), "-c", RENDER, str(pdf), str(args.page), str(fig_dir / name), args.clip],
                      capture_output=True, timeout=120)
if call.returncode:
    fail(call.stderr.decode("utf-8", "replace")[-500:])
(work / "extraction" / "figures").mkdir(parents=True, exist_ok=True)
shutil.copy2(fig_dir / name, work / "extraction" / "figures" / name)
w, h = call.stdout.decode().split()
emit({"status": "ok", "file": f"figures/{name}", "workspace_copy": f"extraction/figures/{name}",
      "markdown_url": f"/figures/{slug_dir.name}/figures/{name}", "size": [int(w), int(h)],
      "note": "View the workspace copy to confirm the crop before citing it."})

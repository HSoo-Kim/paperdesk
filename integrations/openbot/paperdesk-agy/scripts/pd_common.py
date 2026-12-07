"""Shared helpers for the agy-callable PaperDesk tools. Paths come from environment set by paperdesk_agy.py."""
import json
import os
import re
import sys
from pathlib import Path

def extractor_dir():
    """PaperDesk extractor folder (extract.ps1 and .venv), set by paperdesk_agy.py."""
    return env_path("PDAGY_EXTRACTOR_DIR")


SLUG_RE = re.compile(r"[\w-]{1,64}_[0-9a-f]{8}")


def env_path(name):
    value = os.environ.get(name, "").strip()
    if not value:
        fail(f"{name} is not set; run this tool only from a paperdesk_agy session.")
    return Path(value)


def fail(message, code=1):
    sys.stdout.reconfigure(encoding="utf-8")
    print(json.dumps({"status": "error", "error": message}, ensure_ascii=False))
    sys.exit(code)


def emit(obj):
    sys.stdout.reconfigure(encoding="utf-8")
    print(json.dumps(obj, ensure_ascii=False, indent=1))


def extracted_root():
    return env_path("PDAGY_EXTRACTED_ROOT")


def find_slug_dir(pdf):
    """Locate the extractor output folder for this exact PDF, outside the agent's reach."""
    root = extracted_root()
    target = os.path.normcase(os.path.abspath(pdf))
    best = None
    for manifest in root.glob("*/manifest.json"):
        try:
            data = json.loads(manifest.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if os.path.normcase(os.path.abspath(data.get("source_pdf", ""))) == target and SLUG_RE.fullmatch(manifest.parent.name):
            if best is None or manifest.stat().st_mtime > best.stat().st_mtime:
                best = manifest
    return best.parent if best else None

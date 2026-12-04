#!/usr/bin/env python3
"""Deliver an OpenBot paper run JSON atomically to PaperDesk's local inbox.

Python 3.10+ standard library only.

Usage:
  python paperdesk_inbox.py --input run.json [--paperdesk-dir DIR] [--pdf-root DIR] [--wait SECONDS]
"""

from __future__ import annotations

import argparse
import datetime as _dt
import hashlib
import json
import os
import re
import sys
import time
import io
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

DEFAULT_BASE_URL = os.environ.get("PAPERDESK_URL", "").strip().rstrip("/") or "http://127.0.0.1:8765"
DEFAULT_WAIT_SECONDS = 15.0
POLL_INTERVAL_SECONDS = 0.5
HTTP_TIMEOUT_SECONDS = 3.0

MAX_INBOX_FILE_BYTES = 10 * 1024 * 1024  # 10 MiB (matches paperdesk_store.py)
MAX_TEXT_FIELD_LEN = 500_000
MAX_TITLE_LEN = 2_000
MAX_TAGS_COUNT = 200
MAX_RUN_ID_LEN = 128

_ISO_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_WIN_DRIVE_RE = re.compile(r"^[A-Za-z]:")
_SLUG_UNSAFE_RE = re.compile(r"[^A-Za-z0-9_-]+")
_MULTI_DASH_RE = re.compile(r"-{2,}")

QUEUED_NOT_RUNNING_MSG = "queued: PaperDesk will ingest it on next start"


class HandoffValidationError(ValueError):
    """Raised when an OpenBot run payload fails PaperDesk contract validation."""


def default_paperdesk_dir() -> Path:
    for env_key in ("PAPERDESK_DATA_DIR", "PAPERDESK_DIR"):
        env_dir = os.environ.get(env_key, "").strip()
        if env_dir:
            return Path(env_dir).expanduser()
    local_app_data = os.environ.get("LOCALAPPDATA", "").strip()
    if local_app_data:
        return Path(local_app_data) / "PaperDesk"
    return Path.home() / "PaperDesk"


def default_pdf_root() -> Path:
    env_root = os.environ.get("PAPERDESK_PDF_ROOT", "").strip()
    if env_root:
        return Path(env_root).expanduser()
    return Path.home() / "Documents" / "PaperDesk" / "papers"


def is_valid_iso_date(value: str) -> bool:
    if not _ISO_DATE_RE.match(value):
        return False
    try:
        _dt.date.fromisoformat(value)
    except ValueError:
        return False
    return True


def slugify_run_id(run_id: str, max_len: int = 64) -> str:
    """Create a safe ASCII filename slug from runId."""
    cleaned = _SLUG_UNSAFE_RE.sub("-", run_id.strip())
    cleaned = _MULTI_DASH_RE.sub("-", cleaned).strip("-_")
    if not cleaned:
        cleaned = hashlib.sha256(run_id.encode("utf-8")).hexdigest()[:12]
    if len(cleaned) > max_len:
        cleaned = cleaned[:max_len].rstrip("-_")
        if not cleaned:
            cleaned = hashlib.sha256(run_id.encode("utf-8")).hexdigest()[:12]
    return cleaned


def _parse_year(raw: Any, idx: int) -> int | None:
    if raw is None or raw == "":
        return None
    if isinstance(raw, bool):
        raise HandoffValidationError(f"papers[{idx}].year는 연도 정수여야 합니다.")
    if isinstance(raw, int):
        val = raw
    elif isinstance(raw, str) and raw.strip().isdigit():
        val = int(raw.strip())
    else:
        raise HandoffValidationError(f"papers[{idx}].year는 연도 정수여야 합니다.")
    if val < 1900 or val > 2100:
        raise HandoffValidationError(
            f"papers[{idx}].year 값({val})이 허용 범위(1900~2100)를 벗어났습니다."
        )
    return val


def _clean_str_list(raw: Any, *, field_name: str, max_items: int) -> list[str]:
    if not isinstance(raw, list):
        raise HandoffValidationError(f"{field_name} 필드는 문자열 배열이어야 합니다.")
    if len(raw) > max_items:
        raise HandoffValidationError(
            f"{field_name} 항목 수는 최대 {max_items}개까지 허용됩니다."
        )
    result: list[str] = []
    for item in raw:
        if not isinstance(item, str):
            raise HandoffValidationError(f"{field_name} 항목은 문자열이어야 합니다.")
        cleaned = item.strip()
        if len(cleaned) > 128:
            raise HandoffValidationError(f"{field_name} 항목 길이가 제한(128자)을 초과했습니다.")
        if cleaned and cleaned not in result:
            result.append(cleaned)
    return result


def _relative_to_root(candidate: Path, root: Path) -> Path | None:
    """Return candidate relative to root, handling Windows drive/case differences."""
    try:
        return candidate.relative_to(root)
    except ValueError:
        pass
    if os.name == "nt":
        root_parts = root.parts
        cand_parts = candidate.parts
        if len(cand_parts) >= len(root_parts) and [
            p.lower() for p in cand_parts[: len(root_parts)]
        ] == [p.lower() for p in root_parts]:
            return Path(*cand_parts[len(root_parts) :])
    return None


def normalize_pdf_path(
    raw_pdf_path: str,
    pdf_root: Path,
    *,
    field_name: str,
) -> tuple[str, str | None]:
    """Validate and normalize pdfPath to a root-relative POSIX path.

    Returns (normalized_posix_path, warning_or_none).
    Raises HandoffValidationError if the path escapes pdf_root or is unsafe.
    """
    raw = raw_pdf_path.strip()
    if not raw:
        return ("", None)
    if "\x00" in raw:
        raise HandoffValidationError(f"{field_name}에 허용되지 않는 NULL 문자가 포함되어 있습니다.")

    resolved_root = pdf_root.expanduser().resolve(strict=False)

    # Detect absolute, tilde-prefixed, UNC, root-anchored, or Windows drive paths.
    is_drive = bool(_WIN_DRIVE_RE.match(raw))
    if is_drive and (len(raw) < 3 or raw[2] not in ("/", "\\")):
        raise HandoffValidationError(
            f"{field_name}('{raw}')은 잘못된 드라이브 상대 경로입니다. "
            f"PDF 루트({resolved_root}) 기준 상대 경로 또는 루트 내부 절대 경로를 사용하세요."
        )

    is_explicit_abs = (
        raw.startswith(("~", "/", "\\"))
        or is_drive
        or Path(raw).is_absolute()
    )

    if is_explicit_abs:
        # On Windows, a POSIX-style root path like '/etc/passwd' is not inside pdf_root.
        if os.name == "nt" and raw.startswith("/") and not raw.startswith("//"):
            raise HandoffValidationError(
                f"{field_name}('{raw}')이 PDF 루트({resolved_root}) 바깥을 가리킵니다."
            )
        candidate = Path(raw).expanduser().resolve(strict=False)
        rel = _relative_to_root(candidate, resolved_root)
        if rel is None:
            raise HandoffValidationError(
                f"{field_name}('{raw}')이 PDF 루트({resolved_root}) 바깥을 가리킵니다."
            )
        rel_parts = [p for p in rel.parts if p not in ("", ".")]
        if not rel_parts:
            raise HandoffValidationError(
                f"{field_name}('{raw}')은 PDF 루트 디렉터리 자체를 가리킬 수 없습니다."
            )
        if any(p == ".." for p in rel_parts):
            raise HandoffValidationError(
                f"{field_name}('{raw}')에 상위 경로 탐색('..')이 포함되어 있습니다."
            )
        norm_posix = "/".join(rel_parts)
        full_path = candidate
    else:
        unified = raw.replace("\\", "/")
        raw_parts = [p for p in unified.split("/") if p not in ("", ".")]
        if not raw_parts:
            raise HandoffValidationError(
                f"{field_name}('{raw}')이 유효한 파일 경로가 아닙니다."
            )
        if any(p == ".." for p in raw_parts):
            raise HandoffValidationError(
                f"{field_name}('{raw}')에 상위 경로 탐색('..')이 포함되어 PDF 루트 바깥으로 벗어날 수 있습니다."
            )
        candidate = (resolved_root / Path(*raw_parts)).resolve(strict=False)
        rel = _relative_to_root(candidate, resolved_root)
        if rel is None or not [p for p in rel.parts if p not in ("", ".")]:
            raise HandoffValidationError(
                f"{field_name}('{raw}')이 PDF 루트({resolved_root}) 바깥을 가리킵니다."
            )
        norm_posix = "/".join(raw_parts)
        full_path = candidate

    warning: str | None = None
    if not full_path.is_file():
        warning = (
            f"{field_name} 파일이 존재하지 않습니다(전달은 계속 진행): "
            f"{norm_posix} (PDF 루트: {resolved_root})"
        )
    return (norm_posix, warning)


def validate_and_normalize_payload(
    payload: Any,
    pdf_root: Path,
) -> tuple[dict[str, Any], list[str]]:
    """Validate payload against the PaperDesk inbox contract and normalize fields."""
    if not isinstance(payload, dict):
        raise HandoffValidationError("최상위 JSON 값은 객체여야 합니다.")

    schema_ver = payload.get("schemaVersion")
    if isinstance(schema_ver, bool) or schema_ver != 1:
        raise HandoffValidationError(
            f"지원하지 않는 schemaVersion입니다: {schema_ver!r} (정수 1만 지원)"
        )

    kind = payload.get("kind")
    if kind not in ("daily", "weekly"):
        raise HandoffValidationError("kind는 'daily' 또는 'weekly'여야 합니다.")

    date_str = payload.get("date")
    if not isinstance(date_str, str) or not is_valid_iso_date(date_str):
        raise HandoffValidationError("date는 유효한 YYYY-MM-DD 형식이어야 합니다.")

    run_id = payload.get("runId")
    if (
        not isinstance(run_id, str)
        or not run_id.strip()
        or len(run_id) > MAX_RUN_ID_LEN
    ):
        raise HandoffValidationError(
            f"runId는 비어 있지 않은 문자열(최대 {MAX_RUN_ID_LEN}자)이어야 합니다."
        )

    source_raw = payload.get("source", "OpenBot")
    if source_raw is None:
        source_val = "OpenBot"
    elif isinstance(source_raw, str):
        source_val = source_raw.strip() or "OpenBot"
    else:
        raise HandoffValidationError("source는 문자열이어야 합니다.")

    papers_raw = payload.get("papers")
    if not isinstance(papers_raw, list):
        raise HandoffValidationError("papers 필드는 배열이어야 합니다.")

    warnings: list[str] = []
    normalized_papers: list[dict[str, Any]] = []

    for idx, item in enumerate(papers_raw):
        if not isinstance(item, dict):
            raise HandoffValidationError(f"papers[{idx}] 항목은 JSON 객체여야 합니다.")

        title = item.get("title")
        if not isinstance(title, str) or not title.strip():
            raise HandoffValidationError(
                f"papers[{idx}].title은 비어 있지 않은 문자열이어야 합니다."
            )
        if len(title) > MAX_TITLE_LEN:
            raise HandoffValidationError(
                f"papers[{idx}].title 길이가 제한({MAX_TITLE_LEN}자)을 초과했습니다."
            )

        topic = item.get("topic", "")
        if topic is None:
            topic = ""
        if not isinstance(topic, str):
            raise HandoffValidationError(f"papers[{idx}].topic은 문자열이어야 합니다.")

        year = _parse_year(item.get("year"), idx)

        journal = item.get("journal", "")
        if journal is None:
            journal = ""
        if not isinstance(journal, str):
            raise HandoffValidationError(f"papers[{idx}].journal은 문자열이어야 합니다.")

        doi = item.get("doi", "")
        if doi is None:
            doi = ""
        if not isinstance(doi, str):
            raise HandoffValidationError(f"papers[{idx}].doi는 문자열이어야 합니다.")

        url = item.get("url", "")
        if url is None:
            url = ""
        if not isinstance(url, str):
            raise HandoffValidationError(f"papers[{idx}].url은 문자열이어야 합니다.")

        authors_raw = item.get("authors", [])
        if authors_raw is None:
            authors: list[str] = []
        elif isinstance(authors_raw, str):
            authors = [a.strip() for a in authors_raw.split(",") if a.strip()]
        elif isinstance(authors_raw, list) and all(isinstance(a, str) for a in authors_raw):
            authors = [a.strip() for a in authors_raw if a.strip()]
        else:
            raise HandoffValidationError(f"papers[{idx}].authors 형식이 올바르지 않습니다.")

        pdf_raw = item.get("pdfPath", "")
        if pdf_raw is None:
            pdf_raw = ""
        if not isinstance(pdf_raw, str):
            raise HandoffValidationError(f"papers[{idx}].pdfPath는 문자열이어야 합니다.")
        pdf_norm, pdf_warning = normalize_pdf_path(
            pdf_raw, pdf_root, field_name=f"papers[{idx}].pdfPath"
        )
        if pdf_warning:
            warnings.append(pdf_warning)

        rank_raw = item.get("rank")
        if rank_raw is None:
            rank_val = idx + 1
        elif isinstance(rank_raw, bool) or not isinstance(rank_raw, int) or rank_raw < 1:
            raise HandoffValidationError(
                f"papers[{idx}].rank는 1 이상의 정수여야 합니다."
            )
        else:
            rank_val = rank_raw

        reason = item.get("reason", "")
        if reason is None:
            reason = ""
        if not isinstance(reason, str):
            raise HandoffValidationError(f"papers[{idx}].reason은 문자열이어야 합니다.")

        tags_combined: list[str] = []
        for key_name in ("tags", "keywords"):
            raw_list = item.get(key_name)
            if raw_list is not None:
                for tag in _clean_str_list(
                    raw_list,
                    field_name=f"papers[{idx}].{key_name}",
                    max_items=MAX_TAGS_COUNT,
                ):
                    if tag not in tags_combined:
                        tags_combined.append(tag)

        summary = item.get("summary", "")
        if summary is None:
            summary = ""
        if not isinstance(summary, str):
            raise HandoffValidationError(f"papers[{idx}].summary는 문자열이어야 합니다.")
        if len(summary) > MAX_TEXT_FIELD_LEN:
            raise HandoffValidationError(
                f"papers[{idx}].summary 길이가 제한({MAX_TEXT_FIELD_LEN}자)을 초과했습니다."
            )

        normalized_papers.append(
            {
                "title": title.strip(),
                "topic": topic.strip(),
                "year": year,
                "journal": journal.strip(),
                "doi": doi.strip(),
                "url": url.strip(),
                "authors": authors,
                "pdfPath": pdf_norm,
                "rank": rank_val,
                "reason": reason.strip(),
                "tags": tags_combined,
                "summary": summary,
            }
        )

    normalized = {
        "schemaVersion": 1,
        "kind": kind,
        "date": date_str,
        "runId": run_id.strip(),
        "source": source_val,
        "papers": normalized_papers,
    }
    return (normalized, warnings)


def serialize_utf8_no_bom(payload: dict[str, Any]) -> bytes:
    text = json.dumps(payload, ensure_ascii=False, indent=2) + "\n"
    data = text.encode("utf-8")
    if len(data) > MAX_INBOX_FILE_BYTES:
        raise HandoffValidationError(
            f"생성된 JSON 크기({len(data)} bytes)가 허용 한도({MAX_INBOX_FILE_BYTES} bytes)를 초과했습니다."
        )
    return data


def atomic_write_inbox_file(
    inbox_dir: Path,
    filename: str,
    data: bytes,
) -> tuple[Path, str]:
    """Atomically write data to inbox/<filename>.

    Returns (target_path, state) where state is:
      - 'written': newly written via .tmp -> flush+fsync -> os.replace
      - 'identical': identical file already existed
      - 'conflict': a different file with the same name already exists (not overwritten)
    """
    inbox_dir.mkdir(parents=True, exist_ok=True)
    target_path = inbox_dir / filename

    if target_path.exists():
        existing = target_path.read_bytes()
        if existing == data:
            return (target_path, "identical")
        return (target_path, "conflict")

    tmp_path = inbox_dir / f"{filename}.tmp"
    try:
        with open(tmp_path, "wb") as fh:
            fh.write(data)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp_path, target_path)
    except Exception:
        try:
            if tmp_path.exists():
                tmp_path.unlink()
        except OSError:
            pass
        raise
    return (target_path, "written")


def find_receipt(
    receipts_dir: Path,
    inbox_filename: str,
    file_sha256: str,
) -> tuple[Path, dict[str, Any]] | None:
    """Locate PaperDesk receipt matching inbox_filename and file_sha256.

    PaperDesk names receipts as '<sanitized_stem_max48>_<sha256[:12]>.json'
    (see paperdesk_store.py:_write_receipt).
    """
    if not receipts_dir.is_dir():
        return None
    short_hash = file_sha256[:12]
    for candidate in sorted(receipts_dir.glob(f"*_{short_hash}.json")):
        if not candidate.is_file():
            continue
        try:
            parsed = json.loads(candidate.read_bytes().decode("utf-8"))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError):
            continue
        if not isinstance(parsed, dict):
            continue
        src_sha = parsed.get("sourceSha256")
        src_file = parsed.get("sourceFile")
        if src_sha is not None and src_sha != file_sha256:
            continue
        if src_file is not None and src_file != inbox_filename:
            continue
        return (candidate, parsed)
    return None


def trigger_paperdesk_state(base_url: str, timeout: float = HTTP_TIMEOUT_SECONDS) -> bool:
    """Call GET <base_url>/api/state once to check availability and trigger ingestion."""
    url = f"{base_url.rstrip('/')}/api/state"
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    req = urllib.request.Request(url, method="GET")
    try:
        with opener.open(req, timeout=timeout) as resp:
            status_code = getattr(resp, "status", 200)
            resp.read(64)
            return 200 <= status_code < 300
    except (urllib.error.URLError, OSError, TimeoutError):
        return False


def _merge_warnings(base: list[str], extra: Any) -> list[str]:
    merged = list(base)
    if isinstance(extra, list):
        for item in extra:
            if isinstance(item, str) and item.strip() and item not in merged:
                merged.append(item)
    return merged


def _build_receipt_result(
    inbox_path: Path,
    receipt: dict[str, Any],
    input_titles: list[str],
    warnings: list[str],
) -> tuple[dict[str, Any], int]:
    receipt_status = receipt.get("status")
    merged_warnings = _merge_warnings(warnings, receipt.get("warnings"))

    titles = receipt.get("titles")
    if not isinstance(titles, list):
        papers = receipt.get("papers")
        if isinstance(papers, list):
            titles = [
                str(p["title"])
                for p in papers
                if isinstance(p, dict) and isinstance(p.get("title"), str)
            ]
        else:
            titles = list(input_titles)

    deep_links = receipt.get("deepLinks")
    if not isinstance(deep_links, list):
        papers = receipt.get("papers")
        if isinstance(papers, list):
            deep_links = [
                str(p["deepLink"])
                for p in papers
                if isinstance(p, dict) and isinstance(p.get("deepLink"), str)
            ]
        else:
            deep_links = []

    if receipt_status == "success":
        return (
            {
                "status": "delivered",
                "inboxFile": str(inbox_path),
                "receipt": receipt,
                "titles": titles,
                "deepLinks": deep_links,
                "warnings": merged_warnings,
                "errors": [],
            },
            0,
        )

    receipt_errors = receipt.get("errors")
    errors = (
        [str(e) for e in receipt_errors if str(e).strip()]
        if isinstance(receipt_errors, list) and receipt_errors
        else [f"PaperDesk 영수증이 실패 상태를 반환했습니다(status={receipt_status!r})."]
    )
    return (
        {
            "status": "failed",
            "inboxFile": str(inbox_path),
            "receipt": receipt,
            "titles": titles,
            "deepLinks": deep_links,
            "warnings": merged_warnings,
            "errors": errors,
        },
        1,
    )


def deliver_run(
    *,
    input_path: Path,
    paperdesk_dir: Path,
    pdf_root: Path,
    wait_seconds: float,
    base_url: str = DEFAULT_BASE_URL,
) -> tuple[dict[str, Any], int]:
    """Validate, atomically deliver, and optionally wait for PaperDesk receipt."""
    if wait_seconds < 0:
        return (
            {
                "status": "failed",
                "inboxFile": None,
                "titles": [],
                "deepLinks": [],
                "warnings": [],
                "errors": ["--wait 값은 0 이상이어야 합니다."],
            },
            1,
        )

    # 1. Read and parse input JSON
    try:
        raw_bytes = input_path.read_bytes()
    except OSError as exc:
        return (
            {
                "status": "failed",
                "inboxFile": None,
                "titles": [],
                "deepLinks": [],
                "warnings": [],
                "errors": [f"입력 파일을 읽을 수 없습니다({input_path}): {exc}"],
            },
            1,
        )

    if b"\x00" in raw_bytes:
        return (
            {
                "status": "failed",
                "inboxFile": None,
                "titles": [],
                "deepLinks": [],
                "warnings": [],
                "errors": ["입력 파일에 허용되지 않는 NULL 바이트가 포함되어 있습니다."],
            },
            1,
        )

    try:
        payload = json.loads(raw_bytes.decode("utf-8-sig"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        return (
            {
                "status": "failed",
                "inboxFile": None,
                "titles": [],
                "deepLinks": [],
                "warnings": [],
                "errors": [f"입력 JSON 파싱 오류: {exc}"],
            },
            1,
        )

    # 2. Validate and normalize against PaperDesk contract
    try:
        normalized, warnings = validate_and_normalize_payload(payload, pdf_root)
        serialized = serialize_utf8_no_bom(normalized)
    except HandoffValidationError as exc:
        return (
            {
                "status": "failed",
                "inboxFile": None,
                "titles": [],
                "deepLinks": [],
                "warnings": [],
                "errors": [str(exc)],
            },
            1,
        )

    input_titles = [p["title"] for p in normalized["papers"]]
    run_slug = slugify_run_id(normalized["runId"])
    inbox_filename = f"{normalized['date']}-{normalized['kind']}-{run_slug}.json"
    inbox_dir = paperdesk_dir.expanduser() / "inbox"
    receipts_dir = paperdesk_dir.expanduser() / "receipts"

    # 3. Atomic write (refuse conflicting overwrite; tolerate identical content)
    try:
        target_path, write_state = atomic_write_inbox_file(inbox_dir, inbox_filename, serialized)
    except OSError as exc:
        return (
            {
                "status": "failed",
                "inboxFile": str(inbox_dir / inbox_filename),
                "titles": input_titles,
                "deepLinks": [],
                "warnings": warnings,
                "errors": [f"inbox 파일 기록 실패: {exc}"],
            },
            1,
        )

    if write_state == "conflict":
        return (
            {
                "status": "failed",
                "inboxFile": str(target_path),
                "titles": input_titles,
                "deepLinks": [],
                "warnings": warnings,
                "errors": [
                    f"동일한 이름의 다른 파일이 이미 존재하여 덮어쓰지 않았습니다: {target_path}"
                ],
            },
            1,
        )

    if write_state == "identical":
        warnings.append(f"동일한 내용의 파일이 이미 전달되어 있습니다: {target_path}")

    file_sha256 = hashlib.sha256(serialized).hexdigest()

    # If a matching receipt already exists (e.g., identical re-delivery), return it immediately.
    existing_receipt = find_receipt(receipts_dir, inbox_filename, file_sha256)
    if existing_receipt is not None:
        _, receipt_data = existing_receipt
        return _build_receipt_result(target_path, receipt_data, input_titles, warnings)

    # 4. Optional receipt wait when --wait > 0
    if wait_seconds <= 0:
        warnings.append(QUEUED_NOT_RUNNING_MSG)
        return (
            {
                "status": "queued",
                "inboxFile": str(target_path),
                "titles": input_titles,
                "deepLinks": [],
                "warnings": warnings,
                "errors": [],
            },
            0,
        )

    timeout = min(HTTP_TIMEOUT_SECONDS, max(1.0, wait_seconds))
    running = trigger_paperdesk_state(base_url, timeout=timeout)
    if not running:
        warnings.append(QUEUED_NOT_RUNNING_MSG)
        return (
            {
                "status": "queued",
                "inboxFile": str(target_path),
                "titles": input_titles,
                "deepLinks": [],
                "warnings": warnings,
                "errors": [],
            },
            0,
        )

    deadline = time.monotonic() + wait_seconds
    while True:
        found = find_receipt(receipts_dir, inbox_filename, file_sha256)
        if found is not None:
            _, receipt_data = found
            return _build_receipt_result(target_path, receipt_data, input_titles, warnings)
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            break
        time.sleep(min(POLL_INTERVAL_SECONDS, remaining))

    warnings.append(
        f"queued: PaperDesk responded to /api/state but no receipt appeared within {wait_seconds:g}s"
    )
    return (
        {
            "status": "queued",
            "inboxFile": str(target_path),
            "titles": input_titles,
            "deepLinks": [],
            "warnings": warnings,
            "errors": [],
        },
        0,
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Validate and atomically deliver an OpenBot run JSON to PaperDesk's inbox."
    )
    parser.add_argument(
        "--input",
        required=True,
        help="Path to the OpenBot run JSON file to deliver.",
    )
    parser.add_argument(
        "--paperdesk-dir",
        default=None,
        help="PaperDesk data directory (default: $PAPERDESK_DATA_DIR, $PAPERDESK_DIR, or %LOCALAPPDATA%/PaperDesk).",
    )
    parser.add_argument(
        "--pdf-root",
        default=None,
        help="PDF root directory (default: $PAPERDESK_PDF_ROOT or ~/Documents/PaperDesk/papers).",
    )
    parser.add_argument(
        "--wait",
        type=float,
        default=DEFAULT_WAIT_SECONDS,
        help=f"Seconds to wait for a PaperDesk receipt if running (default: {DEFAULT_WAIT_SECONDS:g}, 0 to skip).",
    )
    parser.add_argument(
        "--base-url",
        default=DEFAULT_BASE_URL,
        help=f"PaperDesk local API base URL (default: {DEFAULT_BASE_URL}).",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    if isinstance(sys.stdout, io.TextIOWrapper):
        sys.stdout.reconfigure(encoding="utf-8")

    parser = build_parser()
    args = parser.parse_args(argv)

    paperdesk_dir = (
        Path(args.paperdesk_dir).expanduser()
        if args.paperdesk_dir is not None
        else default_paperdesk_dir()
    )
    pdf_root = (
        Path(args.pdf_root).expanduser()
        if args.pdf_root is not None
        else default_pdf_root()
    )

    result, exit_code = deliver_run(
        input_path=Path(args.input),
        paperdesk_dir=paperdesk_dir,
        pdf_root=pdf_root,
        wait_seconds=args.wait,
        base_url=args.base_url,
    )
    json.dump(result, sys.stdout, ensure_ascii=False, indent=2)
    sys.stdout.write("\n")
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())

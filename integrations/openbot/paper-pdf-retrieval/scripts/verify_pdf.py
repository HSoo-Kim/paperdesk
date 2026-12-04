#!/usr/bin/env python3
"""Verify that a downloaded file is a real, non-empty PDF matching the target paper.

Uses Python 3 standard library only:
  - Checks %PDF- magic bytes (and rejects HTML error/login pages)
  - Counts pages via /Type /Pages /Count and /Type /Page fallback (including decompressed streams)
  - Resolves first pages' /Contents streams (with fallback to FlateDecode streams in the first part)
  - Checks whether DOI and/or title tokens appear in the first pages' text

Usage:
  python scripts/verify_pdf.py paper.pdf --doi "10.1038/nature14539" --title "Deep learning"
"""

from __future__ import annotations

import argparse
import io
import json
import os
import re
import sys
import zlib
from typing import Any

MAX_SCAN_BYTES = 4 * 1024 * 1024
MAX_STREAMS = 250
MAX_DECOMPRESSED_TOTAL = 10 * 1024 * 1024
FIRST_PAGES_TO_CHECK = 3

STOPWORDS = {
    "a",
    "an",
    "and",
    "are",
    "as",
    "at",
    "be",
    "by",
    "for",
    "from",
    "in",
    "into",
    "is",
    "it",
    "of",
    "on",
    "or",
    "that",
    "the",
    "to",
    "using",
    "via",
    "with",
}

OBJ_RE = re.compile(rb"(?:^|[\r\n])\s*(\d+)\s+\d+\s+obj\b(.*?)\bendobj", re.DOTALL)
STREAM_RE = re.compile(rb"stream\r?\n(.*?)\r?\n?endstream", re.DOTALL)
PAGES_COUNT_RE = re.compile(rb"/Type\s*/Pages\b[^<>]{0,400}?/Count\s+(\d+)", re.DOTALL)
PAGES_COUNT_REV_RE = re.compile(rb"/Count\s+(\d+)[^<>]{0,400}?/Type\s*/Pages\b", re.DOTALL)
PAGE_OBJ_RE = re.compile(rb"/Type\s*/Page(?![a-zA-Z0-9_])")
TJ_ARRAY_RE = re.compile(rb"\[(.*?)\]\s*TJ", re.DOTALL)
LITERAL_STR_RE = re.compile(rb"\((?:\\.|[^\\()])*\)")
HEX_STR_RE = re.compile(rb"<([0-9A-Fa-f\s]+)>")


def clean_doi(raw: str | None) -> str | None:
    if not raw:
        return None
    text = raw.strip()
    text = re.sub(r"^https?://(?:dx\.)?doi\.org/", "", text, flags=re.IGNORECASE)
    text = re.sub(r"^doi:\s*", "", text, flags=re.IGNORECASE)
    return text.strip().rstrip(".,;)]}") or None


def unescape_pdf_literal(raw_bytes: bytes) -> str:
    """Decode a PDF literal string (without surrounding parentheses)."""
    out = bytearray()
    i = 0
    n = len(raw_bytes)
    while i < n:
        b = raw_bytes[i]
        if b == 0x5C and i + 1 < n:
            nxt = raw_bytes[i + 1]
            if nxt == ord("n"):
                out.append(0x0A)
                i += 2
            elif nxt == ord("r"):
                out.append(0x0D)
                i += 2
            elif nxt == ord("t"):
                out.append(0x09)
                i += 2
            elif nxt == ord("b"):
                out.append(0x08)
                i += 2
            elif nxt == ord("f"):
                out.append(0x0C)
                i += 2
            elif nxt in (ord("("), ord(")"), ord("\\")):
                out.append(nxt)
                i += 2
            elif nxt in (0x0A, 0x0D):
                i += 2
                if nxt == 0x0D and i < n and raw_bytes[i] == 0x0A:
                    i += 1
            elif 0x30 <= nxt <= 0x37:
                oct_digits = bytes([nxt])
                j = i + 2
                while j < n and len(oct_digits) < 3 and 0x30 <= raw_bytes[j] <= 0x37:
                    oct_digits += bytes([raw_bytes[j]])
                    j += 1
                out.append(int(oct_digits, 8) & 0xFF)
                i = j
            else:
                out.append(nxt)
                i += 2
        else:
            out.append(b)
            i += 1

    if out.startswith(b"\xfe\xff"):
        return out[2:].decode("utf-16-be", errors="ignore")
    if out.startswith(b"\xff\xfe"):
        return out[2:].decode("utf-16-le", errors="ignore")
    return out.decode("latin-1", errors="ignore")


def decode_hex_string(hex_bytes: bytes, cmap: dict[int, str] | None = None) -> str:
    cleaned = re.sub(rb"\s+", b"", hex_bytes)
    if len(cleaned) % 2 == 1:
        cleaned += b"0"
    try:
        raw = bytes.fromhex(cleaned.decode("ascii"))
    except ValueError:
        return ""
    if raw.startswith(b"\xfe\xff"):
        return raw[2:].decode("utf-16-be", errors="ignore")
    if cmap:
        two_byte = any(k > 0xFF for k in cmap)
        if two_byte and len(raw) % 2 == 0:
            chars = []
            for i in range(0, len(raw), 2):
                code = (raw[i] << 8) | raw[i + 1]
                chars.append(cmap.get(code, ""))
            joined = "".join(chars)
            if joined.strip():
                return joined
        chars = [cmap.get(b, "") for b in raw]
        joined = "".join(chars)
        if joined.strip():
            return joined
    text = raw.decode("latin-1", errors="ignore")
    printable = sum(1 for ch in text if 32 <= ord(ch) <= 126)
    if text and printable / len(text) >= 0.7:
        return text
    return ""


def parse_tounicode_cmap(stream_bytes: bytes) -> dict[int, str]:
    cmap: dict[int, str] = {}
    if b"beginbfchar" not in stream_bytes and b"beginbfrange" not in stream_bytes:
        return cmap
    text = stream_bytes.decode("latin-1", errors="ignore")

    for block in re.findall(r"beginbfchar(.*?)endbfchar", text, re.DOTALL):
        for src_hex, dst_hex in re.findall(r"<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]+)>", block):
            try:
                src = int(src_hex, 16)
                dst_bytes = bytes.fromhex(dst_hex)
                dst = (
                    dst_bytes.decode("utf-16-be", errors="ignore")
                    if len(dst_bytes) >= 2
                    else dst_bytes.decode("latin-1", errors="ignore")
                )
                cmap[src] = dst
            except ValueError:
                continue

    for block in re.findall(r"beginbfrange(.*?)endbfrange", text, re.DOTALL):
        for line in block.splitlines():
            m = re.match(
                r"\s*<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]+)>",
                line,
            )
            if m:
                try:
                    start = int(m.group(1), 16)
                    end = int(m.group(2), 16)
                    dst_start = int(m.group(3), 16)
                    if end - start <= 256:
                        for idx in range(end - start + 1):
                            cmap[start + idx] = chr(dst_start + idx)
                except ValueError:
                    continue
    return cmap


def try_decompress(raw: bytes) -> bytes:
    for wbits in (zlib.MAX_WBITS, -zlib.MAX_WBITS):
        try:
            return zlib.decompress(raw, wbits)
        except zlib.error:
            continue
    return raw


def extract_text_from_content_stream(stream_bytes: bytes, cmap: dict[int, str]) -> str:
    parts: list[str] = []

    for arr_match in TJ_ARRAY_RE.finditer(stream_bytes):
        arr = arr_match.group(1)
        seg: list[str] = []
        pos = 0
        while pos < len(arr):
            ch = arr[pos : pos + 1]
            if ch == b"(":
                m = LITERAL_STR_RE.match(arr, pos)
                if m:
                    seg.append(unescape_pdf_literal(m.group(0)[1:-1]))
                    pos = m.end()
                    continue
            elif ch == b"<" and arr[pos : pos + 2] != b"<<":
                m = HEX_STR_RE.match(arr, pos)
                if m:
                    seg.append(decode_hex_string(m.group(1), cmap))
                    pos = m.end()
                    continue
            elif ch in b"-0123456789.":
                m = re.match(rb"-?\d+(?:\.\d+)?", arr[pos:])
                if m:
                    try:
                        val = float(m.group(0))
                        if val <= -120:
                            seg.append(" ")
                    except ValueError:
                        pass
                    pos += m.end()
                    continue
            pos += 1
        if seg:
            parts.append("".join(seg))

    for m in re.finditer(rb"(\((?:\\.|[^\\()])*\))\s*(?:Tj|'|\"|\b)", stream_bytes):
        parts.append(unescape_pdf_literal(m.group(1)[1:-1]))

    for m in re.finditer(rb"<([0-9A-Fa-f\s]+)>\s*Tj", stream_bytes):
        decoded = decode_hex_string(m.group(1), cmap)
        if decoded:
            parts.append(decoded)

    return "\n".join(parts)


def decompress_streams(data: bytes) -> list[bytes]:
    streams: list[bytes] = []
    total_size = 0
    for m in STREAM_RE.finditer(data):
        if len(streams) >= MAX_STREAMS or total_size >= MAX_DECOMPRESSED_TOTAL:
            break
        raw = m.group(1)
        decompressed: bytes | None = None
        for wbits in (zlib.MAX_WBITS, -zlib.MAX_WBITS):
            try:
                decompressed = zlib.decompress(raw, wbits)
                break
            except zlib.error:
                continue
        if decompressed is None:
            if len(raw) <= 256 * 1024 and (
                b"BT" in raw or b"/Type" in raw or b"xmp" in raw.lower() or b"doi" in raw.lower()
            ):
                decompressed = raw
        if decompressed is not None:
            total_size += len(decompressed)
            streams.append(decompressed)
    return streams


def resolve_first_page_streams(full_data: bytes, max_pages: int = FIRST_PAGES_TO_CHECK) -> list[bytes]:
    """Resolve /Pages -> /Kids -> /Contents streams for the first pages when uncompressed."""
    objs: dict[int, bytes] = {}
    for m in OBJ_RE.finditer(full_data):
        objs[int(m.group(1))] = m.group(2)

    if not objs:
        return []

    page_ids: list[int] = []
    visited: set[int] = set()

    def walk_pages(obj_id: int) -> None:
        if len(page_ids) >= max_pages or obj_id in visited:
            return
        visited.add(obj_id)
        body = objs.get(obj_id)
        if not body:
            return
        if re.search(rb"/Type\s*/Pages\b", body):
            kids_m = re.search(rb"/Kids\s*\[(.*?)\]", body, re.DOTALL)
            if kids_m:
                for kid_ref in re.findall(rb"(\d+)\s+\d+\s+R", kids_m.group(1)):
                    walk_pages(int(kid_ref))
                    if len(page_ids) >= max_pages:
                        return
        elif PAGE_OBJ_RE.search(body):
            page_ids.append(obj_id)

    root_pages_id: int | None = None
    for body in objs.values():
        if re.search(rb"/Type\s*/Catalog\b", body):
            m = re.search(rb"/Pages\s+(\d+)\s+\d+\s+R", body)
            if m:
                root_pages_id = int(m.group(1))
                break

    if root_pages_id is not None:
        walk_pages(root_pages_id)
    else:
        best_id = None
        best_count = -1
        for oid, body in objs.items():
            if re.search(rb"/Type\s*/Pages\b", body):
                cm = re.search(rb"/Count\s+(\d+)", body)
                cnt = int(cm.group(1)) if cm else 0
                if cnt > best_count:
                    best_count = cnt
                    best_id = oid
        if best_id is not None:
            walk_pages(best_id)

    result_streams: list[bytes] = []
    for pid in page_ids[:max_pages]:
        pbody = objs.get(pid, b"")
        cm = re.search(rb"/Contents\s*(?:\[([^\]]+)\]|(\d+)\s+\d+\s+R)", pbody, re.DOTALL)
        if not cm:
            continue
        cids: list[int] = []
        if cm.group(1):
            cids = [int(x) for x in re.findall(rb"(\d+)\s+\d+\s+R", cm.group(1))]
        elif cm.group(2):
            cids = [int(cm.group(2))]
        for cid in cids:
            cbody = objs.get(cid, b"")
            sm = STREAM_RE.search(cbody)
            if sm:
                result_streams.append(try_decompress(sm.group(1)))

    return result_streams


def count_pages(full_data: bytes, decompressed_streams: list[bytes]) -> int:
    counts: list[int] = []
    for regex in (PAGES_COUNT_RE, PAGES_COUNT_REV_RE):
        for m in regex.finditer(full_data):
            try:
                counts.append(int(m.group(1)))
            except ValueError:
                pass
    if counts:
        return max(counts)

    for st in decompressed_streams:
        for regex in (PAGES_COUNT_RE, PAGES_COUNT_REV_RE):
            for m in regex.finditer(st):
                try:
                    counts.append(int(m.group(1)))
                except ValueError:
                    pass
    if counts:
        return max(counts)

    raw_pages = len(PAGE_OBJ_RE.findall(full_data))
    if raw_pages > 0:
        return raw_pages
    return sum(len(PAGE_OBJ_RE.findall(st)) for st in decompressed_streams)


def extract_searchable_text(
    full_data: bytes,
    head_data: bytes,
    decompressed_streams: list[bytes],
) -> str:
    chunks: list[str] = []

    # 1. PDF Info dictionary & XMP metadata from head/tail
    tail_data = full_data[-65536:] if len(full_data) > 65536 else b""
    for blob in (head_data[: 256 * 1024], tail_data):
        for m in re.finditer(
            rb"/(?:Title|Subject|Keywords)\s*(\((?:\\.|[^\\()])*\)|<[0-9A-Fa-f\s]+>)",
            blob,
        ):
            tok = m.group(1)
            if tok.startswith(b"("):
                chunks.append(unescape_pdf_literal(tok[1:-1]))
            else:
                chunks.append(decode_hex_string(tok[1:-1]))
        for xb in re.findall(rb"<x:xmpmeta.*?</x:xmpmeta>", blob, re.DOTALL | re.IGNORECASE):
            chunks.append(xb.decode("utf-8", errors="ignore"))

    # 2. Build ToUnicode CMap from decompressed streams
    combined_cmap: dict[int, str] = {}
    for st in decompressed_streams:
        if b"beginbfchar" in st or b"beginbfrange" in st:
            combined_cmap.update(parse_tounicode_cmap(st))
        if b"xmpmeta" in st.lower() or b"dc:title" in st.lower():
            chunks.append(st.decode("utf-8", errors="ignore"))

    # 3. Prefer exact first-pages /Contents streams; fall back to scanning head streams
    first_page_streams = resolve_first_page_streams(full_data, max_pages=FIRST_PAGES_TO_CHECK)
    if first_page_streams:
        for st in first_page_streams:
            txt = extract_text_from_content_stream(st, combined_cmap)
            if txt.strip():
                chunks.append(txt)
    else:
        for st in decompressed_streams:
            if b"BT" in st or b"Tj" in st or b"TJ" in st:
                txt = extract_text_from_content_stream(st, combined_cmap)
                if txt.strip():
                    chunks.append(txt)

    return "\n".join(chunks)


def check_doi_match(text: str, doi: str) -> bool:
    doi_low = doi.lower()
    text_low = text.lower()
    if doi_low in text_low:
        return True
    compact_text = re.sub(r"\s+", "", text_low)
    compact_doi = re.sub(r"\s+", "", doi_low)
    return compact_doi in compact_text


def check_title_match(text: str, title: str) -> bool:
    norm_title = re.sub(r"[^a-z0-9]+", " ", title.lower()).strip()
    if not norm_title:
        return False
    norm_text = re.sub(r"[^a-z0-9]+", " ", text.lower())
    compact_text = norm_text.replace(" ", "")
    compact_title = norm_title.replace(" ", "")

    if norm_title in norm_text or (len(compact_title) >= 8 and compact_title in compact_text):
        return True

    words = norm_title.split()
    sig_words = [w for w in words if len(w) >= 3 and w not in STOPWORDS]
    if not sig_words:
        sig_words = [w for w in words if len(w) >= 2] or words

    if len(sig_words) <= 2:
        return False

    matched = sum(
        1 for w in sig_words if w in norm_text or (len(w) >= 4 and w in compact_text)
    )
    return (matched / len(sig_words)) >= 0.7


def verify_pdf(file_path: str, doi: str | None, title: str | None) -> dict[str, Any]:
    reasons: list[str] = []
    matched_doi: bool | None = None
    matched_title: bool | None = None

    if not os.path.isfile(file_path):
        return {
            "ok": False,
            "pages": 0,
            "matched_doi": matched_doi,
            "matched_title": matched_title,
            "reasons": [f"File not found: {file_path}"],
        }

    file_size = os.path.getsize(file_path)
    if file_size == 0:
        return {
            "ok": False,
            "pages": 0,
            "matched_doi": matched_doi,
            "matched_title": matched_title,
            "reasons": ["File is empty (0 bytes)."],
        }

    with open(file_path, "rb") as fh:
        full_data = fh.read()

    header = full_data[:1024]
    if b"%PDF-" not in header:
        snippet = header[:120].decode("latin-1", errors="replace").strip()
        if re.search(rb"<!doctype\s+html|<html\b", header, re.IGNORECASE):
            reasons.append("File is HTML, not a PDF (missing %PDF- magic bytes).")
        else:
            reasons.append(f"Missing %PDF- magic bytes in header (starts with: {snippet!r}).")
        return {
            "ok": False,
            "pages": 0,
            "matched_doi": matched_doi,
            "matched_title": matched_title,
            "reasons": reasons,
        }

    head_data = full_data[:MAX_SCAN_BYTES]
    decompressed = decompress_streams(head_data)
    pages = count_pages(full_data, decompressed)

    if pages <= 0:
        reasons.append("Could not detect any pages (pages == 0).")

    cleaned_doi = clean_doi(doi)
    cleaned_title = title.strip() if title else None

    if cleaned_doi or cleaned_title:
        searchable = extract_searchable_text(full_data, head_data, decompressed)
        if cleaned_doi:
            matched_doi = check_doi_match(searchable, cleaned_doi)
        if cleaned_title:
            matched_title = check_title_match(searchable, cleaned_title)

        if cleaned_doi and cleaned_title:
            if not (matched_doi or matched_title):
                reasons.append(
                    "Neither the target DOI nor title tokens were found in the first pages' text."
                )
        elif cleaned_doi and not matched_doi:
            reasons.append("Target DOI was not found in the first pages' text.")
        elif cleaned_title and not matched_title:
            reasons.append("Target title tokens were not found in the first pages' text.")

    ok = len(reasons) == 0
    if ok:
        summary = [f"Valid PDF header and {pages} page(s) detected."]
        if matched_doi:
            summary.append("DOI matched in extracted text.")
        if matched_title:
            summary.append("Title matched in extracted text.")
        reasons = summary

    return {
        "ok": ok,
        "pages": pages,
        "matched_doi": matched_doi,
        "matched_title": matched_title,
        "reasons": reasons,
    }


def main(argv: list[str] | None = None) -> int:
    if isinstance(sys.stdout, io.TextIOWrapper):
        sys.stdout.reconfigure(encoding="utf-8")

    parser = argparse.ArgumentParser(
        description="Verify a downloaded academic paper PDF."
    )
    parser.add_argument("file", help="Path to the PDF file to verify.")
    parser.add_argument("--doi", help="Expected DOI.")
    parser.add_argument("--title", help="Expected paper title.")
    args = parser.parse_args(argv)

    result = verify_pdf(args.file, args.doi, args.title)
    json.dump(result, sys.stdout, indent=2, ensure_ascii=False)
    sys.stdout.write("\n")
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())

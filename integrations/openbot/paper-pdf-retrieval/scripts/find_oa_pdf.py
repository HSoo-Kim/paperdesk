#!/usr/bin/env python3
"""Find open-access PDF candidate URLs for an academic paper.

Queries public, keyless endpoints using Python's standard library only:
  - Crossref (DOI resolution + link entries)
  - OpenAlex (best_oa_location, oa_locations, primary_location)
  - Semantic Scholar Graph API (openAccessPdf, ArXiv externalId)
  - arXiv Atom API (title search + ArXiv ID)
  - Europe PMC (open-access PDF links / PMCID render)

Usage:
  python scripts/find_oa_pdf.py "10.1038/nature14539"
  python scripts/find_oa_pdf.py --title "Attention Is All You Need"
  python scripts/find_oa_pdf.py "10.1038/nature14539" --title "Deep learning"
"""

from __future__ import annotations

import argparse
import http
import io
import json
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from typing import Any

USER_AGENT = "PaperPdfRetrievalSkill/1.0 (OpenBot Research Assistant; Python-urllib)"
TIMEOUT_SECONDS = 15

DOI_RE = re.compile(r"(10\.\d{4,9}/[^\s\"'<>]+)", re.IGNORECASE)
ARXIV_ID_RE = re.compile(
    r"(?:arxiv\.org/(?:abs|pdf)/|arxiv:)?(\d{4}\.\d{4,5}(?:v\d+)?|[a-z\-]+(?:\.[a-z\-]+)?/\d{7}(?:v\d+)?)",
    re.IGNORECASE,
)

VERSION_RANK = {
    "published": 0,
    "accepted": 1,
    "submitted": 2,
    "unknown": 3,
}


def clean_doi(raw: str | None) -> str | None:
    if not raw:
        return None
    text = raw.strip()
    text = re.sub(r"^https?://(?:dx\.)?doi\.org/", "", text, flags=re.IGNORECASE)
    text = re.sub(r"^doi:\s*", "", text, flags=re.IGNORECASE)
    text = text.rstrip(".,;)]}")
    m = DOI_RE.search(text)
    return m.group(1) if m else None


def normalize_text(text: str) -> str:
    text = re.sub(r"<[^>]+>", " ", text or "")
    text = re.sub(r"[^a-z0-9]+", " ", text.lower())
    return " ".join(text.split())


def title_similarity(a: str | None, b: str | None) -> float:
    na = normalize_text(a or "")
    nb = normalize_text(b or "")
    if not na or not nb:
        return 0.0
    if na == nb:
        return 1.0
    ta = set(na.split())
    tb = set(nb.split())
    if not ta or not tb:
        return 0.0
    return len(ta & tb) / len(ta | tb)


def normalize_version(raw: str | None) -> str:
    if not raw:
        return "unknown"
    low = raw.strip().lower()
    if "publish" in low or low in {"vor", "version of record"}:
        return "published"
    if "accept" in low or low in {"am", "aam", "author manuscript"}:
        return "accepted"
    if "submit" in low or "preprint" in low:
        return "submitted"
    return "unknown"


def canonical_arxiv_pdf(url: str) -> str:
    m = re.match(
        r"^https?://arxiv\.org/pdf/([^?#]+?)(?:v\d+)?(?:\.pdf)?$",
        url.strip(),
        re.IGNORECASE,
    )
    if m:
        return f"https://arxiv.org/pdf/{m.group(1)}.pdf"
    return url.strip()


def http_get(url: str, accept: str = "application/json") -> bytes:
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": USER_AGENT,
            "Accept": accept,
        },
    )
    with urllib.request.urlopen(req, timeout=TIMEOUT_SECONDS) as resp:
        return resp.read()


def http_get_json(url: str) -> Any:
    raw = http_get(url, accept="application/json")
    return json.loads(raw.decode("utf-8", errors="replace"))


def format_error(exc: Exception) -> str:
    if isinstance(exc, urllib.error.HTTPError):
        reason = str(exc.reason or "").strip()
        if not reason:
            try:
                reason = http.HTTPStatus(exc.code).phrase
            except ValueError:
                reason = "HTTP Error"
        return f"HTTP {exc.code}: {reason}"
    if isinstance(exc, urllib.error.URLError):
        return f"URL error: {exc.reason}"
    return f"{type(exc).__name__}: {exc}"


def extract_crossref_meta(item: dict[str, Any]) -> dict[str, Any]:
    titles = item.get("title") or []
    title = titles[0] if isinstance(titles, list) and titles else None
    year = None
    for date_field in ("published-print", "published-online", "issued", "created"):
        parts = (item.get(date_field) or {}).get("date-parts") or []
        if parts and parts[0] and isinstance(parts[0][0], int):
            year = parts[0][0]
            break
    authors = item.get("author") or []
    first_author = None
    if authors and isinstance(authors[0], dict):
        first_author = authors[0].get("family") or authors[0].get("name")
    return {
        "doi": clean_doi(item.get("DOI")),
        "title": title,
        "year": year,
        "first_author": first_author,
        "citations": int(item.get("is-referenced-by-count") or 0),
    }


def update_paper_meta(
    paper: dict[str, Any],
    meta: dict[str, Any],
    *,
    allow_replace: bool = False,
) -> None:
    if allow_replace:
        for k in ("doi", "title", "year", "first_author"):
            if meta.get(k):
                paper[k] = meta[k]
    else:
        for k in ("doi", "title", "year", "first_author"):
            if meta.get(k) and not paper.get(k):
                paper[k] = meta[k]


def query_crossref(
    doi: str | None,
    title: str | None,
    paper: dict[str, Any],
    meta_state: dict[str, int],
    candidates: list[dict[str, Any]],
    errors: dict[str, str],
) -> None:
    try:
        item: dict[str, Any] | None = None
        if doi:
            url = f"https://api.crossref.org/works/{urllib.parse.quote(doi, safe='')}"
            data = http_get_json(url)
            item = data.get("message")
        elif title:
            q = urllib.parse.urlencode({"query.title": title, "rows": "10"})
            url = f"https://api.crossref.org/works?{q}"
            data = http_get_json(url)
            items = (data.get("message") or {}).get("items") or []
            ranked: list[tuple[float, int, dict[str, Any]]] = []
            for cand in items:
                cand_titles = cand.get("title") or []
                cand_title = cand_titles[0] if cand_titles else ""
                score = title_similarity(title, cand_title)
                if score >= 0.85:
                    cites = int(cand.get("is-referenced-by-count") or 0)
                    ranked.append((round(score, 2), cites, cand))
            if ranked:
                ranked.sort(key=lambda x: (x[0], x[1]), reverse=True)
                item = ranked[0][2]

        if not item:
            return

        meta = extract_crossref_meta(item)
        cites = meta.pop("citations", 0)
        if doi or cites > meta_state["citations"]:
            update_paper_meta(
                paper,
                meta,
                allow_replace=(not doi and cites > meta_state["citations"]),
            )
            meta_state["citations"] = max(meta_state["citations"], cites)
        else:
            update_paper_meta(paper, meta, allow_replace=False)

        license_url = None
        licenses = item.get("license") or []
        if licenses and isinstance(licenses[0], dict):
            license_url = licenses[0].get("URL")

        for link in item.get("link") or []:
            if not isinstance(link, dict):
                continue
            link_url = link.get("URL")
            ctype = (link.get("content-type") or "").lower()
            if not link_url:
                continue
            if "pdf" in ctype or link_url.lower().endswith(".pdf"):
                version = normalize_version(link.get("content-version"))
                if version == "unknown":
                    version = "published"
                candidates.append(
                    {
                        "url": link_url,
                        "source": "crossref",
                        "kind": "pdf",
                        "version": version,
                        "license": license_url,
                        "landing_page_url": item.get("URL"),
                    }
                )
    except Exception as exc:
        errors["crossref"] = format_error(exc)


def collect_openalex_work(
    work: dict[str, Any],
    paper: dict[str, Any],
    meta_state: dict[str, int],
    explicit_doi: str | None,
    candidates: list[dict[str, Any]],
    arxiv_ids: set[str],
) -> None:
    authorships = work.get("authorships") or []
    first_author = None
    if authorships and isinstance(authorships[0], dict):
        author_name = (authorships[0].get("author") or {}).get("display_name")
        if author_name:
            first_author = author_name.split()[-1]

    meta = {
        "doi": clean_doi(work.get("doi")),
        "title": work.get("title"),
        "year": work.get("publication_year"),
        "first_author": first_author,
    }
    cites = int(work.get("cited_by_count") or 0)
    if not explicit_doi and cites > meta_state["citations"]:
        update_paper_meta(paper, meta, allow_replace=True)
        meta_state["citations"] = cites
    else:
        update_paper_meta(paper, meta, allow_replace=False)

    ids = work.get("ids") or {}
    for val in ids.values():
        if isinstance(val, str) and "arxiv" in val.lower():
            m = ARXIV_ID_RE.search(val)
            if m:
                arxiv_ids.add(m.group(1))

    locations: list[dict[str, Any]] = []
    best = work.get("best_oa_location")
    if isinstance(best, dict):
        locations.append(best)
    for loc in work.get("oa_locations") or []:
        if isinstance(loc, dict):
            locations.append(loc)
    for loc in work.get("locations") or []:
        if isinstance(loc, dict):
            locations.append(loc)
    primary = work.get("primary_location")
    if isinstance(primary, dict):
        locations.append(primary)

    for loc in locations:
        pdf_url = loc.get("pdf_url")
        landing = loc.get("landing_page_url")
        is_oa = bool(loc.get("is_oa"))
        if landing and "arxiv.org" in landing.lower():
            m = ARXIV_ID_RE.search(landing)
            if m:
                arxiv_ids.add(m.group(1))
        if pdf_url:
            if "arxiv.org" in pdf_url.lower():
                m = ARXIV_ID_RE.search(pdf_url)
                if m:
                    arxiv_ids.add(m.group(1))
            candidates.append(
                {
                    "url": pdf_url,
                    "source": "openalex",
                    "kind": "pdf",
                    "version": normalize_version(loc.get("version")),
                    "license": loc.get("license"),
                    "landing_page_url": landing,
                }
            )
        elif is_oa and landing:
            candidates.append(
                {
                    "url": landing,
                    "source": "openalex",
                    "kind": "oa_landing",
                    "version": normalize_version(loc.get("version")),
                    "license": loc.get("license"),
                    "landing_page_url": landing,
                }
            )


def query_openalex(
    explicit_doi: str | None,
    resolved_doi: str | None,
    title: str | None,
    paper: dict[str, Any],
    meta_state: dict[str, int],
    candidates: list[dict[str, Any]],
    arxiv_ids: set[str],
    errors: dict[str, str],
) -> None:
    try:
        work: dict[str, Any] | None = None
        if explicit_doi:
            doi_url = urllib.parse.quote(f"https://doi.org/{explicit_doi}", safe="")
            url = f"https://api.openalex.org/works/{doi_url}"
            try:
                work = http_get_json(url)
            except urllib.error.HTTPError as exc:
                if exc.code != 404 or not title:
                    raise
        if work is None and title:
            q = urllib.parse.urlencode({"search": title, "per-page": "10"})
            url = f"https://api.openalex.org/works?{q}"
            data = http_get_json(url)
            results = data.get("results") or []
            ranked: list[tuple[float, int, dict[str, Any]]] = []
            for cand in results:
                score = title_similarity(title, cand.get("title"))
                if score >= 0.85:
                    cites = int(cand.get("cited_by_count") or 0)
                    ranked.append((round(score, 2), cites, cand))
            if ranked:
                ranked.sort(key=lambda x: (x[0], x[1]), reverse=True)
                work = ranked[0][2]
        if work is None and resolved_doi:
            doi_url = urllib.parse.quote(f"https://doi.org/{resolved_doi}", safe="")
            url = f"https://api.openalex.org/works/{doi_url}"
            try:
                work = http_get_json(url)
            except urllib.error.HTTPError as exc:
                if exc.code != 404:
                    raise

        if work:
            collect_openalex_work(work, paper, meta_state, explicit_doi, candidates, arxiv_ids)
    except Exception as exc:
        errors["openalex"] = format_error(exc)


def query_semantic_scholar(
    explicit_doi: str | None,
    resolved_doi: str | None,
    title: str | None,
    paper: dict[str, Any],
    candidates: list[dict[str, Any]],
    arxiv_ids: set[str],
    errors: dict[str, str],
) -> None:
    fields = "title,year,authors,externalIds,openAccessPdf,isOpenAccess,url,citationCount"
    try:
        item: dict[str, Any] | None = None
        target_doi = explicit_doi or resolved_doi
        if target_doi:
            url = (
                f"https://api.semanticscholar.org/graph/v1/paper/"
                f"DOI:{urllib.parse.quote(target_doi, safe='')}?fields={fields}"
            )
            try:
                item = http_get_json(url)
            except urllib.error.HTTPError as exc:
                if exc.code != 404 or not title:
                    raise
        if item is None and title:
            q = urllib.parse.urlencode({"query": title, "limit": "5", "fields": fields})
            url = f"https://api.semanticscholar.org/graph/v1/paper/search?{q}"
            data = http_get_json(url)
            results = data.get("data") or []
            ranked: list[tuple[float, int, dict[str, Any]]] = []
            for cand in results:
                score = title_similarity(title, cand.get("title"))
                if score >= 0.85:
                    cites = int(cand.get("citationCount") or 0)
                    ranked.append((round(score, 2), cites, cand))
            if ranked:
                ranked.sort(key=lambda x: (x[0], x[1]), reverse=True)
                item = ranked[0][2]

        if not item:
            return

        ext = item.get("externalIds") or {}
        authors = item.get("authors") or []
        first_author = None
        if authors and isinstance(authors[0], dict) and authors[0].get("name"):
            first_author = authors[0]["name"].split()[-1]

        update_paper_meta(
            paper,
            {
                "doi": clean_doi(ext.get("DOI")),
                "title": item.get("title"),
                "year": item.get("year"),
                "first_author": first_author,
            },
            allow_replace=False,
        )

        arxiv_id = ext.get("ArXiv")
        if arxiv_id:
            arxiv_ids.add(str(arxiv_id).strip())

        oa_pdf = item.get("openAccessPdf") or {}
        pdf_url = oa_pdf.get("url")
        if pdf_url:
            status = (oa_pdf.get("status") or "").lower()
            version = "published" if status in {"gold", "hybrid", "bronze"} else "unknown"
            candidates.append(
                {
                    "url": pdf_url,
                    "source": "semantic_scholar",
                    "kind": "pdf",
                    "version": version,
                    "license": oa_pdf.get("license"),
                    "landing_page_url": item.get("url"),
                }
            )
    except Exception as exc:
        errors["semantic_scholar"] = format_error(exc)


def query_arxiv(
    title: str | None,
    arxiv_ids: set[str],
    paper: dict[str, Any],
    candidates: list[dict[str, Any]],
    errors: dict[str, str],
) -> None:
    ns = {"atom": "http://www.w3.org/2005/Atom"}
    try:
        for aid in sorted(arxiv_ids):
            clean_id = re.sub(r"v\d+$", "", aid)
            candidates.append(
                {
                    "url": f"https://arxiv.org/pdf/{clean_id}.pdf",
                    "source": "arxiv",
                    "kind": "pdf",
                    "version": "submitted",
                    "license": None,
                    "landing_page_url": f"https://arxiv.org/abs/{clean_id}",
                }
            )

        if not title:
            return

        clean_query_title = re.sub(r'["\\]', " ", title).strip()
        q = urllib.parse.urlencode(
            {
                "search_query": f'ti:"{clean_query_title}"',
                "start": "0",
                "max_results": "5",
            }
        )
        url = f"https://export.arxiv.org/api/query?{q}"
        raw = http_get(url, accept="application/atom+xml")
        root = ET.fromstring(raw)

        expected_author = normalize_text(paper.get("first_author") or "")

        for entry in root.findall("atom:entry", ns):
            entry_title = (entry.findtext("atom:title", default="", namespaces=ns) or "").strip()
            entry_title = " ".join(entry_title.split())
            if title_similarity(title, entry_title) < 0.85:
                continue

            entry_authors = [
                normalize_text(el.text or "")
                for el in entry.findall("atom:author/atom:name", ns)
                if el.text
            ]
            if expected_author and entry_authors:
                if not any(expected_author in a for a in entry_authors):
                    continue

            entry_id = (entry.findtext("atom:id", default="", namespaces=ns) or "").strip()
            pdf_url = None
            for link in entry.findall("atom:link", ns):
                if link.attrib.get("title") == "pdf" or link.attrib.get("type") == "application/pdf":
                    pdf_url = link.attrib.get("href")
                    break
            if not pdf_url and entry_id:
                m = ARXIV_ID_RE.search(entry_id)
                if m:
                    clean_id = re.sub(r"v\d+$", "", m.group(1))
                    pdf_url = f"https://arxiv.org/pdf/{clean_id}.pdf"
            if pdf_url:
                pdf_url = canonical_arxiv_pdf(pdf_url)
                clean_abs = (
                    re.sub(r"v\d+$", "", entry_id.replace("http://", "https://", 1))
                    if entry_id
                    else None
                )
                candidates.append(
                    {
                        "url": pdf_url,
                        "source": "arxiv",
                        "kind": "pdf",
                        "version": "submitted",
                        "license": None,
                        "landing_page_url": clean_abs,
                    }
                )
            if not paper.get("title") and entry_title:
                paper["title"] = entry_title
            if not paper.get("year"):
                published = entry.findtext("atom:published", default="", namespaces=ns) or ""
                if len(published) >= 4 and published[:4].isdigit():
                    paper["year"] = int(published[:4])
            if not paper.get("first_author"):
                author_el = entry.find("atom:author/atom:name", ns)
                if author_el is not None and author_el.text:
                    paper["first_author"] = author_el.text.strip().split()[-1]
    except Exception as exc:
        errors["arxiv"] = format_error(exc)


def query_europe_pmc(
    doi: str | None,
    title: str | None,
    paper: dict[str, Any],
    candidates: list[dict[str, Any]],
    errors: dict[str, str],
) -> None:
    try:
        if doi:
            query_str = f'DOI:"{doi}"'
        elif title:
            safe_title = re.sub(r'["\\]', " ", title).strip()
            query_str = f'TITLE:"{safe_title}"'
        else:
            return

        q = urllib.parse.urlencode(
            {
                "query": query_str,
                "format": "json",
                "resultType": "core",
                "pageSize": "3",
            }
        )
        url = f"https://www.ebi.ac.uk/europepmc/webservices/rest/search?{q}"
        data = http_get_json(url)
        results = (data.get("resultList") or {}).get("result") or []

        matched = None
        for res in results:
            res_doi = clean_doi(res.get("doi"))
            if doi and res_doi and res_doi.lower() == doi.lower():
                matched = res
                break
            if title and title_similarity(title, res.get("title")) >= 0.85:
                matched = res
                break

        if not matched:
            return

        year = None
        if matched.get("pubYear"):
            try:
                year = int(matched["pubYear"])
            except ValueError:
                pass
        update_paper_meta(
            paper,
            {
                "doi": clean_doi(matched.get("doi")),
                "title": matched.get("title"),
                "year": year,
                "first_author": None,
            },
            allow_replace=False,
        )

        is_oa = str(matched.get("isOpenAccess") or "").upper() == "Y"
        pmcid = matched.get("pmcid")
        landing = f"https://europepmc.org/article/PMC/{pmcid}" if pmcid else None

        ft_list = (matched.get("fullTextUrlList") or {}).get("fullTextUrl") or []
        for ft in ft_list:
            if not isinstance(ft, dict):
                continue
            ft_url = ft.get("url")
            style = (ft.get("documentStyle") or "").lower()
            avail = (ft.get("availabilityCode") or "").upper()
            if not ft_url:
                continue
            if style == "pdf" and (avail in {"OA", "F"} or is_oa):
                candidates.append(
                    {
                        "url": ft_url,
                        "source": "europe_pmc",
                        "kind": "pdf",
                        "version": "published",
                        "license": None,
                        "landing_page_url": landing,
                    }
                )

        if pmcid and is_oa:
            candidates.append(
                {
                    "url": f"https://europepmc.org/backend/ptpmcrender.fcgi?accid={pmcid}&blobtype=pdf",
                    "source": "europe_pmc",
                    "kind": "pdf",
                    "version": "published",
                    "license": None,
                    "landing_page_url": landing,
                }
            )
    except Exception as exc:
        errors["europe_pmc"] = format_error(exc)


def deduplicate_and_sort(candidates: list[dict[str, Any]]) -> list[dict[str, Any]]:
    by_url: dict[str, dict[str, Any]] = {}
    for cand in candidates:
        url = (cand.get("url") or "").strip()
        if not url or not url.lower().startswith(("http://", "https://")):
            continue
        norm_url = canonical_arxiv_pdf(url)
        cand = dict(cand)
        cand["url"] = norm_url

        key = norm_url.rstrip("/")
        if key not in by_url:
            by_url[key] = cand
        else:
            existing = by_url[key]
            if cand.get("kind") == "pdf" and existing.get("kind") != "pdf":
                existing["kind"] = "pdf"
            if VERSION_RANK.get(cand.get("version", "unknown"), 3) < VERSION_RANK.get(
                existing.get("version", "unknown"), 3
            ):
                existing["version"] = cand["version"]
            if not existing.get("license") and cand.get("license"):
                existing["license"] = cand["license"]
            if not existing.get("landing_page_url") and cand.get("landing_page_url"):
                existing["landing_page_url"] = cand["landing_page_url"]
            if cand["source"] not in existing["source"].split(","):
                existing["source"] = f"{existing['source']},{cand['source']}"

    def sort_key(c: dict[str, Any]) -> tuple[int, int, int, str]:
        kind_rank = 0 if c.get("kind") == "pdf" else 1
        v_rank = VERSION_RANK.get(c.get("version", "unknown"), 3)
        url_low = c["url"].lower()
        looks_like_pdf = (
            0
            if (
                url_low.endswith(".pdf")
                or "/pdf/" in url_low
                or "blobtype=pdf" in url_low
                or "type=pdf" in url_low
            )
            else 1
        )
        return (kind_rank, v_rank, looks_like_pdf, c["url"])

    return sorted(by_url.values(), key=sort_key)


def main(argv: list[str] | None = None) -> int:
    if isinstance(sys.stdout, io.TextIOWrapper):
        sys.stdout.reconfigure(encoding="utf-8")

    parser = argparse.ArgumentParser(
        description="Find open-access PDF candidate URLs for an academic paper."
    )
    parser.add_argument(
        "identifier",
        nargs="?",
        help="DOI (e.g. 10.1038/nature14539) or paper title.",
    )
    parser.add_argument("--doi", help="Explicit DOI.")
    parser.add_argument("--title", help="Explicit paper title.")
    args = parser.parse_args(argv)

    explicit_doi = clean_doi(args.doi)
    title = args.title.strip() if args.title else None

    if args.identifier:
        maybe_doi = clean_doi(args.identifier)
        if maybe_doi and not explicit_doi:
            explicit_doi = maybe_doi
        elif not title:
            title = args.identifier.strip()

    if not explicit_doi and not title:
        parser.error("Provide a DOI or --title.")

    paper: dict[str, Any] = {
        "doi": explicit_doi,
        "title": title,
        "year": None,
        "first_author": None,
    }
    meta_state = {"citations": -1}
    candidates: list[dict[str, Any]] = []
    errors: dict[str, str] = {}
    arxiv_ids: set[str] = set()

    # 1. Crossref (DOI metadata / title-to-DOI resolution + link entries)
    query_crossref(explicit_doi, title, paper, meta_state, candidates, errors)

    # 2. OpenAlex (best_oa_location, oa_locations, primary_location)
    query_openalex(
        explicit_doi,
        paper.get("doi"),
        paper.get("title") or title,
        paper,
        meta_state,
        candidates,
        arxiv_ids,
        errors,
    )

    # 3. Semantic Scholar Graph API (openAccessPdf, external ArXiv ID)
    query_semantic_scholar(
        explicit_doi,
        paper.get("doi"),
        paper.get("title") or title,
        paper,
        candidates,
        arxiv_ids,
        errors,
    )

    # 4. arXiv (direct IDs discovered above + title search)
    query_arxiv(paper.get("title") or title, arxiv_ids, paper, candidates, errors)

    # 5. Europe PMC
    query_europe_pmc(paper.get("doi"), paper.get("title") or title, paper, candidates, errors)

    output = {
        "query": {"doi": explicit_doi, "title": title},
        "paper": paper,
        "candidates": deduplicate_and_sort(candidates),
        "errors": errors,
    }
    json.dump(output, sys.stdout, indent=2, ensure_ascii=False)
    sys.stdout.write("\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

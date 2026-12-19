"""Session-stateful ADK function tools for CiteShield (Track 3: Read Everything).

Provides:
  1. ingest_url           - PDF (page-level), Google Sheets/Docs, CSV, XLSX, JSON, HTML, YouTube
  2. ingest_pasted_data   - Direct pasted memos, CSV tables, Slack threads, transcripts
  3. load_demo_case       - Built-in sample conflict packs for instant testing
  4. list_sources         - Source inventory with IDs, types, row/page counts
  5. search_evidence      - Ranked verbatim snippet retrieval with exact [S# · p./Row] citations
  6. compute_table_stats  - Exact Python math (sum/avg/min/max/median/count/group_by) on sheet rows
  7. scan_numeric_contradictions - Cross-source currency/percent/date/metric conflict detector
  8. verify_citations     - Anti-hallucination verbatim quote verifier + Evidence Coverage Score
"""

import json
import math
import re
import statistics
import urllib.error
from typing import Any

from google.adk.tools.tool_context import ToolContext

from .demo_data import DEMO_CASES
from .parsers import (
    fetch_url_bytes,
    fetch_youtube_metadata,
    is_youtube_url,
    parse_csv_text,
    parse_html_bytes,
    parse_json_text,
    parse_pdf_bytes,
    parse_plain_text,
    parse_xlsx_bytes,
    rewrite_google_export_url,
)

STATE_KEY = "cite_shield_sources"
STOPWORDS = {
    "the", "and", "for", "that", "with", "this", "from", "are", "was", "were",
    "have", "has", "had", "not", "but", "all", "can", "will", "what", "when",
    "where", "which", "who", "how", "why", "into", "about", "our", "your",
    "their", "there", "been", "being", "also", "more", "than", "then", "them",
    "they", "only", "over", "each", "both", "any", "does", "did", "show", "give",
    "tell", "find", "list", "check", "across", "between", "every", "pdf", "doc",
}


def _get_store(tool_context: ToolContext) -> dict[str, dict[str, Any]]:
    store = tool_context.state.get(STATE_KEY)
    if not isinstance(store, dict):
        store = {}
        tool_context.state[STATE_KEY] = store
    return store


def _next_source_id(store: dict[str, dict[str, Any]]) -> str:
    idx = 1
    while f"S{idx}" in store:
        idx += 1
    return f"S{idx}"


def _tokenize(text: str) -> list[str]:
    return [t for t in re.findall(r"[a-zA-Z0-9_₹$%]+", text.lower()) if len(t) > 1 and t not in STOPWORDS]


def _normalize_for_match(text: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9₹$%.]+", " ", text.lower())).strip()


def _parse_number(raw: str) -> float | None:
    if raw is None:
        return None
    s = str(raw).strip()
    if not s:
        return None
    # Strip currency symbols, commas, percent sign, common unit suffixes
    s = re.sub(r"[₹$€£,\s]", "", s)
    s = s.replace("%", "")
    # Handle leading/trailing text like "18.5 Lakhs"
    match = re.search(r"-?\d+(?:\.\d+)?", s)
    if not match:
        return None
    try:
        return float(match.group(0))
    except ValueError:
        return None


def _register_source(
    tool_context: ToolContext,
    *,
    label: str,
    url: str,
    parsed: dict[str, Any],
) -> dict[str, Any]:
    store = _get_store(tool_context)
    # Reuse existing ID if exact same URL already ingested
    existing_id = None
    if url and not url.startswith("paste://"):
        for sid, src in store.items():
            if src.get("url") == url:
                existing_id = sid
                break
    sid = existing_id or _next_source_id(store)

    chunks = parsed.get("chunks", [])
    word_count = sum(len(c["text"].split()) for c in chunks)
    record = {
        "id": sid,
        "label": label or parsed.get("title") or url or f"Source {sid}",
        "kind": parsed.get("kind", "document"),
        "url": url,
        "chunks": chunks,
        "table_rows": parsed.get("table_rows", []),
        "table_columns": parsed.get("table_columns", []),
        "word_count": word_count,
        "truncated": bool(parsed.get("truncated", False)),
    }
    store[sid] = record
    # Reassign so ADK state delta tracker persists updates cleanly.
    tool_context.state[STATE_KEY] = store

    preview = [
        {"citation": f"[{sid} · {c['locator']}]", "snippet": c["text"][:320]}
        for c in chunks[:5]
    ]
    return {
        "status": "ok",
        "source_id": sid,
        "label": record["label"],
        "kind": record["kind"],
        "url": url,
        "chunk_count": len(chunks),
        "word_count": word_count,
        "table_columns": record["table_columns"],
        "table_row_count": len(record["table_rows"]),
        "truncated": record["truncated"],
        "preview": preview,
    }


def ingest_url(url: str, source_label: str, tool_context: ToolContext) -> dict:
    """Downloads and indexes a public URL with exact page, row, or section locators.

    Supports PDFs (page numbers), Google Sheets (CSV export with row numbers),
    Google Docs (text export with paragraphs), CSV/TSV/XLSX/JSON files, GitHub
    raw/blob files, and HTML web pages.

    Args:
        url: The public http:// or https:// URL to ingest.
        source_label: Short friendly name for citations (pass empty string "" to auto-name).

    Returns:
        Structured metadata, column names if spreadsheet, and a preview of indexed chunks.
    """
    cleaned = url.strip()
    if not cleaned:
        return {"status": "error", "error": "Empty URL provided."}

    if is_youtube_url(cleaned):
        try:
            meta = fetch_youtube_metadata(cleaned)
            title = meta.get("title", "YouTube Video")
            author = meta.get("author_name", "Unknown channel")
            note = (
                f"YouTube video detected: '{title}' by {author}. "
                "Direct transcript parsing is not bundled in this lightweight container. "
                "Call the url_context_reader agent tool on this URL to extract available web context, "
                "or ask the user to paste the transcript using ingest_pasted_data for timestamped citations."
            )
            return {
                "status": "youtube_detected",
                "title": title,
                "author": author,
                "url": cleaned,
                "note": note,
            }
        except Exception as exc:  # noqa: BLE001
            return {
                "status": "youtube_detected",
                "url": cleaned,
                "note": (
                    f"Could not read YouTube metadata ({exc}). "
                    "Try calling url_context_reader or ask the user to paste the transcript."
                ),
            }

    try:
        fetch_url, hint_kind = rewrite_google_export_url(cleaned)
        data, content_type, final_url = fetch_url_bytes(fetch_url)
    except urllib.error.HTTPError as exc:
        return {
            "status": "error",
            "url": cleaned,
            "error": (
                f"HTTP {exc.code} fetching URL. If it is private/authenticated or blocks bots, "
                "try url_context_reader or ask the user to upload/paste the file."
            ),
        }
    except Exception as exc:  # noqa: BLE001
        return {
            "status": "error",
            "url": cleaned,
            "error": f"Failed to fetch URL: {exc}",
        }

    lower_url = final_url.lower().split("?")[0]
    try:
        if "application/pdf" in content_type or lower_url.endswith(".pdf") or data[:5] == b"%PDF-":
            parsed = parse_pdf_bytes(data)
        elif (
            "spreadsheetml.sheet" in content_type
            or lower_url.endswith(".xlsx")
            or data[:2] == b"PK" and lower_url.endswith((".xlsx", ".xlsm"))
        ):
            parsed = parse_xlsx_bytes(data)
        elif hint_kind == "google_sheet" or "text/csv" in content_type or lower_url.endswith(".csv"):
            parsed = parse_csv_text(data.decode("utf-8", errors="replace"), delimiter=",")
        elif "tab-separated" in content_type or lower_url.endswith(".tsv"):
            parsed = parse_csv_text(data.decode("utf-8", errors="replace"), delimiter="\t")
        elif "application/json" in content_type or lower_url.endswith(".json"):
            parsed = parse_json_text(data.decode("utf-8", errors="replace"))
        elif "html" in content_type or data[:15].lstrip().lower().startswith((b"<!doctype", b"<html")):
            parsed = parse_html_bytes(data)
        else:
            parsed = parse_plain_text(
                data.decode("utf-8", errors="replace"),
                kind="google_doc" if hint_kind == "google_doc" else "document",
            )
    except Exception as exc:  # noqa: BLE001
        return {
            "status": "error",
            "url": cleaned,
            "error": f"Downloaded {len(data)} bytes ({content_type}), but parsing failed: {exc}",
        }

    if not parsed.get("chunks"):
        return {
            "status": "warning",
            "url": cleaned,
            "error": (
                "No readable text was extracted (this can happen with scanned image PDFs or JS-only SPAs). "
                "Try calling url_context_reader for web pages, or upload the PDF directly in chat."
            ),
        }

    label = source_label.strip() or parsed.get("title") or cleaned.split("/")[-1].split("?")[0] or cleaned
    return _register_source(tool_context, label=label, url=cleaned, parsed=parsed)


def ingest_pasted_data(
    title: str,
    content: str,
    format_hint: str,
    tool_context: ToolContext,
) -> dict:
    """Indexes raw pasted text, CSV/TSV tables, JSON, Markdown, memos, or transcripts.

    Args:
        title: Human-readable title for citations (e.g., 'Q4 Budget CSV' or 'CISO Email').
        content: The raw pasted content.
        format_hint: One of 'auto', 'csv', 'tsv', 'json', or 'text'.

    Returns:
        Structured metadata and preview of indexed chunks with exact locators.
    """
    text = content.strip()
    if not text:
        return {"status": "error", "error": "No content provided."}

    hint = (format_hint or "auto").lower().strip()
    try:
        if hint == "json" or (hint == "auto" and text[0] in "[{"):
            try:
                parsed = parse_json_text(text)
            except json.JSONDecodeError:
                parsed = parse_plain_text(text)
        elif hint == "tsv":
            parsed = parse_csv_text(text, delimiter="\t")
        elif hint == "csv":
            parsed = parse_csv_text(text, delimiter=",")
        elif hint == "auto":
            first_lines = text.splitlines()[:3]
            looks_csv = (
                len(first_lines) >= 2
                and all("," in ln for ln in first_lines)
                and len(first_lines[0].split(",")) >= 3
            )
            parsed = parse_csv_text(text) if looks_csv else parse_plain_text(text)
        else:
            parsed = parse_plain_text(text)
    except Exception as exc:  # noqa: BLE001
        return {"status": "error", "error": f"Failed to parse pasted data: {exc}"}

    slug = re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-") or "pasted"
    return _register_source(tool_context, label=title.strip() or "Pasted Source", url=f"paste://{slug}", parsed=parsed)


def load_demo_case(case_name: str, tool_context: ToolContext) -> dict:
    """Loads a built-in realistic sample conflict pack (clearly labeled as sample data).

    Args:
        case_name: Either 'release_readiness' (UPI AutoPay v3 Launch PRD + QA Sheet + CISO Memo)
                   or 'vendor_audit' (Cloud AI Vendor RFP PDF + Cost Sheet + Legal Redline).

    Returns:
        Details of the loaded sample sources and a suggested executive question to answer.
    """
    key = (case_name or "").strip().lower()
    if key not in DEMO_CASES:
        return {
            "status": "error",
            "error": f"Unknown demo case {case_name!r}. Available: {list(DEMO_CASES.keys())}",
        }

    # Reset sources cleanly for the sample pack so IDs stay crisp (S1, S2, S3)
    tool_context.state[STATE_KEY] = {}
    case = DEMO_CASES[key]
    loaded: list[dict[str, Any]] = []
    for src in case["sources"]:
        if src["format"] == "csv":
            parsed = parse_csv_text(src["content"], delimiter=",")
        else:
            parsed = {
                "kind": src["kind"],
                "title": src["label"],
                "chunks": src["pages"],
                "truncated": False,
                "table_rows": [],
                "table_columns": [],
            }
        loaded.append(_register_source(tool_context, label=src["label"], url=src["url"], parsed=parsed))

    return {
        "status": "ok",
        "demo_title": case["title"],
        "is_sample_data": True,
        "suggested_question": case["suggested_question"],
        "sources_loaded": loaded,
    }


def list_sources(tool_context: ToolContext) -> dict:
    """Lists all currently indexed sources in this session with IDs, types, and columns.

    Returns:
        Summary list of ingested sources and total evidence footprint.
    """
    store = _get_store(tool_context)
    items = []
    for sid, src in store.items():
        items.append(
            {
                "source_id": sid,
                "label": src["label"],
                "kind": src["kind"],
                "url": src["url"],
                "chunks": len(src["chunks"]),
                "word_count": src["word_count"],
                "table_columns": src["table_columns"],
                "table_row_count": len(src["table_rows"]),
            }
        )
    return {"status": "ok", "source_count": len(items), "sources": items}


def search_evidence(query: str, source_id: str, tool_context: ToolContext) -> dict:
    """Searches indexed sources and returns the top verbatim snippets with exact citations.

    Args:
        query: Search terms, entity name, metric, or topic.
        source_id: Optional source ID (e.g. 'S1') to restrict search, or "" for all sources.

    Returns:
        Top ranked verbatim excerpts with '[S# · locator]' citations ready to quote.
    """
    store = _get_store(tool_context)
    if not store:
        return {"status": "empty", "error": "No sources indexed yet. Call ingest_url, ingest_pasted_data, or load_demo_case first."}

    tokens = _tokenize(query)
    q_lower = query.lower().strip()
    targets = [source_id.strip().upper()] if source_id.strip() else list(store.keys())

    scored: list[tuple[float, dict[str, str]]] = []
    for sid in targets:
        src = store.get(sid)
        if not src:
            continue
        for chunk in src["chunks"]:
            txt = chunk["text"]
            low = txt.lower()
            score = 0.0
            if q_lower and q_lower in low:
                score += 6.0
            for tok in tokens:
                hits = low.count(tok)
                if hits:
                    score += 1.0 + math.log1p(hits)
            if not tokens and not q_lower:
                score = 1.0
            if score > 0:
                scored.append(
                    (
                        score,
                        {
                            "citation": f"[{sid} · {chunk['locator']}]",
                            "source_label": src["label"],
                            "score": round(score, 2),
                            "verbatim_text": txt[:1400],
                        },
                    )
                )

    scored.sort(key=lambda pair: pair[0], reverse=True)
    # If query didn't match keywords, return leading overview chunks so agent still inspects content
    if not scored:
        fallback = []
        for sid in targets:
            src = store.get(sid)
            if src:
                for chunk in src["chunks"][:3]:
                    fallback.append(
                        {
                            "citation": f"[{sid} · {chunk['locator']}]",
                            "source_label": src["label"],
                            "score": 0.0,
                            "verbatim_text": chunk["text"][:1000],
                        }
                    )
        return {
            "status": "no_exact_keyword_match",
            "query": query,
            "matches": fallback[:10],
            "note": "No exact keyword hit; showing leading excerpts from indexed sources.",
        }

    return {
        "status": "ok",
        "query": query,
        "total_matches": len(scored),
        "matches": [item for _, item in scored[:12]],
    }


def compute_table_stats(
    source_id: str,
    column: str,
    operation: str,
    group_by: str,
    filter_column: str,
    filter_value: str,
    tool_context: ToolContext,
) -> dict:
    """Runs exact Python arithmetic on an indexed spreadsheet/CSV/XLSX/JSON table.

    Use this instead of mental math whenever totaling budgets, averaging metrics,
    counting rows, or grouping values. Every result includes exact row citations.

    Args:
        source_id: The spreadsheet source ID (e.g. 'S2').
        column: Numeric column name to aggregate.
        operation: 'summary', 'sum', 'avg', 'min', 'max', 'median', or 'count'.
        group_by: Optional column name to group results by, or "".
        filter_column: Optional column name to filter rows before aggregating, or "".
        filter_value: Case-insensitive substring value to match in filter_column, or "".

    Returns:
        Exact computed numbers and the exact '[S# · Row N]' citations included.
    """
    store = _get_store(tool_context)
    sid = source_id.strip().upper()
    src = store.get(sid)
    if not src:
        return {"status": "error", "error": f"Source {sid!r} not found. Available: {list(store.keys())}"}

    rows: list[dict[str, str]] = src.get("table_rows", [])
    cols: list[str] = src.get("table_columns", [])
    if not rows:
        return {"status": "error", "error": f"Source {sid} ({src['label']}) has no structured table rows."}

    # Case-insensitive column resolver
    def resolve_col(name: str) -> str | None:
        if not name.strip():
            return None
        target = name.strip().lower()
        for c in cols:
            if c.lower() == target:
                return c
        for c in cols:
            if target in c.lower():
                return c
        return None

    target_col = resolve_col(column)
    if not target_col:
        return {"status": "error", "error": f"Column {column!r} not found. Available columns: {cols}"}

    f_col = resolve_col(filter_column) if filter_column.strip() else None
    g_col = resolve_col(group_by) if group_by.strip() else None

    filtered = []
    for r in rows:
        if f_col and filter_value.strip():
            if filter_value.strip().lower() not in str(r.get(f_col, "")).lower():
                continue
        filtered.append(r)

    def summarize(group_rows: list[dict[str, str]]) -> dict[str, Any]:
        vals: list[float] = []
        citations: list[str] = []
        skipped = 0
        for r in group_rows:
            v = _parse_number(r.get(target_col, ""))
            if v is None:
                skipped += 1
            else:
                vals.append(v)
                citations.append(f"[{sid} · {r.get('_locator', 'Row ?')}]")
        if not vals:
            return {"count_rows": len(group_rows), "count_numeric": 0, "skipped_non_numeric": skipped}
        op = (operation or "summary").lower().strip()
        base = {
            "count_rows": len(group_rows),
            "count_numeric": len(vals),
            "skipped_non_numeric": skipped,
            "citations": citations[:30],
        }
        if op == "sum":
            base["sum"] = round(sum(vals), 4)
        elif op == "avg":
            base["avg"] = round(sum(vals) / len(vals), 4)
        elif op == "min":
            base["min"] = min(vals)
        elif op == "max":
            base["max"] = max(vals)
        elif op == "median":
            base["median"] = round(statistics.median(vals), 4)
        elif op == "count":
            base["count"] = len(vals)
        else:
            base.update(
                {
                    "sum": round(sum(vals), 4),
                    "avg": round(sum(vals) / len(vals), 4),
                    "min": min(vals),
                    "max": max(vals),
                    "median": round(statistics.median(vals), 4),
                }
            )
        return base

    if g_col:
        groups: dict[str, list[dict[str, str]]] = {}
        for r in filtered:
            k = str(r.get(g_col, "")).strip() or "(empty)"
            groups.setdefault(k, []).append(r)
        return {
            "status": "ok",
            "source_id": sid,
            "source_label": src["label"],
            "column": target_col,
            "group_by": g_col,
            "filter": f"{f_col} contains {filter_value!r}" if f_col else "none",
            "overall": summarize(filtered),
            "groups": {k: summarize(v) for k, v in groups.items()},
        }

    return {
        "status": "ok",
        "source_id": sid,
        "source_label": src["label"],
        "column": target_col,
        "filter": f"{f_col} contains {filter_value!r}" if f_col else "none",
        "result": summarize(filtered),
    }


def _extract_claims_with_numbers(text: str) -> list[dict[str, str]]:
    """Extracts sentences/rows containing currencies, percentages, dates, latencies, or versions."""
    patterns = [
        (
            "currency",
            r"(?:₹|INR|Rs\.?|\$|USD|EUR|€)\s*\d[\d,]*(?:\.\d+)?\s*(?:lakhs?|crores?|k|m|b|\/year)?"
            r"|(?:inr|usd|eur|cost|budget|price|fee|amount|cap)[a-z_]*\s*:\s*-?\d[\d,]*(?:\.\d+)?",
        ),
        ("percent", r"\b\d+(?:\.\d+)?\s*%"),
        ("latency", r"\b\d+(?:\.\d+)?\s*(?:ms|milliseconds?|seconds?|sec|minutes?|min|hours?|hr)\b"),
        (
            "date",
            r"\b(?:\d{1,2}\s+(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\s+\d{4}|(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\s+\d{1,2},?\s+\d{4}|q[1-4]\s+\d{4})\b",
        ),
        ("status_flag", r"\b(?:OPEN|P0|P1|BLOCKER|APPROVED|REJECTED|CERTIFIED|NOT\s+APPROVED|IN\s+PROGRESS|TYPE\s+I{1,2})\b"),
    ]
    found: list[dict[str, str]] = []
    # Split into compact sentences or row segments
    segments = re.split(r"(?<=[.!?])\s+|\n+", text)
    for seg in segments:
        s = seg.strip()
        if len(s) < 10:
            continue
        for kind, pat in patterns:
            matches = re.findall(pat, s, flags=re.IGNORECASE)
            if matches:
                found.append(
                    {
                        "type": kind,
                        "values": ", ".join(dict.fromkeys(m.strip() for m in matches[:4])),
                        "excerpt": s[:280],
                    }
                )
    return found


def scan_numeric_contradictions(topic_keywords: str, tool_context: ToolContext) -> dict:
    """Scans all indexed sources side-by-side for conflicting numbers, dates, SLAs, and statuses.

    Args:
        topic_keywords: Optional keywords to focus the scan (e.g. 'budget date SLA'), or "" for all.

    Returns:
        Structured evidence ledger grouped by fact type (currency, percent, latency, date, status_flag)
        across all ingested sources so contradictions stand out clearly.
    """
    store = _get_store(tool_context)
    if len(store) < 1:
        return {"status": "empty", "error": "No sources indexed yet."}

    kw_tokens = _tokenize(topic_keywords) if topic_keywords.strip() else []
    ledger: dict[str, list[dict[str, str]]] = {
        "currency": [],
        "percent": [],
        "latency": [],
        "date": [],
        "status_flag": [],
    }

    for sid, src in store.items():
        for chunk in src["chunks"]:
            claims = _extract_claims_with_numbers(chunk["text"])
            for c in claims:
                if kw_tokens:
                    low = c["excerpt"].lower()
                    if not any(tok in low for tok in kw_tokens):
                        continue
                bucket = ledger[c["type"]]
                if len(bucket) < 30:
                    bucket.append(
                        {
                            "citation": f"[{sid} · {chunk['locator']}]",
                            "source_label": src["label"],
                            "values": c["values"],
                            "excerpt": c["excerpt"],
                        }
                    )

    multi_source_categories = []
    for cat, entries in ledger.items():
        sids = {e["citation"].split("·")[0].strip(" [") for e in entries}
        distinct_vals = {e["values"].lower() for e in entries}
        if len(sids) >= 2 and len(distinct_vals) >= 2:
            multi_source_categories.append(cat)

    return {
        "status": "ok",
        "source_count": len(store),
        "potential_conflict_categories": multi_source_categories,
        "evidence_ledger": ledger,
        "tip": (
            "Cross-check every category in potential_conflict_categories AND run "
            "compute_table_stats on any spreadsheet budget/cost columns to catch summed vs headline mismatches."
        ),
    }


def verify_citations(claims_json: str, tool_context: ToolContext) -> dict:
    """Anti-hallucination verifier: checks quoted snippets against the actual indexed sources.

    Args:
        claims_json: A JSON array of objects, each containing:
            - 'source_id': e.g. 'S1'
            - 'quote': exact short quote or key phrase cited from the source
            - 'claim': brief summary of the claim being verified

    Returns:
        Per-claim verification status (VERIFIED / PARTIAL / UNVERIFIED), exact matching
        locator, and an overall Evidence Coverage Score percentage.
    """
    store = _get_store(tool_context)
    if not store:
        return {"status": "error", "error": "No sources indexed yet."}

    try:
        claims = json.loads(claims_json)
        if not isinstance(claims, list):
            return {"status": "error", "error": "claims_json must be a JSON array of objects."}
    except json.JSONDecodeError as exc:
        return {"status": "error", "error": f"Invalid JSON: {exc}"}

    results = []
    verified_count = 0
    partial_count = 0

    for item in claims[:25]:
        if not isinstance(item, dict):
            continue
        sid = str(item.get("source_id", "")).strip().upper()
        quote = str(item.get("quote", "")).strip()
        claim = str(item.get("claim", "")).strip()
        src = store.get(sid)
        if not src or not quote:
            results.append(
                {
                    "source_id": sid,
                    "claim": claim,
                    "status": "UNVERIFIED",
                    "reason": "Missing source_id or quote",
                }
            )
            continue

        norm_q = _normalize_for_match(quote)
        q_tokens = set(_tokenize(quote))
        best_status = "UNVERIFIED"
        best_loc = ""
        best_ratio = 0.0

        for chunk in src["chunks"]:
            norm_chunk = _normalize_for_match(chunk["text"])
            if norm_q and norm_q in norm_chunk:
                best_status = "VERIFIED"
                best_loc = f"[{sid} · {chunk['locator']}]"
                best_ratio = 1.0
                break
            if q_tokens:
                c_tokens = set(_tokenize(chunk["text"]))
                overlap = len(q_tokens & c_tokens) / len(q_tokens)
                if overlap > best_ratio:
                    best_ratio = overlap
                    best_loc = f"[{sid} · {chunk['locator']}]"
                    if overlap >= 0.72:
                        best_status = "PARTIAL"

        if best_status == "VERIFIED":
            verified_count += 1
        elif best_status == "PARTIAL":
            partial_count += 1

        results.append(
            {
                "source_id": sid,
                "claim": claim,
                "status": best_status,
                "match_score": round(best_ratio * 100, 1),
                "matched_locator": best_loc,
            }
        )

    total = len(results)
    coverage = round(((verified_count + 0.5 * partial_count) / total) * 100, 1) if total else 0.0
    total_words = sum(s["word_count"] for s in store.values())
    est_manual_mins = max(5, round(total_words / 180) + 6 * len(store))
    return {
        "status": "ok",
        "evidence_coverage_pct": coverage,
        "verified": verified_count,
        "partial": partial_count,
        "unverified": total - verified_count - partial_count,
        "total_checked": total,
        "estimated_manual_review_mins": est_manual_mins,
        "details": results,
    }

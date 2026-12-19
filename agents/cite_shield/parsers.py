"""Pure-Python document, spreadsheet, PDF, and web parsers for CiteShield.

Every parser emits structured chunks with exact human-verifiable locators
(e.g., 'p.2', 'Sheet1 · Row 4', 'Section: SLA Terms', '¶3') so every answer
can cite back to the exact spot inside the source.
"""

from __future__ import annotations

import csv
import io
import ipaddress
import json
import re
import socket
import urllib.error
import urllib.parse
import urllib.request
from typing import Any

MAX_DOWNLOAD_BYTES = 15 * 1024 * 1024  # 15 MB cap to stay safe on 512 MiB Cloud Run
MAX_CHUNKS_PER_SOURCE = 250
MAX_CHARS_PER_SOURCE = 80_000
USER_AGENT = "CiteShield-ADK/1.0 (Gemini4-Build-Day)"


def validate_public_url(url: str) -> str:
    """Validates URL scheme and blocks loopback/private network targets (SSRF guard)."""
    cleaned = url.strip()
    parsed = urllib.parse.urlparse(cleaned)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        raise ValueError(f"Unsupported URL: {url!r}. Only http:// and https:// URLs are allowed.")
    host = (parsed.hostname or "").lower()
    if host in ("localhost", "127.0.0.1", "0.0.0.0", "::1") or host.endswith(".local"):
        raise ValueError("Refusing to fetch loopback or local network address.")
    try:
        infos = socket.getaddrinfo(host, None)
        for info in infos:
            ip_str = info[4][0]
            ip = ipaddress.ip_address(ip_str)
            if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved or ip.is_multicast:
                raise ValueError(f"Refusing to fetch non-public IP address ({ip_str}).")
    except socket.gaierror:
        # Let urlopen report the exact DNS failure cleanly if unresolved.
        pass
    return cleaned


def rewrite_google_export_url(url: str) -> tuple[str, str]:
    """Rewrites Google Sheets/Docs share links into direct CSV/TXT export URLs.

    Returns (download_url, detected_kind).
    """
    # Google Sheets: https://docs.google.com/spreadsheets/d/<ID>/edit#gid=<GID>
    sheet_match = re.search(r"docs\.google\.com/spreadsheets/d/([a-zA-Z0-9_-]+)", url)
    if sheet_match:
        sheet_id = sheet_match.group(1)
        gid_match = re.search(r"[#&?]gid=([0-9]+)", url)
        gid = gid_match.group(1) if gid_match else "0"
        return (
            f"https://docs.google.com/spreadsheets/d/{sheet_id}/export?format=csv&gid={gid}",
            "google_sheet",
        )

    # Google Docs: https://docs.google.com/document/d/<ID>/edit
    doc_match = re.search(r"docs\.google\.com/document/d/([a-zA-Z0-9_-]+)", url)
    if doc_match:
        doc_id = doc_match.group(1)
        return (
            f"https://docs.google.com/document/d/{doc_id}/export?format=txt",
            "google_doc",
        )

    # GitHub blob -> raw
    gh_match = re.match(r"https://github\.com/([^/]+)/([^/]+)/blob/(.+)", url)
    if gh_match:
        owner, repo, rest = gh_match.groups()
        return f"https://raw.githubusercontent.com/{owner}/{repo}/{rest}", "raw_github"

    return url, "auto"


def is_youtube_url(url: str) -> bool:
    parsed = urllib.parse.urlparse(url)
    host = (parsed.hostname or "").lower()
    return host in ("youtube.com", "www.youtube.com", "m.youtube.com", "youtu.be")


def fetch_url_bytes(url: str, timeout: int = 20) -> tuple[bytes, str, str]:
    """Downloads up to MAX_DOWNLOAD_BYTES and returns (data, content_type, final_url)."""
    safe_url = validate_public_url(url)
    req = urllib.request.Request(
        safe_url,
        headers={
            "User-Agent": USER_AGENT,
            "Accept": "text/html,application/pdf,text/csv,text/plain,application/json,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet,*/*;q=0.8",
        },
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        content_type = (resp.headers.get("Content-Type") or "").lower()
        final_url = resp.geturl()
        chunks: list[bytes] = []
        total = 0
        while True:
            buf = resp.read(65536)
            if not buf:
                break
            total += len(buf)
            if total > MAX_DOWNLOAD_BYTES:
                raise ValueError(f"File exceeds {MAX_DOWNLOAD_BYTES // (1024 * 1024)} MB safety limit.")
            chunks.append(buf)
        return b"".join(chunks), content_type, final_url


def fetch_youtube_metadata(url: str) -> dict[str, Any]:
    """Fetches public YouTube video metadata via oEmbed (title, author)."""
    oembed_url = f"https://www.youtube.com/oembed?url={urllib.parse.quote(url, safe='')}&format=json"
    data, _, _ = fetch_url_bytes(oembed_url, timeout=10)
    return json.loads(data.decode("utf-8", errors="replace"))


def _trim_chunks(chunks: list[dict[str, str]]) -> tuple[list[dict[str, str]], bool]:
    trimmed: list[dict[str, str]] = []
    total_chars = 0
    truncated = False
    for chunk in chunks:
        if len(trimmed) >= MAX_CHUNKS_PER_SOURCE:
            truncated = True
            break
        text = chunk["text"].strip()
        if not text:
            continue
        remaining = MAX_CHARS_PER_SOURCE - total_chars
        if remaining <= 0:
            truncated = True
            break
        if len(text) > remaining:
            text = text[:remaining] + " ...[truncated]"
            truncated = True
        trimmed.append({"locator": chunk["locator"], "text": text})
        total_chars += len(text)
    return trimmed, truncated


def parse_pdf_bytes(data: bytes) -> dict[str, Any]:
    """Extracts page-by-page text from PDF bytes using pypdf."""
    from pypdf import PdfReader

    reader = PdfReader(io.BytesIO(data))
    chunks: list[dict[str, str]] = []
    for idx, page in enumerate(reader.pages, start=1):
        text = (page.extract_text() or "").strip()
        if text:
            text = re.sub(r"[ \t]+", " ", text)
            text = re.sub(r"\n{3,}", "\n\n", text)
            chunks.append({"locator": f"p.{idx}", "text": text})
    title = ""
    if reader.metadata and getattr(reader.metadata, "title", None):
        title = str(reader.metadata.title).strip()
    trimmed, truncated = _trim_chunks(chunks)
    return {
        "kind": "pdf",
        "title": title,
        "chunks": trimmed,
        "total_pages": len(reader.pages),
        "truncated": truncated,
        "table_rows": [],
        "table_columns": [],
    }


def parse_csv_text(text: str, delimiter: str | None = None) -> dict[str, Any]:
    """Parses CSV/TSV text into row-cited chunks and structured dicts for exact math."""
    sample = text[:4096]
    if delimiter is None:
        try:
            dialect = csv.Sniffer().sniff(sample, delimiters=",\t;|")
            delimiter = dialect.delimiter
        except csv.Error:
            delimiter = "\t" if "\t" in sample.splitlines()[0] else ","

    reader = csv.reader(io.StringIO(text.strip()), delimiter=delimiter)
    rows = [r for r in reader if any(cell.strip() for cell in r)]
    if not rows:
        return {
            "kind": "spreadsheet",
            "title": "",
            "chunks": [],
            "truncated": False,
            "table_rows": [],
            "table_columns": [],
        }

    headers = [h.strip() or f"col_{i+1}" for i, h in enumerate(rows[0])]
    chunks: list[dict[str, str]] = []
    table_rows: list[dict[str, str]] = []
    for row_idx, values in enumerate(rows[1:], start=2):  # Row 1 = header
        record: dict[str, str] = {}
        pairs: list[str] = []
        for i, col in enumerate(headers):
            val = values[i].strip() if i < len(values) else ""
            record[col] = val
            if val != "":
                pairs.append(f"{col}: {val}")
        record["_locator"] = f"Row {row_idx}"
        table_rows.append(record)
        chunks.append({"locator": f"Row {row_idx}", "text": " | ".join(pairs)})

    trimmed, truncated = _trim_chunks(chunks)
    return {
        "kind": "spreadsheet",
        "title": "",
        "chunks": trimmed,
        "truncated": truncated,
        "table_rows": table_rows[:2000],
        "table_columns": headers,
        "row_count": len(table_rows),
    }


def parse_xlsx_bytes(data: bytes) -> dict[str, Any]:
    """Parses Excel .xlsx files sheet-by-sheet with exact 'Sheet · Row N' locators."""
    from openpyxl import load_workbook

    wb = load_workbook(io.BytesIO(data), data_only=True, read_only=True)
    chunks: list[dict[str, str]] = []
    all_rows: list[dict[str, str]] = []
    columns: list[str] = []

    for sheet_name in wb.sheetnames:
        ws = wb[sheet_name]
        rows = list(ws.iter_rows(values_only=True))
        if not rows:
            continue
        header_row = [str(c).strip() if c is not None else f"col_{i+1}" for i, c in enumerate(rows[0])]
        if not columns:
            columns = ["_sheet"] + header_row
        for r_idx, row in enumerate(rows[1:], start=2):
            if not any(v is not None and str(v).strip() != "" for v in row):
                continue
            loc = f"{sheet_name} · Row {r_idx}"
            rec: dict[str, str] = {"_sheet": sheet_name, "_locator": loc}
            parts: list[str] = []
            for i, col in enumerate(header_row):
                val = "" if i >= len(row) or row[i] is None else str(row[i]).strip()
                rec[col] = val
                if val != "":
                    parts.append(f"{col}: {val}")
            all_rows.append(rec)
            chunks.append({"locator": loc, "text": " | ".join(parts)})
    wb.close()

    trimmed, truncated = _trim_chunks(chunks)
    return {
        "kind": "spreadsheet",
        "title": "",
        "chunks": trimmed,
        "truncated": truncated,
        "table_rows": all_rows[:2000],
        "table_columns": columns,
        "row_count": len(all_rows),
    }


def parse_html_bytes(data: bytes) -> dict[str, Any]:
    """Extracts clean headings, sections, paragraphs, and tables from HTML pages."""
    from bs4 import BeautifulSoup

    soup = BeautifulSoup(data, "html.parser")
    title = soup.title.get_text(strip=True) if soup.title else ""

    for tag in soup(["script", "style", "noscript", "svg", "nav", "footer", "header", "aside"]):
        tag.decompose()

    chunks: list[dict[str, str]] = []
    current_section = "Overview"
    buffer: list[str] = []

    def flush() -> None:
        if buffer:
            joined = "\n".join(buffer).strip()
            if len(joined) >= 20:
                chunks.append({"locator": f"Section: {current_section}", "text": joined})
            buffer.clear()

    main = soup.find("main") or soup.find("article") or soup.body or soup
    for el in main.find_all(["h1", "h2", "h3", "p", "li", "table"], recursive=True):
        if el.name in ("h1", "h2", "h3"):
            flush()
            heading = el.get_text(" ", strip=True)
            if heading:
                current_section = heading[:80]
        elif el.name == "table":
            # Avoid duplicating cells inside nested layouts
            if el.find_parent("table"):
                continue
            rows_txt: list[str] = []
            for tr in el.find_all("tr")[:40]:
                cells = [c.get_text(" ", strip=True) for c in tr.find_all(["th", "td"])]
                if any(cells):
                    rows_txt.append(" | ".join(cells))
            if rows_txt:
                buffer.append("[Table]\n" + "\n".join(rows_txt))
        else:
            if el.find_parent("table"):
                continue
            txt = el.get_text(" ", strip=True)
            if txt and len(txt) > 15:
                buffer.append(txt)
                if sum(len(x) for x in buffer) > 1400:
                    flush()
    flush()

    trimmed, truncated = _trim_chunks(chunks)
    return {
        "kind": "webpage",
        "title": title,
        "chunks": trimmed,
        "truncated": truncated,
        "table_rows": [],
        "table_columns": [],
    }


def parse_plain_text(text: str, kind: str = "document") -> dict[str, Any]:
    """Splits plain text or markdown into heading/paragraph-cited chunks."""
    cleaned = text.strip()
    if not cleaned:
        return {
            "kind": kind,
            "title": "",
            "chunks": [],
            "truncated": False,
            "table_rows": [],
            "table_columns": [],
        }

    # Try markdown headings first
    lines = cleaned.splitlines()
    chunks: list[dict[str, str]] = []
    current_heading = ""
    buf: list[str] = []
    para_idx = 0

    def flush_buf() -> None:
        nonlocal para_idx
        joined = "\n".join(buf).strip()
        if joined:
            para_idx += 1
            loc = f"{current_heading} · ¶{para_idx}" if current_heading else f"¶{para_idx}"
            chunks.append({"locator": loc, "text": joined})
        buf.clear()

    for line in lines:
        heading_match = re.match(r"^(#{1,3})\s+(.+)$", line.strip())
        if heading_match:
            flush_buf()
            current_heading = heading_match.group(2).strip()[:60]
        elif not line.strip():
            flush_buf()
        else:
            buf.append(line.rstrip())
            if sum(len(x) for x in buf) > 1200:
                flush_buf()
    flush_buf()

    trimmed, truncated = _trim_chunks(chunks)
    return {
        "kind": kind,
        "title": "",
        "chunks": trimmed,
        "truncated": truncated,
        "table_rows": [],
        "table_columns": [],
    }


def parse_json_text(text: str) -> dict[str, Any]:
    """Parses JSON objects or arrays into cited chunks (and table rows if list of dicts)."""
    obj = json.loads(text)
    if isinstance(obj, list) and obj and all(isinstance(x, dict) for x in obj):
        all_keys: list[str] = []
        for item in obj:
            for k in item.keys():
                if k not in all_keys:
                    all_keys.append(str(k))
        table_rows: list[dict[str, str]] = []
        chunks: list[dict[str, str]] = []
        for idx, item in enumerate(obj, start=1):
            rec = {k: str(item.get(k, "")) for k in all_keys}
            rec["_locator"] = f"Item {idx}"
            table_rows.append(rec)
            chunks.append({"locator": f"Item {idx}", "text": " | ".join(f"{k}: {rec[k]}" for k in all_keys if rec[k])})
        trimmed, truncated = _trim_chunks(chunks)
        return {
            "kind": "json_table",
            "title": "",
            "chunks": trimmed,
            "truncated": truncated,
            "table_rows": table_rows[:2000],
            "table_columns": all_keys,
            "row_count": len(table_rows),
        }

    pretty = json.dumps(obj, indent=2, ensure_ascii=False)
    return parse_plain_text(pretty, kind="json")

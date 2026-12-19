# CiteShield — Multi-Source Evidence & Contradiction Analyst

**Track 3: Read Everything** · **Gemini 4 Build Day (OSCode × Google for Developers)**  
Built on **Gemini 4 Hydrogen** + **Google ADK (`google-adk[a2a]==2.17.0`)** · Deployed on **Google Cloud Run (`asia-south1`)**

> **Most RAG demos summarize a document. CiteShield audits a stack of PDFs, Google Sheets, CSVs, and memos — does the exact math in Python, catches every cross-source contradiction, and verifies every quoted citation verbatim before answering.**

---

## Why Real Teams Actually Use It
Engineering, finance, legal, and compliance teams lose hours reconciling conflicting PDFs, cost spreadsheets, and memos before a launch or vendor sign-off. Standard chat-with-PDF tools miss arithmetic errors across rows, overlook conflicting claims across files, and fabricate citations.

**CiteShield fixes all three:**
1. **Exact Locators on Every Claim:** Every excerpt is indexed with human-verifiable coordinates (`[S1 · p.2]`, `[S2 · Row 4]`, `[S1 · Section: SLA]`, `[S3 · ¶1]`).
2. **Exact Python Spreadsheet Math (`compute_table_stats`):** Zero mental math hallucinations — real `sum`, `avg`, `min`, `max`, `median`, `count`, filters, and `group_by` over Google Sheets, CSV, XLSX, and JSON tables.
3. **Cross-Source Contradiction Engine (`scan_numeric_contradictions` + `contradiction_auditor`):** Flags conflicting budgets, SLAs, latencies, dates, and P0/P1 blockers side-by-side with exact deltas.
4. **Anti-Hallucination Citation Verifier (`verify_citations`):** Matches quoted snippets back against the actual source text and outputs a real **Evidence Coverage Score %** plus estimated manual review time saved.

---

## Multi-Agent ADK Architecture

Built cleanly inside a **single Cloud Run deployment** with isolated tool scopes so Gemini built-in tools (`url_context`, `google_search`) never collide with custom Python function tools:

```mermaid
flowchart LR
    U[User / Judge] --> R["cite_shield<br/>(Root Orchestrator · gemini-4-hydrogen)"]
    R --> T1["Ingestion Tools<br/>ingest_url · ingest_pasted_data · load_demo_case"]
    R --> T2["Forensic Tools<br/>search_evidence · compute_table_stats<br/>scan_numeric_contradictions · verify_citations"]
    R --> A1["AgentTool: url_context_reader<br/>(Gemini built-in url_context)"]
    R --> A2["AgentTool: web_fact_checker<br/>(Gemini built-in google_search)"]
    R --> A3["AgentTool: contradiction_auditor<br/>(Executive Risk Matrix)"]
    T1 --> S[("ADK Session State<br/>(ToolContext)")]
    T2 --> S
```

### Supported Inputs
- **PDF URLs** (page-by-page extraction via `pypdf`, 15 MB safety cap)
- **Google Sheets URLs** (auto-rewritten to CSV export with `gid` support) & **`.xlsx` / `.csv` / `.tsv`**
- **Google Docs URLs** (auto-rewritten to TXT export) & **GitHub `blob` → `raw` links**
- **HTML Web Pages** (heading/section/table extraction via `BeautifulSoup`)
- **JS-heavy pages & YouTube URLs** (routed cleanly to `url_context_reader`)
- **Pasted memos, Slack threads, CSVs, JSON** & **ADK Web UI file uploads** (paperclip icon)
- **Built-in Sample Packs** for instant demos (`release_readiness`, `vendor_audit`)

### Security & Cost Guards
- **SSRF Guard:** Blocks non-`http(s)` schemes, `localhost`, loopback, link-local, and private IP targets before fetching.
- **Memory & Timeout Guard:** Caps downloads at 15 MB and trims per-source text to stay comfortably within Cloud Run's **512 MiB** container.
- **Scale-to-Zero:** Deployed via `./deploy.sh` with `--min-instances=0 --max-instances=2`, keeping your API key in **Google Secret Manager**.

---

## Quick Deploy to Cloud Run (Google Cloud Shell)

Assuming you completed `SETUP.md` Part A & Part B in `~/gemini4-starter`:

```bash
# Option 1: Copy agents/cite_shield into your existing starter repo
cp -r agents/cite_shield ~/gemini4-starter/agents/
cd ~/gemini4-starter && source .venv/bin/activate
./deploy.sh agents/cite_shield

# Option 2: Deploy directly from this cloned repo (after adding your .env)
cp .env.example .env   # fill in GOOGLE_API_KEY and GOOGLE_CLOUD_PROJECT
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
./setup.sh
./deploy.sh agents/cite_shield
```

Open the printed Cloud Run URL, pick **`cite_shield`** in the top-left dropdown, and try it!

> **Never commit `.env`!** It is already listed in `.gitignore`.

---

## 90-Second Table Demo Script (Team of 2)

- **Speaker 1 (Problem & Story, 20s):** *"Teams make launch and procurement decisions from conflicting PDFs, Sheets, and memos. Normal chat-with-PDF tools miss spreadsheet math errors and invent citations. CiteShield uses Gemini 4 Hydrogen + multi-agent ADK to do exact Python math, catch every conflict, and verify every quote verbatim."*
- **Speaker 2 (Live Demo on Cloud Run URL, 55s):**
  1. Paste: **`Run the release_readiness demo`**
     - Watch ADK traces invoke `load_demo_case` → `compute_table_stats` → `scan_numeric_contradictions` → `contradiction_auditor` → `verify_citations`.
     - Point out the headline catches:
       - **Budget Overrun:** PRD/Memo cap is **₹42.0L**, actual sheet sum is **₹51.5L** (**+₹9.5L overrun**, computed in Python!)
       - **P0/P1 Blockers:** `SEC-412` (P0 webhook signature bypass) & `PAY-889` (P1 duplicate debit) still `OPEN`
       - **Latency SLA Conflict:** PRD requires **220 ms**, load test hit **385 ms** (+165 ms over SLA!)
       - **Timeline Conflict:** PRD says **15 Jan 2027**, pen-test ends **22 Jan**, Engineering recommends **29 Jan**
       - **Evidence Verification Card:** Live **Evidence Coverage %** + estimated manual review minutes saved
  2. Bonus live proof (if judge asks *"try my own data"*): paste ANY live Google Sheet / PDF URL **or** upload [Launch_Budget_and_QA_Tracker.csv](sample_data/Launch_Budget_and_QA_Tracker.csv) + [CISO_Go_NoGo_Memo.txt](sample_data/CISO_Go_NoGo_Memo.txt), or run **`Run the vendor_audit demo`** ($104,000 real cost vs $84,000 RFP quote + 99.5% vs 99.95% SLA + SOC 2 Type I vs Type II!).
- **Speaker 1 (Wrap, 15s):** *"One Cloud Run deploy, isolated ADK AgentTools for `url_context` and `google_search`, SSRF-safe parsers, exact math, and verifiable citations. Every team reviewing launches, tenders, or compliance packs can use this Monday morning."*

---

## Project Structure

```
agents/cite_shield/
├── __init__.py        # Exposes agent module for ADK
├── agent.py           # root_agent + 3 specialist AgentTools (gemini-4-hydrogen)
├── tools.py           # 8 session-stateful ADK function tools
├── parsers.py         # SSRF-safe PDF, XLSX, CSV, JSON, HTML & Google export parsers
├── demo_data.py       # 2 realistic sample conflict packs (release_readiness, vendor_audit)
└── requirements.txt   # Pure-Python deps (fast Cloud Build, <512 MiB RAM)
sample_data/           # Uploadable CSV & memo files for live paperclip demo
deploy.sh              # One-command Cloud Run deploy (from starter repo)
setup.sh               # One-time GCP API & Secret Manager setup
```

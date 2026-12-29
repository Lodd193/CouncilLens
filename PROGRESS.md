# CouncilLens: progress log

The project is being rebuilt to read the councils' own data feed. The steps are set out
in `PLAN.md`.

## Rebuild (from December 2026)

| Step | What gets built | Status |
|---|---|---|
| 1 | Settings and collector for Sandwell Cabinet | Done |
| 2 | Tests that use a saved copy of the feed | Done |
| 3 | Wolverhampton Cabinet | Done |
| 4 | Search by keyword and by meaning, and a one-command rebuild | Next |
| 5 to 9 | See `PLAN.md` | To do |

The collector now saves the correct date for each meeting. The app still uses the old
PDF files, so its dates stay wrong until step 4. Reading a whole meeting still stops
early on long ones until step 5.

---

# First version (July 2026)

This is a record of the first version. It was built but never put online, and its
remaining tasks are replaced by the steps above.

## Week 1 — Ingestion Pipeline

**Goal:** Scraper downloads council minutes PDFs from ModernGov, extracts text, embeds into ChromaDB. Sample data bundled in repo.

| Task                                          | Status  |
|-----------------------------------------------|---------|
| Repo and folder structure created             | Done    |
| PLAN.md and PROGRESS.md written               | Done    |
| `config.py` with API keys and constants       | Done    |
| `requirements.txt` (pinned versions)          | Done    |
| `modules/ingest.py` — ModernGov scraper       | Done    |
| `modules/ingest.py` — PDF text extraction     | Done    |
| `modules/retriever.py` — embed + store        | Done    |
| Sample PDFs downloaded and committed (5 files)| Done    |
| ChromaDB populated from sample data           | Pending (needs API keys) |

---

## Week 2 — Q&A Mode

**Goal:** Streamlit app with working Q&A: user asks a question, gets an answer with citations.

| Task                                          | Status  |
|-----------------------------------------------|---------|
| `app.py` shell with mode routing              | Done    |
| `prompts/qa_prompt.txt` (injection-hardened)  | Done    |
| `modules/retriever.py` — query function       | Done    |
| Q&A mode wired end-to-end in Streamlit        | Done (untested — needs API keys) |
| Citations shown (meeting name + Sources panel)| Done    |

---

## Week 3 — Extraction Mode

**Goal:** Second mode: select a meeting, get structured extraction of decisions, actions, topics.

| Task                                          | Status  |
|-----------------------------------------------|---------|
| `prompts/extract_prompt.txt` (injection-hardened) | Done |
| Extraction logic (`extract_meeting` in `app.py`)  | Done |
| Meeting selector dropdown in UI               | Done    |
| Extraction mode wired end-to-end              | Done (untested — needs API keys) |
| UI polish (clean labels, error states)        | Done    |

---

## Week 4 — Deploy & Documentation

**Goal:** Live public URL on Streamlit Community Cloud. Clean README anyone can follow.

| Task                                          | Status  |
|-----------------------------------------------|---------|
| Streamlit Community Cloud deploy              | Pending |
| Secrets configured in Streamlit Cloud         | Pending |
| README.md written                             | Pending |
| End-to-end smoke test on live URL             | Pending |

---

## Hardening & Audit (July 2026)

A full `code-audit` (security, reliability, concurrency, LLM, accessibility, UI) was run
against the codebase. All findings fixed:

| Area | Fix |
|------|-----|
| Prompt injection | Context/question wrapped in delimiters; "treat as data, not instructions" framing in both prompts |
| LLM cost/latency | 60s timeout, `temperature=0`, extraction context capped at 15 chunks, responses cached |
| Reliability | Friendly startup guard for missing keys; lazy client init (no import-time crash); UI error states; UTF-8 prompt reads |
| Extraction bug | Fixed error banner that showed on **successful** extraction (indentation) |
| Security | Pinned deps; sanitised error messages; `.env` + `secrets.toml` gitignored; PDF domain + 20 MB size checks |
| Dependencies | `python-dotenv` 1.0.1 → 1.2.2 (CVE-2026-28684); chromadb PYSEC-2026-311 documented as accepted/unreachable in `SECURITY.md` |
| Grounding | Retrieved passages shown in a "Sources" expander under answers |
| Tests | 6 unit tests (`tests/`) for chunking + prompt-injection framing — all passing |

**Note:** extraction logic was implemented inline in `app.py` (`extract_meeting`) rather than
a separate `modules/extractor.py` as the original plan sketched.

---

## Session Log

### 2026-07-11
- Built the full CouncilLens pipeline (config → scraper → sample data → retriever → prompts → app)
- Discovered ModernGov sites 403 bot user-agents; fixed with browser headers + session (captured as `moderngov-scraping` skill)
- Ran security, reliability, and LLM reviews mid-build; then a full `code-audit`
- Fixed every audit finding; added test suite and `SECURITY.md`
- Repo: https://github.com/Lodd193/CouncilLens (public)

### 2026-12-28
- Found that all five sample files carry the wrong meeting date: each is labelled with the date its minutes were approved
- Replaced the July plan with one based on the councils' data feed
- Built step 1: a settings file and a collector for Sandwell Cabinet
- Ran the collector on all 80 listed meetings: 56 saved, holding 855 agenda items, and 24 skipped
- Found six meetings, from October 2024 to March 2025, that have decisions but no minutes in the feed
- Merged step 1 into the main version

### 2026-12-29
- Built step 2: tests for the collector that use a small copy of the feed with invented minutes, and need no internet
- Checked the tests by breaking the collector on purpose in 13 ways, five of them to do with dates. The first run missed one fault, a different meeting being returned, so that test was tightened. All 13 are now caught
- Merged step 2 into the main version
- Built step 3: added Wolverhampton Cabinet by changing the settings file only. No code changed
- Ran the collector on all 80 listed Wolverhampton meetings: 71 saved, holding 852 agenda items, and 9 skipped. Every saved date matches the council's own list, and no text was lost
- Collected Sandwell again and got the same results as before
- Found that Wolverhampton takes about 15 minutes to collect, against four for Sandwell, because its feed answers more slowly

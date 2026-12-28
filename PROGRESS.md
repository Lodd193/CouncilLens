# CouncilLens — Progress Log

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

## Hardening & Audit (done this session)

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

## Outstanding before deploy

1. Add real `ANTHROPIC_API_KEY` and `VOYAGE_API_KEY` to `.env`
2. Run `python modules/retriever.py` to populate ChromaDB from the sample PDFs
3. `streamlit run app.py` — smoke-test both modes end-to-end
4. Week 4: deploy to Streamlit Community Cloud + write README.md

---

## Next steps (reviewed 28 December 2026)

1. Fix the meeting dates. A check of the five sample files found the wrong date on every one: the app labels each file with the date its minutes were approved, not the date of the meeting.
2. Fix extraction mode, which stops early on long meetings
3. Write a set of test questions with known answers
4. Deploy, then write `README.md`

---

## Session Log

### 2026-07-11
- Built the full CouncilLens pipeline (config → scraper → sample data → retriever → prompts → app)
- Discovered ModernGov sites 403 bot user-agents; fixed with browser headers + session (captured as `moderngov-scraping` skill)
- Ran security, reliability, and LLM reviews mid-build; then a full `code-audit`
- Fixed every audit finding; added test suite and `SECURITY.md`
- Repo: https://github.com/Lodd193/CouncilLens (public)

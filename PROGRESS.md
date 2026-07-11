# CouncilLens — Progress Log

## Week 1 — Ingestion Pipeline

**Goal:** Scraper downloads Sandwell ModernGov minutes PDFs, extracts text, embeds into ChromaDB. Sample data bundled in repo.

| Task                                          | Status  |
|-----------------------------------------------|---------|
| Repo and folder structure created             | Done    |
| PLAN.md and PROGRESS.md written               | Done    |
| `config.py` with API keys and constants       | Pending |
| `requirements.txt`                            | Pending |
| `modules/ingest.py` — ModernGov scraper       | Pending |
| `modules/ingest.py` — PDF text extraction     | Pending |
| `modules/retriever.py` — embed + store        | Pending |
| Sample PDFs downloaded and committed          | Pending |
| ChromaDB populated from sample data           | Pending |

---

## Week 2 — Q&A Mode

**Goal:** Streamlit app with working Q&A: user asks a question, gets an answer with citations.

| Task                                          | Status  |
|-----------------------------------------------|---------|
| `app.py` shell with mode routing              | Pending |
| `prompts/qa_prompt.txt`                       | Pending |
| `modules/retriever.py` — query function       | Pending |
| Q&A mode wired end-to-end in Streamlit        | Pending |
| Citations shown (meeting name + date)         | Pending |

---

## Week 3 — Extraction Mode

**Goal:** Second mode: select a meeting, get structured extraction of decisions, actions, topics.

| Task                                          | Status  |
|-----------------------------------------------|---------|
| `prompts/extract_prompt.txt`                  | Pending |
| `modules/extractor.py`                        | Pending |
| Meeting selector dropdown in UI               | Pending |
| Extraction mode wired end-to-end              | Pending |
| UI polish (layout, labels, error states)      | Pending |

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

## Notes

_Add session notes here as work progresses._

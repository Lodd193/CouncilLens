# CouncilLens — Project Plan

## Overview

A hosted Streamlit web application that lets anyone interrogate Sandwell Council's published
committee meeting minutes using natural language. Users can ask questions across the full
corpus of minutes and get answers with citations, or view a structured extraction of
decisions, actions, and topics for any single meeting.

---

## Stack

| Component   | Technology                        | Purpose                                      |
|-------------|-----------------------------------|----------------------------------------------|
| Frontend    | Streamlit                         | Browser UI, hosted on Streamlit Community Cloud |
| Backend     | Python                            | Ingestion, retrieval, extraction             |
| LLM         | Anthropic API (claude-sonnet-4-6) | Q&A answering and structured extraction      |
| Embeddings  | Voyage AI (voyage-3-lite)         | Document and query embedding                 |
| Vector Store| ChromaDB                          | Persistent local vector storage              |
| Ingestion   | requests + BeautifulSoup          | Scraping sandwell.moderngov.co.uk            |
| PDF Parsing | pdfplumber                        | Extracting text from downloaded minutes PDFs |
| Hosting     | Streamlit Community Cloud (free)  | Public demo URL                              |

---

## File Structure

```
Council_RAG_System/
├── app.py                  ← Streamlit entry point, mode routing
├── config.py               ← API keys, model settings, constants
├── requirements.txt        ← All dependencies
├── .env                    ← API keys (never committed)
├── .gitignore
├── PLAN.md                 ← This file
├── PROGRESS.md             ← Week-by-week progress log
├── docs/
│   └── plans/              ← Detailed implementation plans
├── modules/
│   ├── ingest.py           ← Scrape & download minutes from ModernGov
│   ├── retriever.py        ← ChromaDB embed + query
│   └── extractor.py        ← Structured extraction (decisions, actions, topics)
├── prompts/
│   ├── qa_prompt.txt       ← System prompt for Q&A mode
│   └── extract_prompt.txt  ← System prompt for extraction mode
├── sample_data/
│   └── *.pdf               ← Bundled sample minutes (committed to repo)
└── chroma_db/              ← Vector store (gitignored)
```

---

## App Modes

### Mode 1 — Q&A
- User types a natural-language question
- System retrieves the top-k relevant chunks from ChromaDB
- LLM answers grounded in retrieved chunks, citing meeting name and date

### Mode 2 — Meeting Extraction
- User selects a meeting from a dropdown
- System retrieves all chunks for that meeting
- LLM returns structured output: decisions made, actions assigned, topics discussed

---

## Weeks

| Week | Goal                                              | Status  |
|------|---------------------------------------------------|---------|
| 1    | Repo, ingest pipeline, sample data, ChromaDB      | Built   |
| 2    | Q&A mode end-to-end, Streamlit shell              | Built   |
| 3    | Extraction mode, prompts, UI polish               | Built   |
| 4    | Deploy to Streamlit Community Cloud, README       | Pending |

Reviewed 28 December 2026. Fixes needed before week 4 are listed under "Next steps" in `PROGRESS.md`.

---

## Security & Privacy

- `.env` holds all API keys — never committed
- No sensitive data: all source documents are publicly published by Sandwell Council
- No user data stored: sessions are stateless
- No authentication required: this is a public read-only tool

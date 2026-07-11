# CouncilLens Implementation Plan

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Build a Streamlit RAG app over Sandwell Council published meeting minutes with Q&A and structured extraction modes.

**Architecture:** A standalone ingestion script scrapes sandwell.moderngov.co.uk, downloads minutes PDFs, extracts text with pdfplumber, chunks it, embeds with Voyage AI, and stores in ChromaDB. The Streamlit app has two modes: Q&A (retrieve relevant chunks, answer with citations) and Extraction (structured decisions/actions/topics per meeting).

**Tech Stack:** Python, Streamlit, Anthropic API (claude-sonnet-4-6), Voyage AI (voyage-3-lite), ChromaDB, pdfplumber, BeautifulSoup, requests.

---

## Task 1: Config and Requirements

**Files:**
- Create: `config.py`
- Create: `requirements.txt`
- Create: `.env` (not committed)

**Step 1: Write `config.py`**

```python
import os
from dotenv import load_dotenv

load_dotenv()

ANTHROPIC_API_KEY = os.environ["ANTHROPIC_API_KEY"]
VOYAGE_API_KEY = os.environ["VOYAGE_API_KEY"]

LLM_MODEL = "claude-sonnet-4-6"
EMBED_MODEL = "voyage-3-lite"
CHROMA_PATH = "chroma_db"
COLLECTION_NAME = "council_minutes"
CHUNK_SIZE = 800
CHUNK_OVERLAP = 100
TOP_K = 6

MODERNGOV_BASE = "https://sandwell.moderngov.co.uk"
```

**Step 2: Write `requirements.txt`**

```
streamlit
anthropic
voyageai
chromadb
pdfplumber
beautifulsoup4
requests
python-dotenv
```

**Step 3: Create `.env`**

```
ANTHROPIC_API_KEY=your_key_here
VOYAGE_API_KEY=your_key_here
```

**Step 4: Install dependencies**

Run: `pip install -r requirements.txt --trusted-host pypi.org --trusted-host files.pythonhosted.org`

Expected: All packages install without error.

**Step 5: Commit**

```bash
git add config.py requirements.txt
git commit -m "feat: add config and requirements"
```

---

## Task 2: ModernGov Scraper

**Files:**
- Create: `modules/__init__.py`
- Create: `modules/ingest.py`

**Step 1: Inspect the ModernGov meetings list page**

Open: https://sandwell.moderngov.co.uk/uuCoverPage.aspx?bcr=1

Note: The meetings listing page. We need the URL pattern for committee minutes documents.

**Step 2: Write the scraper**

```python
# modules/ingest.py
import requests
from bs4 import BeautifulSoup
from pathlib import Path
import pdfplumber
import re

BASE_URL = "https://sandwell.moderngov.co.uk"
SAMPLE_DIR = Path("sample_data")
SAMPLE_DIR.mkdir(exist_ok=True)


def get_meeting_links(max_meetings=20):
    """Return list of (meeting_title, minutes_pdf_url) from ModernGov."""
    url = f"{BASE_URL}/mgListCommittees.aspx?bcr=1"
    resp = requests.get(url, timeout=15)
    resp.raise_for_status()
    soup = BeautifulSoup(resp.text, "html.parser")

    meetings = []
    for link in soup.select("a[href*='mgii.aspx'], a[href*='mgAi.aspx']"):
        href = link.get("href", "")
        if href:
            meetings.append(BASE_URL + "/" + href.lstrip("/"))
        if len(meetings) >= max_meetings:
            break
    return meetings


def get_minutes_pdf_url(meeting_url):
    """Given a meeting page URL, return the URL of the minutes PDF (or None)."""
    resp = requests.get(meeting_url, timeout=15)
    resp.raise_for_status()
    soup = BeautifulSoup(resp.text, "html.parser")
    for link in soup.find_all("a", href=True):
        href = link["href"]
        text = link.get_text(strip=True).lower()
        if "minutes" in text and href.lower().endswith(".pdf"):
            return BASE_URL + "/" + href.lstrip("/")
    return None


def download_pdf(pdf_url, dest_path):
    """Download a PDF to dest_path. Returns True on success."""
    resp = requests.get(pdf_url, timeout=30)
    if resp.status_code == 200 and b"%PDF" in resp.content[:10]:
        dest_path.write_bytes(resp.content)
        return True
    return False


def extract_text_from_pdf(pdf_path):
    """Return plain text extracted from all pages of a PDF."""
    text = ""
    with pdfplumber.open(pdf_path) as pdf:
        for page in pdf.pages:
            page_text = page.extract_text()
            if page_text:
                text += page_text + "\n"
    return text.strip()


def chunk_text(text, chunk_size=800, overlap=100):
    """Split text into overlapping chunks by word count."""
    words = text.split()
    chunks = []
    start = 0
    while start < len(words):
        end = min(start + chunk_size, len(words))
        chunks.append(" ".join(words[start:end]))
        start += chunk_size - overlap
    return chunks


if __name__ == "__main__":
    print("Fetching meeting links...")
    links = get_meeting_links(max_meetings=10)
    print(f"Found {len(links)} meeting pages")
    for url in links[:3]:
        print(" ", url)
```

**Step 3: Run the scraper to verify it fetches pages**

Run: `python modules/ingest.py`

Expected: Prints "Found N meeting pages" and a few URLs. No errors.

**Step 4: Commit**

```bash
git add modules/__init__.py modules/ingest.py
git commit -m "feat: add ModernGov scraper and PDF text extractor"
```

---

## Task 3: Download Sample Data

**Files:**
- Create: `modules/ingest.py` (extend with `download_sample_data`)
- Create: `sample_data/*.pdf` (committed)

**Step 1: Add `download_sample_data` function to `modules/ingest.py`**

```python
def download_sample_data(n=5):
    """Download n minutes PDFs into sample_data/."""
    links = get_meeting_links(max_meetings=30)
    downloaded = 0
    for meeting_url in links:
        if downloaded >= n:
            break
        pdf_url = get_minutes_pdf_url(meeting_url)
        if not pdf_url:
            continue
        filename = re.sub(r"[^a-z0-9]+", "_", pdf_url.split("/")[-1].lower()) + ".pdf"
        dest = SAMPLE_DIR / filename
        if dest.exists():
            downloaded += 1
            continue
        print(f"Downloading {pdf_url}")
        if download_pdf(pdf_url, dest):
            print(f"  Saved to {dest}")
            downloaded += 1
    print(f"Downloaded {downloaded} PDFs to {SAMPLE_DIR}/")
```

**Step 2: Call it from `__main__` block**

```python
if __name__ == "__main__":
    download_sample_data(n=5)
```

**Step 3: Run it**

Run: `python modules/ingest.py`

Expected: 5 PDFs appear in `sample_data/`.

**Step 4: Verify text extraction works on one file**

```python
# Quick test in Python REPL
from modules.ingest import extract_text_from_pdf
from pathlib import Path
f = next(Path("sample_data").glob("*.pdf"))
text = extract_text_from_pdf(f)
print(text[:500])
```

Expected: Readable council meeting text.

**Step 5: Commit sample data**

```bash
git add sample_data/
git commit -m "feat: add sample Sandwell Council minutes PDFs"
```

---

## Task 4: ChromaDB Retriever

**Files:**
- Create: `modules/retriever.py`

**Step 1: Write `modules/retriever.py`**

```python
import voyageai
import chromadb
from pathlib import Path
from config import VOYAGE_API_KEY, CHROMA_PATH, COLLECTION_NAME, EMBED_MODEL, CHUNK_SIZE, CHUNK_OVERLAP, TOP_K
from modules.ingest import extract_text_from_pdf, chunk_text

_voyage = voyageai.Client(api_key=VOYAGE_API_KEY)
_chroma = chromadb.PersistentClient(path=CHROMA_PATH)
_collection = _chroma.get_or_create_collection(COLLECTION_NAME)


def embed(texts):
    result = _voyage.embed(texts, model=EMBED_MODEL, input_type="document")
    return result.embeddings


def ingest_pdf(pdf_path: Path):
    """Chunk, embed, and store a single PDF in ChromaDB."""
    pdf_path = Path(pdf_path)
    meeting_name = pdf_path.stem
    text = extract_text_from_pdf(pdf_path)
    chunks = chunk_text(text, CHUNK_SIZE, CHUNK_OVERLAP)
    if not chunks:
        return 0

    ids = [f"{meeting_name}__chunk_{i}" for i in range(len(chunks))]
    existing = set(_collection.get(ids=ids)["ids"])
    new_ids = [i for i in ids if i not in existing]
    new_chunks = [chunks[int(i.split("_")[-1])] for i in new_ids]

    if new_ids:
        embeddings = embed(new_chunks)
        _collection.add(
            ids=new_ids,
            documents=new_chunks,
            embeddings=embeddings,
            metadatas=[{"meeting": meeting_name} for _ in new_ids],
        )
    return len(new_ids)


def ingest_all(sample_dir="sample_data"):
    """Ingest all PDFs in sample_dir into ChromaDB."""
    total = 0
    for pdf in Path(sample_dir).glob("*.pdf"):
        n = ingest_pdf(pdf)
        print(f"  {pdf.name}: {n} new chunks")
        total += n
    print(f"Total new chunks: {total}")


def query(question, top_k=TOP_K):
    """Return top_k relevant chunks for a question."""
    result = _voyage.embed([question], model=EMBED_MODEL, input_type="query")
    q_embedding = result.embeddings[0]
    results = _collection.query(query_embeddings=[q_embedding], n_results=top_k)
    return [
        {"text": doc, "meeting": meta["meeting"]}
        for doc, meta in zip(results["documents"][0], results["metadatas"][0])
    ]


def list_meetings():
    """Return sorted list of unique meeting names in the collection."""
    results = _collection.get(include=["metadatas"])
    names = {m["meeting"] for m in results["metadatas"]}
    return sorted(names)


def get_meeting_chunks(meeting_name):
    """Return all chunks for a given meeting."""
    results = _collection.get(
        where={"meeting": meeting_name},
        include=["documents"],
    )
    return results["documents"]


if __name__ == "__main__":
    ingest_all()
```

**Step 2: Run ingestion**

Run: `python modules/retriever.py`

Expected: Prints chunk counts per file. No errors.

**Step 3: Test a query in the REPL**

```python
from modules.retriever import query
results = query("What planning decisions were made?")
for r in results:
    print(r["meeting"], r["text"][:100])
```

Expected: Relevant chunks returned with meeting labels.

**Step 4: Commit**

```bash
git add modules/retriever.py
git commit -m "feat: add ChromaDB ingestion and retrieval"
```

---

## Task 5: Prompts

**Files:**
- Create: `prompts/qa_prompt.txt`
- Create: `prompts/extract_prompt.txt`

**Step 1: Write `prompts/qa_prompt.txt`**

```
You are an assistant that answers questions about Sandwell Council committee meeting minutes.

You will be given excerpts from meeting minutes as context. Use only the provided context to answer.
If the answer is not in the context, say so — do not make things up.

For each claim, cite the meeting it comes from in brackets, e.g. [Cabinet Meeting 2025-03-12].

Context:
{context}

Question: {question}
```

**Step 2: Write `prompts/extract_prompt.txt`**

```
You are an assistant that extracts structured information from Sandwell Council committee meeting minutes.

From the provided minutes text, extract:

1. **Decisions made** — formal resolutions or approvals (bullet list)
2. **Actions assigned** — tasks given to officers or members, with owner if named (bullet list)
3. **Topics discussed** — main agenda items covered (bullet list)

Be concise. Use bullet points. If a category has nothing, write "None identified."

Minutes text:
{text}
```

**Step 3: Commit**

```bash
git add prompts/
git commit -m "feat: add Q&A and extraction prompt templates"
```

---

## Task 6: Q&A Mode

**Files:**
- Create: `app.py`

**Step 1: Write `app.py` with Q&A mode**

```python
import streamlit as st
import anthropic
from pathlib import Path
from config import ANTHROPIC_API_KEY, LLM_MODEL
from modules.retriever import query, list_meetings, get_meeting_chunks

client = anthropic.Anthropic(api_key=ANTHROPIC_API_KEY)

QA_PROMPT = Path("prompts/qa_prompt.txt").read_text()
EXTRACT_PROMPT = Path("prompts/extract_prompt.txt").read_text()


def answer_question(question):
    chunks = query(question)
    context = "\n\n---\n\n".join(
        f"[{c['meeting']}]\n{c['text']}" for c in chunks
    )
    prompt = QA_PROMPT.format(context=context, question=question)
    message = client.messages.create(
        model=LLM_MODEL,
        max_tokens=1024,
        messages=[{"role": "user", "content": prompt}],
    )
    return message.content[0].text


def extract_meeting(meeting_name):
    chunks = get_meeting_chunks(meeting_name)
    text = "\n\n".join(chunks)
    prompt = EXTRACT_PROMPT.format(text=text)
    message = client.messages.create(
        model=LLM_MODEL,
        max_tokens=1024,
        messages=[{"role": "user", "content": prompt}],
    )
    return message.content[0].text


st.set_page_config(page_title="CouncilLens", page_icon="🏛")
st.title("CouncilLens")
st.caption("Explore Sandwell Council meeting minutes with AI")

mode = st.radio("Mode", ["Q&A", "Meeting Extraction"], horizontal=True)

if mode == "Q&A":
    st.subheader("Ask a question")
    question = st.text_input("Question", placeholder="What has the council decided about housing this year?")
    if st.button("Ask") and question:
        with st.spinner("Searching minutes..."):
            answer = answer_question(question)
        st.markdown(answer)

else:
    st.subheader("Extract decisions from a meeting")
    meetings = list_meetings()
    if not meetings:
        st.warning("No meetings indexed yet. Run modules/retriever.py first.")
    else:
        selected = st.selectbox("Select meeting", meetings)
        if st.button("Extract") and selected:
            with st.spinner("Extracting..."):
                result = extract_meeting(selected)
            st.markdown(result)
```

**Step 2: Run the app**

Run: `streamlit run app.py`

Expected: Browser opens, both modes render, Q&A returns answers, extraction returns bullet lists.

**Step 3: Commit**

```bash
git add app.py
git commit -m "feat: add Streamlit app with Q&A and extraction modes"
```

---

## Task 7: Deploy to Streamlit Community Cloud

**Files:**
- Modify: nothing new — just configure hosting

**Step 1: Push everything to GitHub**

```bash
git push origin main
```

**Step 2: Go to share.streamlit.io**

- Connect the `CouncilLens` repo
- Set `app.py` as entry point
- Add secrets: `ANTHROPIC_API_KEY` and `VOYAGE_API_KEY`

**Step 3: Smoke test the live URL**

- Ask a Q&A question
- Run an extraction on one meeting
- Verify citations and bullet points render correctly

**Step 4: Update PROGRESS.md**

Mark all tasks done. Add the live URL under Notes.

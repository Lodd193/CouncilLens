import voyageai
import chromadb
from pathlib import Path
from config import VOYAGE_API_KEY, CHROMA_PATH, COLLECTION_NAME, EMBED_MODEL, CHUNK_SIZE, CHUNK_OVERLAP, TOP_K
from modules.ingest import extract_text_from_pdf, chunk_text

_voyage = None
_collection = None


def _get_voyage():
    global _voyage
    if _voyage is None:
        _voyage = voyageai.Client(api_key=VOYAGE_API_KEY)
    return _voyage


def _get_collection():
    global _collection
    if _collection is None:
        client = chromadb.PersistentClient(path=CHROMA_PATH)
        _collection = client.get_or_create_collection(COLLECTION_NAME)
    return _collection


def _embed(texts, input_type="document"):
    result = _get_voyage().embed(texts, model=EMBED_MODEL, input_type=input_type)
    return result.embeddings


def ingest_pdf(pdf_path):
    """Chunk, embed, and store a single PDF. Returns number of new chunks added."""
    pdf_path = Path(pdf_path)
    meeting_name = pdf_path.stem
    text = extract_text_from_pdf(pdf_path)
    chunks = chunk_text(text, CHUNK_SIZE, CHUNK_OVERLAP)
    if not chunks:
        return 0

    ids = [f"{meeting_name}__chunk_{i}" for i in range(len(chunks))]
    existing = set(_get_collection().get(ids=ids)["ids"])
    new_indices = [i for i, uid in enumerate(ids) if uid not in existing]

    if not new_indices:
        return 0

    new_ids = [ids[i] for i in new_indices]
    new_chunks = [chunks[i] for i in new_indices]
    embeddings = _embed(new_chunks, input_type="document")

    _get_collection().add(
        ids=new_ids,
        documents=new_chunks,
        embeddings=embeddings,
        metadatas=[{"meeting": meeting_name} for _ in new_ids],
    )
    return len(new_ids)


def ingest_all(sample_dir="sample_data"):
    """Ingest all PDFs in sample_dir into ChromaDB."""
    total = 0
    for pdf in sorted(Path(sample_dir).glob("*.pdf")):
        n = ingest_pdf(pdf)
        print(f"  {pdf.name}: {n} new chunks")
        total += n
    print(f"Total new chunks added: {total}")


def query(question, top_k=TOP_K):
    """Return top_k relevant chunks for a question, each with meeting label."""
    embedding = _embed([question], input_type="query")[0]
    results = _get_collection().query(query_embeddings=[embedding], n_results=top_k)
    return [
        {"text": doc, "meeting": meta["meeting"]}
        for doc, meta in zip(results["documents"][0], results["metadatas"][0])
    ]


def list_meetings():
    """Return sorted list of unique meeting names in the collection."""
    results = _get_collection().get(include=["metadatas"])
    return sorted({m["meeting"] for m in results["metadatas"]})


def get_meeting_chunks(meeting_name):
    """Return all text chunks for a given meeting."""
    results = _get_collection().get(
        where={"meeting": meeting_name},
        include=["documents"],
    )
    return results["documents"]


if __name__ == "__main__":
    ingest_all()

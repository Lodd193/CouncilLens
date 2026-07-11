from modules.ingest import chunk_text


def test_empty_text_returns_no_chunks():
    assert chunk_text("") == []


def test_short_text_is_single_chunk():
    assert chunk_text("a b c", chunk_size=10, overlap=2) == ["a b c"]


def test_overlap_and_full_coverage():
    words = [str(i) for i in range(10)]
    chunks = chunk_text(" ".join(words), chunk_size=4, overlap=1)
    assert len(chunks) == 3
    assert chunks[0] == "0 1 2 3"
    # last chunk must include the final word
    assert chunks[-1].split()[-1] == "9"
    # consecutive chunks overlap by one word
    assert chunks[0].split()[-1] == chunks[1].split()[0]


def test_large_input_terminates():
    chunks = chunk_text(" ".join(["w"] * 5000))
    assert len(chunks) > 1

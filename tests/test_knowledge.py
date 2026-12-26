from app.services.knowledge import CHUNK_OVERLAP, CHUNK_SIZE, MAX_CHUNKS, split_text


def test_split_text_returns_empty_for_whitespace():
    assert split_text("  \n\t  ") == []


def test_split_text_chunks_long_content_with_bounded_overlap():
    source = ("A" * (CHUNK_SIZE * 2)) + "END"
    chunks = split_text(source)
    assert len(chunks) >= 2
    assert all(0 < len(chunk) <= CHUNK_SIZE for chunk in chunks)
    assert chunks[0][-CHUNK_OVERLAP:] == chunks[1][:CHUNK_OVERLAP]
    assert chunks[-1].endswith("END")


def test_split_text_preserves_paragraph_boundaries_when_possible():
    source = ("First paragraph.\n" * 100) + ("Second paragraph.\n" * 100)
    chunks = split_text(source)
    assert len(chunks) >= 2
    assert all(chunk.strip() for chunk in chunks)


def test_split_text_rejects_more_than_maximum_chunks():
    source = "x" * (CHUNK_SIZE * MAX_CHUNKS * 2)
    try:
        split_text(source)
    except ValueError as exc:
        assert "maximum chunk count" in str(exc)
    else:
        raise AssertionError("Expected oversized knowledge content to be rejected.")

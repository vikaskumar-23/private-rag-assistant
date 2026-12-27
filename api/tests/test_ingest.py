import itertools
from pathlib import Path

import pytest

from app.config import ChunkingSettings
from app.rag.ingest import (
    chunk_fixed,
    chunk_semantic,
    make_chunks,
    neighbour_distances,
    split_sentences,
)
from app.rag.pdf import PdfError, clean_page, extract_pages
from tests.fakes import bag_of_words_vector
from tests.pdfs import make_pdf

WORDS = " ".join(f"word{i}" for i in range(400))


def test_extract_pages_keeps_page_order(tmp_path: Path) -> None:
    pdf = make_pdf(tmp_path / "a.pdf", ["Alpha page text.", "", "Gamma page text."])
    pages = extract_pages(pdf)
    assert len(pages) == 3
    assert "Alpha" in pages[0] and pages[1] == "" and "Gamma" in pages[2]


def test_extract_pages_rejects_corrupt_file(tmp_path: Path) -> None:
    bad = tmp_path / "bad.pdf"
    bad.write_bytes(b"%PDF-1.4 this is not really a pdf")
    with pytest.raises(PdfError):
        extract_pages(bad)


def test_clean_page_joins_hyphenated_line_breaks_and_drops_blank_lines() -> None:
    raw = "Multi-factor authenti-\r\ncation  is   required.\r\n\r\n  Next line "
    assert clean_page(raw) == "Multi-factor authentication is required.\nNext line"


def test_clean_page_restores_pdfium_soft_hyphens() -> None:
    assert clean_page("organization\ufffewide policy") == "organization-wide policy"


def test_chunk_fixed_respects_size_and_overlaps() -> None:
    chunks = chunk_fixed(WORDS, size=200, overlap=50)
    assert all(0 < len(c) <= 200 for c in chunks)
    for left, right in itertools.pairwise(chunks):
        assert right.split()[0] in left.split()
    covered = {w for c in chunks for w in c.split()}
    assert covered == set(WORDS.split())


def test_chunk_fixed_short_text_is_one_chunk() -> None:
    assert chunk_fixed("  a short   page ", size=200, overlap=50) == ["a short page"]
    assert chunk_fixed("   ", size=200, overlap=50) == []


def test_split_sentences() -> None:
    text = "First sentence. Second one? Third (with e.g. inside) ends! 4. Item"
    assert split_sentences(text) == [
        "First sentence.",
        "Second one?",
        "Third (with e.g. inside) ends!",
        "4. Item",
    ]


def test_chunk_semantic_breaks_at_topic_shift() -> None:
    sentences = [
        "Cats purr and groom their fur.",
        "A cat sleeps and purrs on fur blankets.",
        "Cats groom fur and purr softly.",
        "SQL indexes speed up a query on a table.",
        "A query planner picks an index for the table.",
        "Table scans are slower than an index query.",
    ]
    distances = neighbour_distances([bag_of_words_vector(s) for s in sentences])
    threshold = sorted(distances)[-1]
    chunks = chunk_semantic(sentences, distances, threshold, min_chars=10, max_chars=1000)
    assert len(chunks) == 2
    assert chunks[0].startswith("Cats purr") and chunks[1].startswith("SQL indexes")


def test_chunk_semantic_enforces_min_and_max_chars() -> None:
    sentences = ["Tiny.", "Also tiny.", "x " * 300 + "end."]
    distances = [1.0, 1.0]
    chunks = chunk_semantic(sentences, distances, threshold=0.5, min_chars=30, max_chars=200)
    assert chunks[0] == "Tiny. Also tiny."  # merged although every gap is a breakpoint
    assert all(len(c) <= 200 for c in chunks)


def _cfg(strategy: str) -> ChunkingSettings:
    return ChunkingSettings(
        strategy=strategy,
        size=200,
        overlap=40,
        breakpoint_percentile=90,
        min_chars=50,
        max_chars=400,
    )


def test_make_chunks_fixed_assigns_one_based_pages_and_stable_ids() -> None:
    chunks = make_chunks("doc", ["first page " * 30, "", "third page"], _cfg("fixed"))
    assert {c.page for c in chunks} == {1, 3}
    assert chunks[0].id == "doc:1:0"
    assert len({c.id for c in chunks}) == len(chunks)


def test_make_chunks_semantic_uses_sentence_embeddings() -> None:
    calls: list[list[str]] = []

    def embed(texts: list[str]) -> list[list[float]]:
        calls.append(texts)
        return [bag_of_words_vector(t) for t in texts]

    page = "Cats purr on fur. Cats groom fur. SQL index query. Query planner index."
    chunks = make_chunks("doc", [page], _cfg("semantic"), embed_sentences=embed)
    assert calls and calls[0][0] == "Cats purr on fur."
    assert all(c.page == 1 for c in chunks)
    assert " ".join(c.text for c in chunks) == page


def test_chunk_fixed_never_drops_characters_of_long_tokens() -> None:
    token = "".join(chr(97 + i % 26) for i in range(500))
    chunks = chunk_fixed(token, size=200, overlap=50)
    assert "".join(chunks) == token


def test_chunk_semantic_merges_a_short_last_group_into_the_previous_one() -> None:
    sentences = ["This opening sentence is long enough to stand alone.", "Tiny."]
    chunks = chunk_semantic(sentences, [1.0], threshold=0.5, min_chars=20, max_chars=1000)
    assert chunks == ["This opening sentence is long enough to stand alone. Tiny."]


def test_split_sentences_keeps_closing_brackets_and_quotes() -> None:
    assert split_sentences('(see Section 2.) Next one. He said "stop." Then left.') == [
        "(see Section 2.)",
        "Next one.",
        'He said "stop."',
        "Then left.",
    ]


def test_recursive_chunks_prefer_paragraphs_then_sentences() -> None:
    from app.rag.ingest import chunk_recursive

    text = "First paragraph here.\n\nSecond one. It has two sentences.\n\nThird."
    assert chunk_recursive(text, 36, 0) == [
        "First paragraph here.",
        "Second one. It has two sentences.",
        "Third.",
    ]


def test_recursive_chunks_stay_within_size_and_keep_every_word() -> None:
    from app.rag.ingest import chunk_recursive

    text = "\n".join(
        f"Line {i} says something about topic {i}. Another clause {i}." for i in range(30)
    )
    chunks = chunk_recursive(text, 120, 20)
    assert all(len(c) <= 120 for c in chunks)
    assert set(" ".join(chunks).split()) == set(text.split())
    # Overlap: consecutive chunks share some words.
    assert all(set(a.split()) & set(b.split()) for a, b in itertools.pairwise(chunks))


def test_recursive_chunks_split_a_long_word_run() -> None:
    from app.rag.ingest import chunk_recursive

    chunks = chunk_recursive("word " * 100, 50, 0)
    assert all(len(c) <= 50 for c in chunks) and len(chunks) >= 10


def test_make_chunks_recursive() -> None:
    chunks = make_chunks("doc", ["Para one.\n\nPara two is here.", "Page two."], _cfg("recursive"))
    assert [(c.page, c.text) for c in chunks] == [
        (1, "Para one. Para two is here."),
        (2, "Page two."),
    ]

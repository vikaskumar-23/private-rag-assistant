from app.rag.prompt import NOT_FOUND, build_messages, is_refusal, parse_citations
from app.rag.types import Passage

PASSAGES = [
    Passage("d1:4:0", "d1", 4, "Notice period is 30 days.", 0.9),
    Passage("d1:5:0", "d1", 5, "Probation notice is 15 days.", 0.8),
]
NAMES = {"d1": "policy.pdf"}


def test_grounded_prompt_numbers_passages_and_states_refusal_phrase() -> None:
    messages = build_messages("Notice period?", [], PASSAGES, NAMES)
    system, user = messages[0]["content"], messages[-1]["content"]
    assert NOT_FOUND in system
    assert "[1] (policy.pdf, page 4)\nNotice period is 30 days." in user
    assert "[2] (policy.pdf, page 5)" in user
    assert user.rstrip().endswith("Question: Notice period?")


def test_plain_prompt_has_no_passages() -> None:
    messages = build_messages("hi", [{"role": "user", "content": "x"}], None, {})
    assert [m["role"] for m in messages] == ["system", "user", "user"]
    assert messages[-1]["content"] == "hi"


def test_parse_citations_maps_markers_to_pages() -> None:
    answer = "It is 30 days [1], or 15 on probation [2][1]. See also [3] and [1, 2]."
    citations = parse_citations(answer, PASSAGES, NAMES)
    assert [(c["n"], c["page"], c["filename"]) for c in citations] == [
        (1, 4, "policy.pdf"),
        (2, 5, "policy.pdf"),
    ]
    assert citations[0]["chunk_id"] == "d1:4:0"
    assert citations[0]["text"] == "Notice period is 30 days."


def test_parse_citations_without_markers_is_empty() -> None:
    assert parse_citations("No markers here.", PASSAGES, NAMES) == []


def test_is_refusal_tolerates_formatting_differences() -> None:
    assert is_refusal(NOT_FOUND)
    assert is_refusal("  i couldn\u2019t find this in your documents ")
    assert is_refusal("I couldn't find this in your documents. The passages discuss leave.")
    assert is_refusal("Based on the provided passages, I couldn't find this in your documents.")
    assert not is_refusal("The notice period is 30 days [1].")
    partly = "Notice is 30 days [1]. For the canteen, I couldn't find this in your documents."
    assert not is_refusal(partly)

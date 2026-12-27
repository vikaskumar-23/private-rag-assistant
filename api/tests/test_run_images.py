from evals.run_images import image_questions, rank_of, saved_descriptions


def test_image_questions_are_the_table_questions_with_their_pages() -> None:
    testset = [
        {"id": "q1", "type": "table", "gold": [{"doc": "a.pdf", "page": 3}]},
        {"id": "q2", "type": "fact", "gold": [{"doc": "a.pdf", "page": 4}]},
        {"id": "q3", "type": "table", "gold": [{"doc": "a.pdf", "page": 3}]},
    ]
    questions, pages = image_questions(testset)
    assert [q["id"] for q in questions] == ["q1", "q3"]
    assert pages == [("a.pdf", 3)]  # one image per page, shared by both questions


def test_rank_of_finds_the_first_passage_from_the_right_image() -> None:
    assert rank_of(["img:a.pdf:5", "img:a.pdf:3", "img:a.pdf:3"], [("a.pdf", 3)]) == 2
    assert rank_of(["img:a.pdf:5"], [("a.pdf", 3)]) is None


def test_descriptions_of_another_model_or_prompt_are_not_reused() -> None:
    now = {"model": "m2", "prompt": "Describe it", "options": {"num_ctx": 8192}}
    old = {"doc": "a.pdf", "page": 3, "text": "old"}  # written before these were stored
    rows = [old, {**old, **now, "model": "m1"}, {**old, **now, "page": 4, "text": "new"}]
    assert saved_descriptions(rows, now) == {("a.pdf", 4): "new"}

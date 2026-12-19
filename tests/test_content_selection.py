from src.processing.content import select_content


def test_prefix_sampling_preserves_existing_behavior() -> None:
    content = "0123456789" * 100

    assert select_content(content, 500, "prefix") == content[:500]


def test_head_middle_tail_sampling_preserves_article_ending() -> None:
    content = "A" * 1000 + "MIDDLE-MARKER" + "B" * 1000 + "ENDING-MARKER"

    selected = select_content(content, 600, "head-middle-tail")

    assert len(selected) <= 600
    assert selected.startswith("[Opening excerpt]")
    assert "MIDDLE-MARKER" in selected
    assert selected.endswith("ENDING-MARKER")


def test_head_middle_tail_sampling_does_not_repeat_text_near_budget() -> None:
    max_chars = 16000
    content = "".join(chr(0xF0000 + index) for index in range(max_chars + 1))

    selected = select_content(content, max_chars, "head-middle-tail")

    opening, rest = selected.split("\n\n[Middle excerpt]\n")
    middle, closing = rest.split("\n\n[Closing excerpt]\n")
    opening = opening.removeprefix("[Opening excerpt]\n")
    text = opening + middle + closing
    repeated_chars = len(text) - len(set(text))
    assert repeated_chars == 0
    assert len(selected) == max_chars
    assert content.startswith(opening)
    assert content.endswith(closing)

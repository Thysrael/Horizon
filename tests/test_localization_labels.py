"""Fixed interface labels: every language must define the full English key set."""

from src.ai.localization import LABELS, get_labels


def test_every_language_defines_the_english_key_set():
    en_keys = frozenset(LABELS["en"])
    for language, labels in LABELS.items():
        assert frozenset(labels) == en_keys, f"{language} does not match the en key set"


def test_get_labels_returns_german_labels():
    labels = get_labels("de")
    assert labels is not LABELS["en"], "get_labels('de') fell back to English: 'de' is missing from LABELS"
    assert frozenset(labels) == frozenset(LABELS["en"])
    assert labels["block_title"] == "**「{title}」**"
    assert "{selected}" in labels["selected_items"] and "{total}" in labels["selected_items"]
    assert "{selected}" in labels["overview_selected"] and "{total}" in labels["overview_selected"]


def test_get_labels_is_case_insensitive():
    assert get_labels("DE")["header"] == get_labels("de")["header"]

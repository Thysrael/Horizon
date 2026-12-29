from string import Formatter

from src.ai.localization import LABELS, get_labels, is_rtl


def _fields(value):
    return {part[1] for part in Formatter().parse(value) if part[1] is not None}


def test_punjabi_labels_match_english_keys_and_fields():
    english = LABELS["en"]
    punjabi = get_labels("pa")
    assert set(punjabi) == set(english)
    for key in english:
        assert _fields(punjabi[key]) == _fields(english[key]), key


def test_punjabi_labels_are_selected_case_insensitively():
    assert get_labels("PA") is LABELS["pa"]
    assert get_labels("pa") is not LABELS["en"]
    assert not is_rtl("pa")

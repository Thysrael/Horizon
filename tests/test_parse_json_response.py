import json

from src.ai.utils import parse_json_response


def test_skips_brace_text_before_the_json_object():
    response = 'Scores use the scale {0-10}. Result:\n{"score": 7, "reason": "solid"}'

    assert parse_json_response(response) == {"score": 7, "reason": "solid"}


def test_ignores_braces_inside_json_strings():
    response = (
        'Here is the result: {"summary": "closes the } in parse()", "score": 4}\n'
        "Template used: {title}"
    )

    assert parse_json_response(response) == {
        "summary": "closes the } in parse()",
        "score": 4,
    }


def test_extracts_object_after_prose():
    assert parse_json_response('Sure! {"duplicates": []} Done.') == {"duplicates": []}


def test_fenced_object_takes_precedence_over_example_in_prose():
    for fence in ("```json", "```JSON", "```Json", "``` json", "```"):
        response = 'Example: {"score": 1}\n' + fence + '\n{"score": 7}\n```'
        assert parse_json_response(response) == {"score": 7}


def test_json_fence_info_string_accepts_case_and_spacing():
    answer = '{"score": 9, "reason": "final", "summary": "Final"}'
    for fence in ("```json", "```JSON", "```Json", "``` json"):
        assert parse_json_response(f"{fence}\n{answer}\n```") == {
            "score": 9,
            "reason": "final",
            "summary": "Final",
        }


def test_answer_after_reasoning_wins_over_a_draft_in_it():
    for draft in ('{"score": 5}', '```json\n{"score": 5}\n```'):
        for answer in ('{"score": 9}', '```json\n{"score": 9}\n```', '```JSON\n{"score": 9}\n```'):
            for response in (
                f"\n<think>\nMaybe {draft}?\n</think>\n\n{answer}",
                f"<think>Maybe {draft}?</think>{answer}",
                f"Maybe {draft}?\n</think>\n\n{answer}",
                f"<think>First</think>\n<think>Maybe {draft}?\n</think>\n{answer}",
            ):
                assert parse_json_response(response) == {"score": 9}


def test_draft_is_not_used_when_the_answer_is_cut_off():
    assert parse_json_response('Maybe {"score": 5}?\n</think>\n{"score": 9, "reason": "cut') is None
    assert parse_json_response('<think>Maybe {"score": 5}? But') is None


def test_think_tags_inside_the_answer_are_kept():
    value = {"summary": "Models put <think>notes</think> first", "details": {"score": 1}}
    answer = json.dumps(value)
    for response in (answer, f"```json\n{answer}\n```", f"Result: {answer}", f"<think>x</think>\n{answer}"):
        assert parse_json_response(response) == value


def test_quoted_backticks_inside_a_raw_object_are_kept():
    value = {"summary": "use ```json here", "score": 4}
    assert parse_json_response(f"Result: {json.dumps(value)}") == value


def test_rejects_non_object_json_even_when_fenced():
    for value in ('[{"score": 7}]', 'true', '"text"'):
        assert parse_json_response(value) is None
        for fence in ("```json", "```JSON", "```Json", "``` json", "```"):
            assert parse_json_response(f"{fence}\n{value}\n```") is None

import json

from src.ai.utils import parse_json_response

FENCES = ("```json", "```JSON", "```Json", "``` json", "```")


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
    answer = {"score": 9, "reason": "final", "summary": "Final"}
    for fence in FENCES:
        block = f"{fence}\n{json.dumps(answer)}\n```"
        assert parse_json_response(block) == answer
        assert parse_json_response('Example: {"score": 1}\n' + block) == answer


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
        for fence in FENCES:
            assert parse_json_response(f"{fence}\n{value}\n```") is None


def test_consecutive_inline_reasoning_blocks_never_supply_the_answer():
    draft = '<think>first</think><think>draft {"score": 2}</think>'
    assert parse_json_response(draft + '{"score": 9}') == {"score": 9}
    assert parse_json_response(draft) is None
    assert parse_json_response('<think>first</think> <think>{"score": 2}') is None


def test_truncated_object_does_not_promote_a_complete_nested_object():
    partial = '{"details": {"score": 3}, "summary": "cut'
    for response in (partial, "Result: " + partial, "```json\n" + partial, '{"items":[{"score": 3}]'):
        assert parse_json_response(response) is None
    assert parse_json_response('Result: {"details": {"score": 3}}') == {"details": {"score": 3}}


def test_array_elements_are_never_used_as_the_answer():
    for response in (
        'Result: [{"score": 1}, {"score": 9}]',
        '[{"score": 1},',
        'Result: [null, {"score": 1}',
        '```json\n[[{"score": 1}]\n```',
    ):
        assert parse_json_response(response) is None


def test_bracketed_prose_before_an_object_is_allowed():
    for prefix in ("[analysis]", "See [1]", "Scores [0-10]"):
        assert parse_json_response(prefix + ' {"score": 9}') == {"score": 9}


def test_complete_example_array_is_skipped_before_standalone_answer():
    response = 'Example: [{"score": 1, "note": "]"}, [{"score": 2}]] Answer: {"score": 9}'
    assert parse_json_response(response) == {"score": 9}


def test_ambiguous_openings_do_not_expose_nested_answers():
    for prefix in ('["]", ', '[draft ', '{draft ', '[draft [1] ', '{"note": "}", '):
        assert parse_json_response(prefix + '{"score": 1}') is None

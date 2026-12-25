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
    for fence in ("```json", "```"):
        response = 'Example: {"score": 1}\n' + fence + '\n{"score": 7}\n```'
        assert parse_json_response(response) == {"score": 7}


def test_rejects_non_object_json_even_when_fenced():
    for value in ('[{"score": 7}]', 'true', '"text"'):
        assert parse_json_response(value) is None
        assert parse_json_response(f"```json\n{value}\n```") is None
        assert parse_json_response(f"```\n{value}\n```") is None

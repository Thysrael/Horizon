import argparse

import pytest

from src.cli.arguments import add_data_dir_arguments, add_log_level_argument


def _parser(*builders) -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser()
    for builder in builders:
        builder(parser)
    return parser


@pytest.mark.parametrize(
    "args, expected",
    [([], "WARNING"), (["-l", "info"], "INFO"), (["--log-level", "dEbUg"], "DEBUG")],
)
def test_log_level(args, expected):
    assert _parser(add_log_level_argument).parse_args(args).log_level == expected


def test_log_level_rejects_unknown_value():
    with pytest.raises(SystemExit):
        _parser(add_log_level_argument).parse_args(["--log-level", "NOPE"])


@pytest.mark.parametrize(
    ("flags", "expected_data_dir", "expected_config"),
    [
        ([], "data", None),
        (["-d", "/tmp/custom"], "/tmp/custom", None),
        (["--data-dir", "/tmp/custom"], "/tmp/custom", None),
        (["-c", "/tmp/custom.json"], "data", "/tmp/custom.json"),
        (["--config", "/tmp/custom.json"], "data", "/tmp/custom.json"),
    ],
)
def test_data_dir_arguments(flags, expected_data_dir, expected_config):
    args = _parser(add_data_dir_arguments).parse_args(flags)

    assert args.data_dir == expected_data_dir
    assert args.config == expected_config


def test_both_helpers_can_be_combined_on_one_parser():
    args = _parser(add_data_dir_arguments, add_log_level_argument).parse_args(
        ["-d", "/tmp/custom", "-c", "/tmp/custom.json", "-l", "error"]
    )

    assert args.data_dir == "/tmp/custom"
    assert args.config == "/tmp/custom.json"
    assert args.log_level == "ERROR"

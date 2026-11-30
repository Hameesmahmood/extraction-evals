import pytest

from extraction_evals.cli import COMMANDS, main, parser


def test_every_planned_command_exists():
    for name in COMMANDS:
        assert parser().parse_args([name]).command == name


def test_offline_is_accepted_by_run_and_report():
    assert parser().parse_args(["run", "--offline"]).offline
    assert parser().parse_args(["report", "--offline"]).offline


def test_an_unbuilt_command_says_so_and_fails(capsys):
    assert main(["generate"]) == 2
    assert "Tuesday" in capsys.readouterr().out


def test_an_unknown_command_is_rejected():
    with pytest.raises(SystemExit):
        parser().parse_args(["train"])

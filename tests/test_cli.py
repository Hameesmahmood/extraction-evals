import pytest

from extraction_evals import cli
from extraction_evals.cli import PENDING, main, parser


def test_every_command_exists():
    for name in ("generate", "baseline", *PENDING):
        assert parser().parse_args([name]).command == name


def test_offline_is_accepted_by_run_and_report():
    assert parser().parse_args(["run", "--offline"]).offline
    assert parser().parse_args(["report", "--offline"]).offline


def test_an_unbuilt_command_says_so_and_fails(capsys):
    assert main(["report"]) == 2
    assert "Thursday" in capsys.readouterr().out


def test_an_unknown_command_is_rejected():
    with pytest.raises(SystemExit):
        parser().parse_args(["train"])


def test_baseline_without_documents_says_how_to_make_them(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(cli, "DATA", tmp_path)
    assert main(["baseline", "--set", "dev"]) == 1
    assert "generate" in capsys.readouterr().out

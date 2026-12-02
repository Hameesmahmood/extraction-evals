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


def test_an_offline_run_with_misses_writes_no_manifest(tmp_path, monkeypatch, capsys):
    import shutil
    from pathlib import Path

    from extraction_evals.generate import generate_set

    root = Path(__file__).parent.parent
    shutil.copytree(root / "prompts", tmp_path / "prompts")
    shutil.copy(root / "prices.toml", tmp_path / "prices.toml")
    monkeypatch.chdir(tmp_path)
    generate_set(tmp_path / "data" / "dev", seed=4, count=2)
    assert main(["run", "--model", "haiku", "--set", "dev", "--offline"]) == 1
    assert "no manifest written" in capsys.readouterr().out
    assert not (tmp_path / "results").exists()


def test_a_paid_run_without_a_key_stops_before_calling(tmp_path, monkeypatch, capsys):
    import shutil
    from pathlib import Path

    from extraction_evals.generate import generate_set

    root = Path(__file__).parent.parent
    shutil.copytree(root / "prompts", tmp_path / "prompts")
    shutil.copy(root / "prices.toml", tmp_path / "prices.toml")
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    generate_set(tmp_path / "data" / "dev", seed=4, count=2)
    assert main(["run", "--model", "haiku", "--set", "dev", "--dry-run"]) == 1
    assert "ANTHROPIC_API_KEY isn't set" in capsys.readouterr().out

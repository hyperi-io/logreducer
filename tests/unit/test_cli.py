"""Unit tests for the typer CLI (entry point ``logreducer.cli:main``).

Drives the real console-script entry point with a patched argv, so the typer
wiring, source dispatch, and error paths are all exercised.
"""

import gzip
import io
import json
import sys
import tempfile

import pytest

from logreducer import cli


def _run_cli(monkeypatch, argv: list[str]) -> int:
    """Invoke the CLI as if from the shell; return its exit code."""
    monkeypatch.setattr(sys, "argv", ["logreducer", *argv])
    with pytest.raises(SystemExit) as exc:
        cli.main()
    code = exc.value.code
    return 0 if code is None else int(code)


def test_cli_version(monkeypatch, capsys):
    assert _run_cli(monkeypatch, ["--version"]) == 0
    assert "logreducer version" in capsys.readouterr().out


def test_cli_reduce_file(monkeypatch, capsys, small_log_file):
    assert _run_cli(monkeypatch, [str(small_log_file)]) == 0
    assert capsys.readouterr().out.strip()  # produced reduced lines


def test_cli_reduce_to_output_file(monkeypatch, small_log_file, tmp_path):
    out_file = tmp_path / "reduced.log"
    assert _run_cli(monkeypatch, [str(small_log_file), "-o", str(out_file)]) == 0
    assert out_file.exists()
    assert out_file.read_text().strip()


def test_cli_stats(monkeypatch, capsys, small_log_file):
    assert _run_cli(monkeypatch, [str(small_log_file), "--stats"]) == 0
    err = capsys.readouterr().err
    assert "Reduction:" in err


def test_cli_metadata_json_emits_valid_json(monkeypatch, capsys, small_log_file):
    """--metadata --format json prints parseable JSON to stdout.

    Regression: the config dict held OutputFormat enum members, so json.dumps
    of the metadata result raised TypeError after all the processing work.
    """
    assert _run_cli(monkeypatch, [str(small_log_file), "--metadata", "--format", "json"]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert set(payload) == {"lines", "stats", "config"}
    # Enum config values are serialised to their string .value, not a repr.
    assert payload["config"]["output_format"] == "json"


def test_cli_estimate_prints_to_stdout(monkeypatch, capsys, small_log_file):
    """--estimate is the command's product and must reach stdout.

    Regression: the estimate went through the library logger, which is disabled
    unless --log is passed, so the installed entry point printed nothing.
    """
    assert _run_cli(monkeypatch, [str(small_log_file), "--estimate"]) == 0
    out = capsys.readouterr().out
    assert "Processing strategy:" in out
    assert "Expected output lines:" in out


@pytest.mark.parametrize("compress", [bytes, gzip.compress])
@pytest.mark.parametrize("extra", [[], ["--estimate"], ["--target-rows", "2"]])
def test_cli_dash_reads_standard_input(monkeypatch, capsys, small_log_file, tmp_path, compress, extra):
    """A pipe reduces to the same lines as the file, and its spool file is gone afterwards."""
    assert _run_cli(monkeypatch, [str(small_log_file), *extra]) == 0
    from_file = capsys.readouterr().out

    spool_dir = tmp_path / "spool"
    spool_dir.mkdir()
    monkeypatch.setattr(tempfile, "tempdir", str(spool_dir))
    stdin = io.TextIOWrapper(io.BytesIO(compress(small_log_file.read_bytes())))
    monkeypatch.setattr(sys, "stdin", stdin)

    assert _run_cli(monkeypatch, ["-", *extra]) == 0
    assert capsys.readouterr().out == from_file
    assert list(spool_dir.iterdir()) == []


def test_cli_missing_input_errors(monkeypatch):
    assert _run_cli(monkeypatch, []) != 0


def test_cli_dsn_requires_query(monkeypatch):
    assert _run_cli(monkeypatch, ["--dsn", "postgresql://user@host/db"]) != 0


def test_cli_kafka_dsn_requires_topic_group(monkeypatch):
    assert _run_cli(monkeypatch, ["--dsn", "kafka://broker:9092"]) != 0


def test_cli_sqlite_dsn_end_to_end(monkeypatch, capsys, tmp_path):
    pytest.importorskip("sqlalchemy")
    from sqlalchemy import create_engine, text

    url = f"sqlite:///{tmp_path / 'logs.db'}"
    engine = create_engine(url)
    with engine.begin() as conn:
        conn.execute(text("CREATE TABLE logs (line TEXT)"))
        conn.execute(
            text("INSERT INTO logs (line) VALUES (:l)"),
            [{"l": f"ERROR request failed shard={i % 3}"} for i in range(30)],
        )
    engine.dispose()

    assert _run_cli(monkeypatch, ["--dsn", url, "--query", "SELECT line FROM logs"]) == 0
    assert capsys.readouterr().out.strip()

    # The DSN can carry a password, so it can come from the environment instead.
    monkeypatch.setenv("LOGREDUCER_DSN", url)
    assert _run_cli(monkeypatch, ["--query", "SELECT line FROM logs"]) == 0
    assert capsys.readouterr().out.strip()


def test_cli_named_file_wins_over_the_environment_dsn(monkeypatch, capsys, small_log_file):
    monkeypatch.setenv("LOGREDUCER_DSN", "postgresql://nobody@127.0.0.1:1/none")
    assert _run_cli(monkeypatch, [str(small_log_file)]) == 0
    assert capsys.readouterr().out.strip()


def _sqlite_url_with_logs(tmp_path):
    from sqlalchemy import create_engine, text

    url = f"sqlite:///{tmp_path / 'logs.db'}"
    engine = create_engine(url)
    with engine.begin() as conn:
        conn.execute(text("CREATE TABLE logs (line TEXT)"))
        conn.execute(
            text("INSERT INTO logs (line) VALUES (:l)"),
            [{"l": f"ERROR request failed shard={i % 4}"} for i in range(200)],
        )
    engine.dispose()
    return url


def test_cli_sample_over_sqlite(monkeypatch, capsys, tmp_path):
    pytest.importorskip("sqlalchemy")
    url = _sqlite_url_with_logs(tmp_path)
    assert _run_cli(monkeypatch, ["--dsn", url, "--query", "SELECT line FROM logs", "--sample", "0.5"]) == 0
    assert capsys.readouterr().out.strip()


def test_cli_target_rows_over_sqlite(monkeypatch, capsys, tmp_path):
    pytest.importorskip("sqlalchemy")
    url = _sqlite_url_with_logs(tmp_path)
    rc = _run_cli(
        monkeypatch,
        ["--dsn", url, "--query", "SELECT line FROM logs", "--target-rows", "2", "--max-fetches", "5"],
    )
    assert rc == 0
    assert capsys.readouterr().out.strip()


def test_cli_sample_rejected_for_kafka(monkeypatch):
    # Kafka has no sampling; --sample with a kafka:// dsn is a usage error.
    rc = _run_cli(
        monkeypatch,
        ["--dsn", "kafka://broker:9092", "--topic", "t", "--group", "g", "--sample", "0.5"],
    )
    assert rc != 0

"""Unit tests for the Source abstraction - the IO-agnostic input seam."""

import bz2
import gzip
import io
import lzma
import os
import zipfile
from compression import zstd
from pathlib import Path

import pytest

from logreducer import FileSource, LogReducer, Source


def test_list_is_a_source():
    """A plain list of str satisfies the Source protocol (re-iterable)."""
    assert isinstance(["a", "b", "c"], Source)


def test_reduce_in_memory_list():
    """reduce() works on an in-memory list - no file, no IO of any kind."""
    reducer = LogReducer(level="standard", mode="pattern")
    source = [f"ERROR request {i} failed timeout" for i in range(200)]
    result = reducer.reduce(source)
    assert isinstance(result, list)
    assert 0 < len(result) < len(source)
    assert all(isinstance(line, str) for line in result)


def test_reduce_list_stats_have_no_file_size():
    """Non-file sources report input_lines but no byte size / rate."""
    reducer = LogReducer(level="standard", mode="pattern")
    reducer.reduce(["one", "two", "three", "one", "two"])
    stats = reducer.stats
    assert stats["input_lines"] == 5
    assert stats["input_size_mb"] is None
    assert stats["processing_rate_mb_per_sec"] is None


def test_reduce_return_metadata_dict():
    reducer = LogReducer(level="standard", mode="pattern")
    out = reducer.reduce(["x", "y", "x"], return_metadata=True)
    assert isinstance(out, dict)
    assert set(out) == {"lines", "stats", "config"}


def test_filesource_is_reiterable(small_log_file, sample_log_lines):
    """FileSource yields the same lines on every pass (it re-opens the file)."""
    source = FileSource(str(small_log_file))
    first = list(source)
    second = list(source)
    assert first == second
    assert first == [line.strip() for line in sample_log_lines]


def test_filesource_size_bytes(small_log_file):
    source = FileSource(str(small_log_file))
    assert source.size_bytes == Path(small_log_file).stat().st_size


def test_filesource_size_bytes_missing(tmp_path):
    source = FileSource(str(tmp_path / "does-not-exist.log"))
    assert source.size_bytes is None


def test_reduce_rejects_one_shot_generator():
    """A bare generator is one-shot; the count pass would drain it - reject it."""
    reducer = LogReducer(level="standard", mode="pattern")
    generator = (line for line in ["a", "b", "c"])
    with pytest.raises(TypeError, match="re-iterable"):
        reducer.reduce(generator)


def test_reduce_rejects_a_bare_string():
    """A path or blob passed by mistake would be reduced one character at a time."""
    with pytest.raises(TypeError, match="process_file"):
        LogReducer().reduce("app.log")


@pytest.mark.skipif(not hasattr(os, "mkfifo"), reason="needs POSIX named pipes")
def test_filesource_rejects_a_pipe(tmp_path):
    """The count pass would drain a pipe and the processing pass would find it empty."""
    fifo = tmp_path / "feed"
    os.mkfifo(fifo)
    with pytest.raises(ValueError, match="not a regular file"):
        FileSource(fifo)


def test_filesource_rejects_a_directory(tmp_path):
    with pytest.raises(ValueError, match="not a regular file"):
        FileSource(tmp_path)


def _zip(*files: bytes) -> bytes:
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.mkdir("job")
        for number, body in enumerate(files):
            archive.writestr(f"job/{number}.txt", body)
    return out.getvalue()


@pytest.mark.parametrize("compress", [gzip.compress, bz2.compress, lzma.compress, zstd.compress, _zip])
def test_filesource_decompresses_by_content_not_name(tmp_path, compress):
    """A rotated log read as text is binary junk, so its first bytes decide, whatever its name."""
    path = tmp_path / "app.log.1"
    path.write_bytes(compress(b"first line\ncaf\xe9 ok\n"))
    source = FileSource(path)

    assert list(source) == list(source) == ["first line", "caf\ufffd ok"]


def test_filesource_reads_every_file_in_a_zip(tmp_path):
    """A last line with no newline stays apart from the next file's first line."""
    path = tmp_path / "logs.zip"
    path.write_bytes(_zip(b"one\ntwo", b"", b"three\n" * 100_000))

    assert list(FileSource(path)) == ["one", "two", *["three"] * 100_000]


def test_filesource_reports_a_truncated_zip(tmp_path):
    path = tmp_path / "logs.zip"
    path.write_bytes(_zip(b"line\n" * 1000)[:-12])

    with pytest.raises(zipfile.BadZipFile):
        list(FileSource(path))


def test_filesource_reports_a_truncated_compressed_file(tmp_path):
    path = tmp_path / "app.log.gz"
    path.write_bytes(gzip.compress(b"line\n" * 1000)[:-12])

    with pytest.raises(EOFError):
        list(FileSource(path))


def test_filesource_keeps_invalid_utf8_visible(tmp_path):
    """Undecodable bytes become U+FFFD instead of vanishing and gluing tokens together."""
    path = tmp_path / "latin1.log"
    path.write_bytes(b"caf\xe9 ok\nsecond line\n")

    assert list(FileSource(path)) == ["caf\ufffd ok", "second line"]

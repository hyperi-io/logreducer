"""Input sources for logreducer.

logreducer is a pure reduction engine over an abstraction: its input is any
RE-ITERABLE iterable of ``str`` lines - a "source". ``__iter__`` must return a
FRESH iterator each call, because some reduction modes make more than one pass
over the input (hybrid reads it twice). A ``list[str]``, or a class whose
``__iter__`` re-opens the underlying stream, satisfies this; a bare generator
does not.

The package does not own connections or the loading path. An application can
hand the reducer its own iterable - a database cursor, a Kafka consumer, an
open file - and the reducer never manages that IO. The adapters here are thin
conveniences for the CLI and quick use: ``FileSource`` is built in; SQL /
ClickHouse / Kafka sources live behind optional extras (see the sql, clickhouse
and kafka submodules).
"""

from __future__ import annotations

import os
from collections.abc import Iterable, Iterator, Sequence
from typing import Any, Protocol, runtime_checkable

from .memory import MemoryMonitor, StreamingProcessor
from .patterns import SevereShapes


def rows_to_lines(rows: Iterable[Sequence[Any]]) -> Iterator[str]:
    """Yield the first column of each row as a stripped, non-empty line.

    The shared row -> line convention for the DB adapters (SQL, ClickHouse):
    NULLs and blank lines are skipped, matching FileSource semantics, so the
    same data reduces identically whichever source it arrives through.
    """
    for row in rows:
        value = row[0]
        if value is None:
            continue
        line = str(value).strip()
        if line:
            yield line


@runtime_checkable
class Source(Protocol):
    """A re-iterable stream of log lines.

    Any object whose ``__iter__`` yields ``str`` and can be iterated more than
    once is a valid source - a plain ``list[str]`` included.
    """

    def __iter__(self) -> Iterator[str]: ...


class FileSource:
    """Stream stripped, non-empty lines from a text file, or from a gzip, bzip2, xz, zstd or zip one.

    Re-iterable and memory-aware: each iteration re-opens the file and streams
    it through the constant-memory strategy (full / chunked / reservoir-sampled
    by size), so the reducer can make multiple passes without loading the file.

    Attributes:
        severe_shapes: One severe line per shape, from every line the latest pass read,
            including the ones that pass sampled away.
        max_severe_shapes: Shapes ``severe_shapes`` keeps. ``None`` keeps every shape.
            ``LogReducer.reduce`` lowers it to the reducer's own cap.
    """

    def __init__(
        self, path: str | os.PathLike[str], *, max_memory_gb: float = 1.0, max_severe_shapes: int | None = None
    ) -> None:
        self.path = os.fspath(path)
        self.max_severe_shapes = max_severe_shapes
        # A pipe or device can be read once, but reduce() reads a source more than
        # once, so the second pass would see nothing and return an empty result.
        if os.path.exists(self.path) and not os.path.isfile(self.path):
            raise ValueError(
                f"{self.path!r} is not a regular file. A pipe or device cannot be re-read, "
                "so write it to a file first. The logreducer command reads standard input as '-'."
            )
        self._processor = StreamingProcessor(MemoryMonitor(max_memory_gb))
        self.severe_shapes = SevereShapes(max_severe_shapes)

    def __iter__(self) -> Iterator[str]:
        # A fresh tap per pass: it sees every line of the file, however the pass samples.
        self.severe_shapes = SevereShapes(self.max_severe_shapes)
        return self._processor.read_file_streaming(self.path, self.severe_shapes.add)

    @property
    def size_bytes(self) -> int | None:
        """File size in bytes, or None if it cannot be determined."""
        try:
            return os.path.getsize(self.path)
        except OSError:
            return None

    def __repr__(self) -> str:
        return f"FileSource({self.path!r})"

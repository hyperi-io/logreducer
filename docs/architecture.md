# logreducer architecture

logreducer reads a log more than once and returns a few examples of each kind of line, or the outliers, or both. The engine does no IO, so your application or the CLI hands it lines and takes the result.

```mermaid
flowchart LR
    accTitle: L3 Components -- logreducer
    accDescr: Your logs reach Sources, which hand lines to LogReducer on every pass. LogReducer returns the reduced lines to the caller and can also write them to Sinks.

    logs["Your logs"]

    subgraph lib["logreducer"]
        direction LR
        sources["Sources"]
        core["LogReducer"]
        sinks["Sinks"]
    end

    caller["Caller"]

    logs --> sources
    sources --> core
    core --> sinks
    core --> caller

    classDef default fill:#F8FAFC,stroke:#64748B,stroke-width:1px,color:#0F172A
    classDef ext fill:#EEF0F2,stroke:#6B7280,stroke-width:1px,stroke-dasharray:4 3,color:#1F2937
    classDef group fill:none,stroke:#64748B,stroke-width:1px,stroke-dasharray:2 4
    class logs,caller ext
    class lib group
```

*Figure 1. L3 Components -- logreducer. Caller is the application or CLI that called `reduce()`.* Up: top of logreducer. Down: [L4 Detail -- Reduction pipeline](../README.md#how-it-works), [L4 Detail -- Choosing a mode](../README.md#how-it-works), [L4 Detail -- Sources and sinks](library-guide.md#sources-and-sinks), [L4 Detail -- Collecting a target](library-guide.md#collecting-a-target-number-of-lines).

## How data flows

1. The caller passes a source to `reduce()`. Any object that yields `str` lines and can be read again is one, a `list[str]` included.
2. A first pass counts the lines for the reduction ratio and sets the severe ones aside.
3. A second pass runs the mode's steps on the rest. Pattern and anomaly mode drop exact duplicates first.
4. Hybrid mode reads the source a third time for its anomaly pass.
5. The reduced lines go back to the caller, and to a sink when one is given.

## Components

The parts inside Figure 1's boundary, each open to your objects except the core:

| Part | Role |
|---|---|
| Sources | Yield lines from a file, SQL, ClickHouse, Kafka or a list |
| LogReducer | Deduplicate, mine templates, find outliers and rank |
| Sinks | Write the reduced lines to a file, Kafka or your object |

A source has an `__iter__`, and a sink has `write(lines) -> int`. Both are structural protocols, so your object is one without importing logreducer.

## External dependencies

- The core needs no server and no connection. psutil, numpy, scikit-learn and typer are its Python packages.
- The `sql`, `clickhouse` and `kafka` extras add the client for each adapter. The core never imports an adapter module.
- The `enhanced` extra adds fuzzy dedup and faster hashing.

## Deployment variants

- As a CLI, `logreducer` picks a source from the `--dsn` scheme or the file name.
- As a library, your application builds the source. A SQL or ClickHouse source borrows your client, or opens one from a DSN and closes it with the source.
- Inside a larger application, inject a `BigDialConfig` from your config, or call `BigDialConfig.from_env(prefix, fallback)`. Keyword arguments win over both.
- Logging is off by default. With `enable_logging=True` and no `log_file`, records go through your application's handlers. To take your application's level as well, call `setup_logging(enable=True, own_sinks=False)` after you build the reducer.

## Design considerations

### Memory

Pattern mode streams. Its peak is the dedup cache, the fuzzy index, the template store and the results of evicted templates, and none of them grows with the number of unique lines. The fuzzy index is the largest, and `dedup_cache_size` limits it.

- Severe lines are the exception. One line is kept for each distinct ERROR, FATAL or CRITICAL message once its numbers, addresses and IDs are masked, up to `max_severe_shapes` (`max_patterns` when unset).
- Temporal mode doesn't stream. It holds every line and a parsed entry for each, and ignores `max_memory_gb`.
- Anomaly mode can't stream, because Isolation Forest needs its rows at once. `anomaly_max_rows` samples them, 10,000 by default, which trades recall for a bounded matrix.
- A memory ceiling above 70% of available RAM is lowered with a warning.

### Speed

Drain3 compares a line with every template at the leaf it reaches, so time grows with the square of the template count when lines share no tokens. `max_leaf_clusters` limits that to the templates that last took a line, 128 by default.

### The same answer twice

A source is read more than once, so each pass has to see the same lines. The anomaly sample, the normal-context sample and a sampled `FileSource` use a fixed seed. A SQL sample is reproducible when you pass `sample_seed`, and ClickHouse `SAMPLE` is without one.

SQLite has no seedable random function, so a seeded sample raises `SamplingNotSupported`. `reduce_to_target` wants fresh rows each round, so a database draws its batch unseeded. Any other source is seeded when you pass `seed`.

### Counts that are approximate

`input_lines` and the reduction ratio come from the counting pass. For a file sampled because of its size, both describe the sample. `estimate_processing` reads the file's size and never its content.

## Why it's built this way

- A random sample drops the rare lines, which are often the ones you want, and keeps thousands of copies of the common one. One example of each kind keeps both.
- A generator passes the type check and is empty on the second pass. `reduce()` tests `iter(source) is source` and raises `TypeError`, because the result would otherwise be an empty list.
- `SQLSource` runs its query again for each pass, `KafkaSource` reads again from the earliest offset and never commits, and `FileSource` reopens the file.
- `_reset_components()` rebuilds the dedup set, the template miners and the fuzzy index for each run. Without it every line in a second run reads as seen, and hybrid's anomaly pass finds nothing.
- An evicted template keeps its result while it can still make the `max_patterns` cut. The output is the same as ranking every template ever seen.
- An unknown config keyword raises, because a dropped one is tuning that does nothing.
- The database adapters take the first column and skip NULLs and blank lines, as `FileSource` skips blank lines. The same lines in the same order reduce the same way from any of them.
- `reduce_to_target` reports why it stopped: target, exhausted, max_fetches, plateau or memory. A plateau and a met target say different things about the answer.

## Diagram map

- Figure 1, L3 Components -- logreducer
  - [L4 Detail -- Reduction pipeline](../README.md#how-it-works)
  - [L4 Detail -- Choosing a mode](../README.md#how-it-works)
  - [L4 Detail -- Sources and sinks](library-guide.md#sources-and-sinks)
  - [L4 Detail -- Collecting a target](library-guide.md#collecting-a-target-number-of-lines)

## What's next

- [Library guide](library-guide.md): sampling, memory, custom sources and sinks, and configuration
- [Contributing](../CONTRIBUTING.md#context): how to work in the repository

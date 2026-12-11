# Contributing

This guide covers this repository, which is licensed Apache-2.0 or MIT as its LICENSE file says.

## Issues

- Pick the form that fits: bug report, feature request or task. A maintainer triages it, so leave labels alone.
- Search open and closed issues first. Add to an existing one rather than opening a duplicate.
- Security problems never go in a public issue. Follow the [security policy](https://github.com/hyperi-io/.github/blob/main/.github/SECURITY.md).

## Pull requests

1. Open or find the issue first. One issue, one pull request. No drive-by changes alongside it.
2. Fork and branch from `main`. Members of the organisation branch in the repository itself.
3. Name the issue it fixes, as in `Fixes #NNN`.
4. Title it as a Conventional Commit, such as `fix: handle an empty config file`. A squash merge uses the title as the commit subject.
5. The type sets the release. `fix:` ships a patch and `feat:` a minor, and most changes are `fix:`. Leave versions, tags and the changelog alone, because CI writes them.
6. Don't add a dependency unless the issue asked for one.
7. Run the repository's own checks before you push. Repositories with a `.hyperi-ci.yaml` use `hyperi-ci check`. Read the workflow files too, as some repos add their own steps.

In repositories that use hyperi-ci, pull requests from forks skip CI and every check reads as passed. A maintainer runs the full checks before merging.

## Tests

Change the fewest tests that prove the fix, in this order.

1. Run the existing tests and find the one that should have caught it.
2. Amend that test, or add a case to its table.
3. Write a new test only when nothing existing covers the behaviour.

Test the failure cases, not only the happy path: bad input, empty input, the boundary. Test data is made up or scrubbed. No real hostnames, addresses, tokens, customer names or log lines.

## Using AI tools

You can use AI tools here. Most of us do. But a person opens the issue or pull request, and that person answers for every line of it. So leave AI attribution out: no co-author trailer and no tool named in the change. An agent never files, comments or pushes on its own.

Agents get the cause wrong far more often than they get the code wrong. They see a symptom, find something nearby that looks guilty, and fix that. So whether you are a person or an agent, the rules below are the same.

**Reproduce a bug first.** Run it on the latest release or `main`, and write down the version or commit you ran. If you can't reproduce it, say so.

**Write the root cause out step by step.** From the input to the wrong output, one step a line, each pointing at a file and line or a command you ran. "Probably a race in X" is a guess, not a cause.

**Keep facts and guesses apart.** Facts are things you ran or read, with the output. Guesses are labelled as guesses, with how confident you are and what result would prove them wrong.

**Review your own change before anyone else sees it.** Assume it is wrong. Re-read the diff and every caller of every function you changed, then run the checks again. With an agent, start a fresh session for this, so it isn't marking its own homework.

**Don't push straight away.** Open the pull request only once the cause is written out, the checks pass and the review is done. A draft pull request is fine for asking a question.

Pull requests that skip these get closed without review. Not personal. Reviewer time is the scarce part.

## Licence

Your contribution is licensed under this repository's LICENSE, the same terms everyone receives it under. Section D.6 of GitHub's Terms of Service says so for any licence, and section 5 of the Apache License 2.0 says it again for an Apache repository. There is no sign-off and no contributor agreement to sign.

## Setup and checks

logreducer uses [uv](https://docs.astral.sh/uv/) for dependency management. There is no Makefile, and the local gate is the one CI runs:

```bash
git clone https://github.com/hyperi-io/logreducer.git
cd logreducer
uv sync --all-extras   # core + ALL extras (enhanced/sql/clickhouse/kafka) + the dev group
hyperi-ci check        # lint, types, security, tests
```

To run its tools one at a time, see the command list under Context below.

## Test layout

- `tests/unit/` - fast, server-free (SQLite and the corpora, no mocks of
  internal code). `tests/integration/` - marked `integration`, run against
  running services. `tests/testdata/` holds gzipped, PII-cleansed slices of
  public log datasets (see its README for provenance and the rebuild tool).
- ClickHouse and Kafka come from scalo's shared test services (`scalo.deployment.test_support.pytest_plugin`): one container each per run, shared by every xdist worker, or the always-present server the `HYPERI_TEST_*` settings in `.env.example` name. Each test gets a separate database or set of topics, dropped afterwards. Without Docker those tests skip locally and fail in CI.
- PostgreSQL and MySQL are throwaway testcontainers, stopped at the end of the session unless `LOGREDUCER_KEEP_CONTAINERS=1`, and skip without Docker.

## Commits, pull requests and code style

We use [Conventional Commits](https://www.conventionalcommits.org/). Keep the
subject to 50 characters or fewer. Common types: `fix`, `feat`, `docs`,
`refactor`, `perf`, `test`, `chore`, `ci`, `build`.

Versioning and releases are automated - do NOT hand-edit the version.
semantic-release derives the next version from the commit history, then tags,
builds and publishes. Land well-formed commits on a feature branch and
open a pull request to `main`:

1. Branch from `main` (e.g. `fix/memory-leak`, `feat/clickhouse-source`).
2. Make your change with tests, and keep `hyperi-ci check` passing.
3. Open a pull request to `main`.

Code style:

- Python at the `requires-python` floor, [ruff](https://docs.astral.sh/ruff/) formatted at the `line-length` in `pyproject.toml`.
- Fully typed. `mypy` runs strict, so annotate every function you add.
- Australian English in prose, and ASCII only in comments, commit messages and docs.

## Context

Depth: [docs/architecture.md](docs/architecture.md).

### What this is

A reduction engine over an abstraction, plus a CLI on top of it. The core has
no IO dependencies and reduces any re-iterable stream of `str` lines, so it
never owns a connection or a loading path. It is not a log shipper, not a parser,
and not an aggregator front end -- it picks a representative subset of the lines
it is given and drops the rest.

### Where things live

| Path | Holds |
|---|---|
| `src/logreducer/core.py` | `LogReducer` -- the four modes, the multi-pass orchestration, stats, output |
| `src/logreducer/sources.py`, `sinks.py` | the two structural protocols that ARE the integration surface, plus `FileSource` and `FileSink` |
| `src/logreducer/sql.py`, `clickhouse.py`, `kafka.py` | the optional adapters, one extra each |
| `src/logreducer/patterns.py`, `anomaly.py`, `temporal.py` | Drain3 mining and fuzzy dedup, Isolation Forest, time-window grouping |
| `src/logreducer/template_mining.py` | the Drain template miner, derived from Drain3 (credited under License) |
| `src/logreducer/memory.py` | `MemoryMonitor`, `BoundedDeduplicator`, the file read strategies |
| `src/logreducer/sampling.py`, `target.py` | dialect-aware SQL sampling, and the `reduce_to_target` batch loop |
| `src/logreducer/config.py` | `BigDialConfig`, the level presets, the `from_env` cascade |
| `src/logreducer/cli.py` | the `logreducer` entry point, dispatching on the `--dsn` scheme |
| `tests/unit/`, `tests/integration/` | server-free, and `integration`-marked against running services |
| `tests/testdata/` | gzipped, PII-cleansed slices of public log datasets, with a manifest and a rebuild tool |

### Commands that prove a change

```bash
uv sync --all-extras
hyperi-ci check        # the canonical local gate -- there is no Makefile
```

Individually: `uv run ruff format`, `uv run ruff check --fix`,
`uv run mypy src/logreducer`, `uv run ty check src/logreducer`,
`uv run pytest -q`, `uv build`. Three ways a passing run misleads:

| It looks like | It is actually |
|---|---|
| `pytest -q` covered the adapters | Nothing is deselected by default -- `addopts` is `-ra -q --strict-markers --strict-config`, so `tests/integration/` is collected and then SKIPS when there is neither a configured endpoint nor Docker. CI sets no env vars, so CI always takes the docker path and a local run may not have |
| the tree tells you the version | It does not. The version in `pyproject.toml` and `VERSION` lags the newest tag and PyPI. semantic-release resolves the version at release time |
| coverage is at the stated floor | `min_coverage` is the gate, not the coverage a run reports. `vulture` is set to `warn`, not fail, because a library's public API reads as unused to dead-code analysis |

### What tends to bite

| Don't | Do | Why |
|---|---|---|
| Hand `reduce()` a bare generator | Hand it an object with an `__iter__` that returns a FRESH iterator each call | `reduce()` counts lines in one pass then re-reads to process, and hybrid reads again. A one-shot iterator is drained by the count and leaves nothing behind, so it raises `TypeError` rather than returning an empty result (`core.py`) |
| Assume a reused `LogReducer` starts clean | Nothing -- `_reset_components()` rebuilds them per run | The dedup seen-set, both Drain3 miners and the fuzzy LSH accumulate per line. Carried into the next run they drop every line as seen and return empty (`core.py`) |
| Share one deduplicator across hybrid's two passes | Rebuild it before the anomaly pass | The pattern pass consumes the seen-set, so the anomaly pass sees everything as seen and no anomalies survive. Hybrid silently degrades to pattern mode (`core.py`) |
| Assume an unknown config keyword is ignored | Read the `ValueError` and fix the name | A silently dropped override means a user's tuning quietly does nothing (`core.py`) |
| Assume every template is the final Drain3 one | Allow for a cluster the `max_clusters` cap evicted | `extract_patterns` re-reads each template from the live cluster once the feed ends, so a varying cluster keeps its `<*>` slots and the priority boost counts them. A cluster LRU-evicted mid-feed is gone by then and keeps the template it had when first seen (`patterns.py`) |
| Hand-edit the version | Land a conventional commit and let semantic-release do it | semantic-release writes `VERSION`, the changelog and the tag from the commit type, so a hand edit is overwritten at the next release |

### Where this sits

One declared edge in `dfe-infra/suite.yaml`.

| Repo | Direction | Kind | Mechanism |
|---|---|---|---|
| dfe-engine | outbound | `python-dep` | dfe-engine declares `logreducer[enhanced]` with a version floor in its `pyproject.toml` and imports it lazily, inside the `smart` and `anomaly` sampler modes: `LogReducer` and `logreducer.clickhouse` in `src/dfe_engine/sampling/service.py`, `logreducer.kafka` in `src/dfe_engine/sampling/kafka_reader.py`. Each release is checked against that floor, then taken with `uv lock --upgrade-package logreducer` and the engine's tests |

`dfe-stack suite --consumer logreducer` returns an empty edge list: no repo in
that graph is something this library depends on. The runtime dependencies
(psutil, numpy, scikit-learn, typer) are packages, declared in
`pyproject.toml`, which is where they belong.

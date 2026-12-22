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

The modules under `src/logreducer/`, then the tests:

| Path | Holds |
|---|---|
| `core.py` | `LogReducer`: the modes, the passes, stats and output |
| `sources.py`, `sinks.py` | The two protocols, `FileSource` and `FileSink` |
| `sql.py`, `clickhouse.py`, `kafka.py` | The adapters, one extra each |
| `patterns.py` | Template mining and fuzzy dedup |
| `anomaly.py`, `temporal.py` | Isolation Forest, and time-window grouping |
| `template_mining.py` | The template miner derived from Drain3 |
| `memory.py` | Memory limits, exact dedup, file read strategies |
| `sampling.py`, `target.py` | SQL sampling, and the `reduce_to_target` loop |
| `config.py` | `BigDialConfig`, the level presets, `from_env` |
| `cli.py` | The `logreducer` command |
| `tests/unit/` | Tests that need no server |
| `tests/integration/` | Corpus and adapter tests, some against running services |
| `tests/testdata/` | Cleansed slices of public log datasets |

### Commands that prove a change

```bash
uv sync --all-extras
hyperi-ci check        # the canonical local gate -- there is no Makefile
```

Individually: `uv run ruff format`, `uv run ruff check --fix`,
`uv run mypy src/logreducer`, `uv run ty check src/logreducer`,
`uv run pytest -q`, `uv build`. Three results mislead:

- `pytest -q` can finish with the adapters untested. An adapter test skips when it has no configured endpoint and no Docker, and the corpus tests beside it still run. CI sets no endpoint, so it uses Docker.
- The version in `pyproject.toml` and `VERSION` lags the newest tag. semantic-release resolves it at release time.
- `min_coverage` is the gate, and not the coverage a run reports. `vulture` warns and never fails, because a library's public API reads as unused.

### What tends to bite

`core.py` holds the first four of these rules, `patterns.py` the fifth:

| Don't | Do | Why |
|---|---|---|
| Hand `reduce()` a bare generator | Hand it an object that returns a fresh iterator each time | Counting would drain it, so `reduce()` raises `TypeError` first |
| Keep analysis state between runs | Leave `_reset_components()` to rebuild it for each run | Every line in the next run reads as seen, and the result is empty |
| Share one deduplicator across hybrid's passes | Rebuild it before the anomaly pass | The anomaly pass finds nothing, and hybrid becomes pattern mode |
| Ignore an unknown config keyword | Raise `ValueError` with its name | The user's tuning does nothing and nobody is told |
| Assume every template is the final one | Allow for a cluster `max_clusters` evicted | It keeps the template it had when first seen |
| Edit the version by hand | Land a conventional commit | semantic-release overwrites it at the next release |

### Where this sits

dfe-engine is the one repo in the suite that uses logreducer. It declares `logreducer[enhanced]` with a version floor in its `pyproject.toml`, and imports it inside its `smart` and `anomaly` sampler modes:

- `src/dfe_engine/sampling/service.py` uses `LogReducer` and `logreducer.clickhouse`.
- `src/dfe_engine/sampling/kafka_reader.py` uses `logreducer.kafka`.

Check each release against that floor, then take it with `uv lock --upgrade-package logreducer` and run the engine's tests.

`dfe-stack suite --consumer logreducer` returns an empty edge list: no repo in
that graph is something this library depends on. The runtime dependencies
(psutil, numpy, scikit-learn, typer) are packages, declared in
`pyproject.toml`, which is where they belong.

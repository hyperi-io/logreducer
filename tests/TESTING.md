# Testing

The general rules are hyperi-ai's testing standard (`standards/universal/testing.md` in hyperi-ai). This page covers what logreducer does on top of them.

Core gives the quick answer, and full is what a release waits on:

| Tier | Runs | Command |
|---|---|---|
| core | Locally, and on every push and PR | `hyperi-ci run test` |
| full | Nightly, and before every release | `hyperi-ci run test --tier full` |

`uv run pytest` runs the core tier too. The nightly run is the `schedule` in `.github/workflows/ci.yml`, and `test.full.required_for_release: true` holds a release for it.

`addopts` deselects nothing, so core and full run the same tests. The full tier is what a release waits on. A test that grows slow enough to move out of core gets a marker and an `addopts -m` deselect, and full still runs it.

ClickHouse and Kafka are the run's shared services from scalo-py's test plugin, loaded in `tests/conftest.py`. That's one container per service per run, shared by every xdist worker, with a database or topics of its own for each test. The images, the naming and the clean-up are scalo-py's, in its `tests/TESTING.md`. `HYPERI_TEST_*` settings point a local run at an existing ClickHouse or Kafka instead.

PostgreSQL and MySQL are throwaway testcontainers, on the images `tests/integration/conftest.py` pins, because the plugin doesn't provide them. Each starts once per session and stops when it ends. `LOGREDUCER_KEEP_CONTAINERS=1` leaves them running, and without Docker those tests skip. Unit tests (`tests/unit/`) use no container.

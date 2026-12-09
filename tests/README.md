# API tests

These pytest tests exercise the Flask API against a real PostGIS database. Testcontainers starts one PostGIS container for the test session; every test gets a separate, newly created database and inserts its own fixture rows. The databases are dropped after each test.

## Requirements

- Python 3.12
- Docker running locally (or an equivalent Docker daemon available to the test process)
- The `no_NO.UTF-8` locale, which the app sets during import (the GitHub Actions workflow generates it)

## Run locally

From the repository root:

```shell
python -m venv venv
source venv/bin/activate
python -m pip install -r dev_requirements.txt
python -m pytest tests
```

The test suite is also run in the GitHub Actions build workflow. The legacy Tavern
scenarios remain under `integration_tests/` as a reference; CI runs only the
PostGIS-backed pytest suite in `tests/`.

## Adding tests

Use the `client` fixture to call the API and the `test_database` fixture to access the isolated test database. Insert only the rows needed by that test. For a test asserting one result, include a near-match or out-of-scope row as well, so the test verifies that the API excludes it.

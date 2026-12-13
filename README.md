# IRL event ticket booking

[![CI](https://github.com/vara-prasad-07/TDD_Kata_incubyte/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/vara-prasad-07/TDD_Kata_incubyte/actions/workflows/ci.yml)

Customers can search events, book seats and cancel eligible bookings. Administrators can manage events, add seats and review bookings.

Start with the [FastAPI and PostgreSQL setup](backend/README.md), then follow the [React setup and screenshots](frontend/README.md). The [API reference](backend/docs/API.md) covers the business rules.

## Continuous integration

[GitHub Actions](https://github.com/vara-prasad-07/TDD_Kata_incubyte/actions/workflows/ci.yml) runs [the CI workflow](.github/workflows/ci.yml) on every push and on pull requests targeting `main`. You can also select **Run workflow** on that page. Each run starts two independent jobs.

| Job | Required checks | Minimum coverage |
| --- | --- | --- |
| Backend | PostgreSQL 16 migration tests, application tests, Ruff lint | 90% of Python statements in `app` and `main.py` |
| Frontend | Vitest, ESLint, Prettier and a Vite production build | 75% of lines in frontend source files |

The backend uses Python 3.11. The database and its test-only password last for one job. CI checks that `TEST_DATABASE_URL` is set before running Pytest because the local fixtures skip database tests when it is missing. Ruff formatting reports existing differences without failing the job. The frontend uses Node.js 24 and installs the versions in the npm lockfile.

The backend job runs a separate **PostgreSQL migrations** step against populated
legacy tables. It tests the maximum booking total, booking and seat retries after
a repeat upgrade, and rollback. The step lists individual tests and saves
`migrations.xml` in `backend-reports`. See the [database upgrade procedure](backend/README.md#upgrade-an-existing-database).

### Read a test report

Open a run and select either job to see test results and coverage in the logs. Under **Artifacts**, download `backend-reports` or `frontend-reports`. Extract the archive and open `coverage/index.html` to inspect individual files. The XML file contains the test results in JUnit format. If a job fails before running tests, check the first failed step in its log.

### Run the checks locally

After configuring a separate PostgreSQL test database in `backend/.env`, run these commands from the repository root in PowerShell.

```powershell
cd backend
python -m pip install -r requirements-dev.txt
python -m pytest -v tests/test_migrations.py --junitxml=reports/migrations.xml
python -m pytest -q -rs --ignore=tests/test_migrations.py --junitxml=reports/pytest.xml --cov=app --cov=main --cov-report=term-missing --cov-report=html:reports/coverage --cov-fail-under=90
python -m ruff check .
cd ../frontend
npm ci
npm run test:ci
npm run lint
npm run build
```

The optional [Chromium integration test](frontend/README.md#test-report) runs separately.

For a new business rule, write a test and verify that it fails for the expected reason. Commit the test, implement the rule, then refactor with the tests passing. Push the commits together to let CI verify the final state while retaining the TDD history.

## My AI Usage

OpenAI Codex helped configure GitHub Actions, measure coverage and check the workflow against the existing test suites. Reviewing the database fixtures with Codex revealed that a missing test database URL could silently skip integration tests. The workflow now checks the URL before running Pytest. Measuring coverage also identified the admin interface as a priority for more tests.

See the [frontend development notes](frontend/README.md#my-ai-usage) and [saved conversations](prompts/) for more context.

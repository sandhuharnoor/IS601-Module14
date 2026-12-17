# Orbit Calculator | IS 601 Module 14

Harnoor Sandhu · New Jersey Institute of Technology

[GitHub](https://github.com/sandhuharnoor/IS601-Module14) · [Actions](https://github.com/sandhuharnoor/IS601-Module14/actions) · [Docker Hub](https://hub.docker.com/r/hsandhu24/is601-module14) · [Reflection](REFLECTION.md)

This project extends [my Module 13 calculator](https://github.com/sandhuharnoor/IS601-Module13) and follows the [Module 14 starter](https://github.com/kaw393939/module14_is601). Each account has its own history. View opens the saved record and Edit can change both its operation and its operands.

## Run locally

Start Docker Desktop with Linux containers and Compose v2. In the project root run

    docker compose up -d --build --wait web

Open [registration](http://localhost:8016/register), [login](http://localhost:8016/login), or [API docs](http://localhost:8016/docs). Port 8016 avoids the Module 12 services. The local PostgreSQL 17 database uses a named volume. Stop the services without deleting that volume with

    docker compose --profile test down

## Check the forms

1. Enter a first and last name, a unique username and a test email such as orbit42@example.com. Use a short password to see the length error.
2. Choose a disposable password with at least eight characters, uppercase, lowercase, a digit and a symbol such as !. Confirm it and submit. Look for the registration success message. Reusing an account should display a duplicate error.
3. Follow Sign in. Try the wrong password to see the invalid credentials message. Use the correct password and confirm the dashboard shows the saved calculation count. Select Division, enter 20, 4 and click Calculate. Check for 5, then add a second entry and reload to browse both.
4. Choose View beside the division. Note its ID. Choose Edit calculation, select Multiplication, enter 7, 6 and save. Reload and check for 42 under the same ID.
5. Return to All calculations and confirm deletion of the edited record. The other entry should remain. Try division by zero and verify that no new record appears.
6. Reload to confirm that the session persists in this tab. Sign out to remove the stored access token. Avoid including credentials, network headers or token values in screenshots.

## API behavior

GET /, /register, /login and /dashboard serve HTML. The original POST /auth/register and /auth/login routes remain available for the course tests. POST requests accept JSON.

| Route | Fields | Result |
| --- | --- | --- |
| POST /register | first_name, last_name, username, email, password, confirm_password | 201 with public profile, 400 for duplicates, 409 for a concurrent conflict |
| POST /login | email, password | 200 with signed tokens, 401 for incorrect credentials |
| GET /calculations | Authorization header with Bearer access token | 200 with the current user's records |
| POST /calculations | type and inputs, e.g. {"type":"division","inputs":[20,4]} | 201 with calculated result |
| GET /calculations/{id} | saved UUID | 200 with details |
| PUT /calculations/{id} | inputs and optionally type | 200 with recomputed result |
| DELETE /calculations/{id} | saved UUID | 204 with no body |

All calculations require a bearer token. Missing credentials return 401. Unknown records and records owned by another account return 404. The server derives ownership from the token.

Pydantic checks the request independently of JavaScript and returns 422 for malformed data. PostgreSQL stores Argon2 password hashes. The browser uses sessionStorage for the access token and discards the refresh token. Scripts on this origin can read sessionStorage. The local single-worker configuration generates fresh signing keys on startup, so sign in again after restarting. Use private database credentials, HTTPS and securely managed signing keys before hosting outside local development.

## Run tests

The tests image installs Chromium and its dependencies. The first build may take several minutes. Only the separate, disposable module14_test database is reset.

    docker compose --profile test run --build --rm tests

This runs the full pytest suite with slow tests and requires 100% Python statement coverage for app. JavaScript behavior is tested in Chromium. To see only the calculation Playwright cases for a screenshot, run

    docker compose --profile test run --build --rm tests python -m pytest -v tests/e2e/test_playwright_auth.py -k bread --no-cov

The browser tests start Uvicorn on a free port. They use generated test accounts and verify registration, login, the authenticated request, reload, logout, invalid fields, duplicate registration, mobile layout and wrong-password handling. The BREAD tests check persistence, cross-account access, invalid input and failed edits. Find the numbered screenshots in test-results after the Docker test run. These files stay out of Git. The optional Redis adapter is mocked in the token tests.

## Deployment

GitHub Actions starts PostgreSQL, installs Playwright and runs the full suite on pushes and pull requests. The browser screenshots are saved as the browser-evidence artifact. The security job builds the runtime image, checks its health and scans it with Trivy for fixable HIGH and CRITICAL findings. On successful pushes to main the deploy job publishes that scanned image with latest and commit tags. Set DOCKERHUB_USERNAME and DOCKERHUB_TOKEN as Actions secrets with write access to the target repository.

After publishing, run the image against the local development database.

    docker compose up -d --wait db
    docker pull hsandhu24/is601-module14:latest
    docker run --rm --network is601-module14_default -p 127.0.0.1:8017:8000 -e DATABASE_URL=postgresql://postgres:localdev@db:5432/module14 hsandhu24/is601-module14:latest

Open http://localhost:8017/login and sign in. Press Ctrl+C to stop this foreground container.

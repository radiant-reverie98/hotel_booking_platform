# CheckInn — AI Hotel Booking Platform

React + Vite frontend scaffold.

## Development

```sh
cd client
npm ci
npm run dev
```

Run `npm run build` to compile production assets.

The original CheckInn design will be implemented in upcoming development.

## Clerk authentication

Copy `client/.env.example` to `client/.env.local` and set
`VITE_CLERK_PUBLISHABLE_KEY` to your Clerk application's publishable key.
Restart Vite after changing it. Never put a Clerk secret key in a Vite environment variable.

In the Clerk dashboard, enable passwordless email verification codes, phone verification codes (if offering SMS), and Google as a social connection. Configure the required sign-up fields to match the form: first name, last name and one identifier. The app uses `/login`, `/register`, and `/sso-callback`. Successful authentication returns to the landing page.

## Partner onboarding

Run the API in a separate terminal from the repository root:

```sh
python -m venv .venv
# Windows PowerShell: .venv\Scripts\Activate.ps1
# macOS/Linux: source .venv/bin/activate
pip install -r server/requirements.txt
# Copy server/.env.example to server/.env and configure the values below.
python -m uvicorn server.main:app --reload --port 8000
```

Set `CLERK_ISSUER` to your Clerk Frontend API URL (HTTPS, without the JWKS path).
Set `CLERK_AUTHORIZED_PARTIES` to the exact allowed frontend origins, including
your local Vite origin. Do not include a wildcard. Set `VITE_API_URL=http://localhost:8000`
in client/.env.local and restart Vite.

Open CheckInn and click **List your property**. Sign in, open the partner application,
save a draft, and submit. The backend verifies Clerk session JWTs and associates the
application with the authenticated user, not a client-provided ID.

API endpoints:

- GET /api/partners/onboarding/me — own application, or null
- PUT /api/partners/onboarding/me — create or update own draft
- POST /api/partners/onboarding/me/submit — validate and submit own application

The development database is SQLite; submissions remain private and awaiting review.
Submission does not create a hotel listing or grant partner privileges. Review and
production database migration are separate milestones.

Run backend tests: `python -m unittest discover -s server/tests -v`.

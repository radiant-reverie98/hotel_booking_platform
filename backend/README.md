# CheckInn core backend

Python 3.11+, FastAPI, SQLAlchemy 2 and MySQL 8.0.16+ (enforced CHECK constraints).
This foundation contains database models and health endpoints, not business APIs or authorization yet.

## Local setup (Windows PowerShell)

Create a MySQL database and a development database user with access to it using your MySQL client. Run SQL: CREATE DATABASE checkinn CHARACTER SET utf8mb4;
Use your actual database credentials in .env. Do not commit credentials.

    cd backend
    python -m venv .venv
    .\.venv\Scripts\Activate.ps1
    python -m pip install -r requirements.txt
    Copy-Item .env.example .env
    # edit .env with your own MySQL credentials
    alembic upgrade head
    uvicorn app.main:app --reload

Open http://localhost:8000/docs and check /health and /health/ready.

The schema is intentionally separate from Clerk identity and records approval states independently.
Future API work must verify Clerk JWTs on the backend, enforce owner/admin authorization,
and update dated inventory atomically in a transaction with locked rows. Do not expose
mock frontend approval as real authorization. Payment and KYC integrations are not implemented.

## Partner onboarding and review

After pulling this branch, run `alembic upgrade head` in `backend` to add the
partner application draft table. Existing MySQL connection and Clerk settings
remain unchanged. Add `VITE_API_URL=http://localhost:8000` to the client
environment and restart Vite.

1. Sign in as a partner applicant and open `/partner/onboarding`.
2. Save a draft, submit the application, and confirm the status is pending.
3. Sign in separately as an authorized administrator, visit `/admin`, open
   Partners, review the record and enter a decision reason.
4. The applicant refreshes their status; approved accounts can open `/partner`.
   Rejected accounts see the reason and cannot access the dashboard.

Administrator assignment is deliberately not available through the public API.
For local development only, sign in with your intended admin account, then
call the authenticated `GET /api/auth/me` endpoint to ensure its User exists.
Using your trusted MySQL admin connection, inspect the exact Clerk user ID
before enabling the account:

    SELECT id, clerk_id, is_admin FROM users;
    UPDATE users SET is_admin = 1 WHERE clerk_id = 'user_REPLACE_WITH_YOUR_ADMIN_ID';

Never grant admin access to an untrusted user; use a second account to test
partner approval. Admins cannot approve their own applications.

Partner workflow endpoints:
- GET/PUT /api/partners/onboarding/me
- POST /api/partners/onboarding/me/submit
- GET /api/admin/partners?offset=0&limit=100
- POST /api/admin/partners/{partner_id}/decision
- GET /api/admin/partner-audit

Only document readiness is recorded; KYC documents, bank information, actual
hotel inventory, and other admin/partner dashboard panels are not integrated yet.
The admin must independently verify supporting documents before approval.

Run isolated backend tests (uses a temporary SQLite database and test signing
keys, not your configured MySQL database):

    python -m pip install httpx
    python -m unittest discover -s tests -v

## Hotel inventory

Approved partners can create and edit properties at /partner, add room
categories under Rooms & rates and configure sellable stock and nightly rate
per date under Availability. No new migration is required beyond the existing
0002 migration. New listings and property edits are pending review; admin
approves/rejects in /admin → Hotels. Published listings are returned by
GET /api/hotels (only approved hotels of approved partners). A date without a
stock record is unavailable, not implicitly bookable.

Photos currently use HTTPS image URLs; file uploads, public marketplace UI,
bookings, and payments are separate milestones. Hotel decisions are audited
in the audit_logs table. Inventory stock may never exceed physical rooms or
fall below existing reservations.

API routes: GET/POST /api/partner/hotels, PUT /api/partner/hotels/{hotel_id},
POST /api/partner/hotels/{hotel_id}/rooms, PUT /api/partner/hotels/{hotel_id}/rooms/{room_id},
GET/PUT /api/partner/hotels/{hotel_id}/rooms/{room_id}/inventory/{day},
GET /api/admin/hotels, POST /api/admin/hotels/{hotel_id}/decision, GET /api/hotels.

### Razorpay sandbox checkout
Configure the following only in the local backend .env:
```dotenv
ALLOW_DEMO_BOOKINGS=true
RAZORPAY_KEY_ID=rzp_test_...
RAZORPAY_KEY_SECRET=...
RAZORPAY_WEBHOOK_SECRET=
```
Enable automatic payment capture in the Razorpay test dashboard. Choose a fictional seeded hotel, enter guest details, select Pay online with Razorpay, then click Continue to payment. The checkout only accepts test keys and only creates test reservations for fictional properties. No live key or real accommodation is supported by this integration. The backend validates the order, signature, captured status, currency and amount; retries reuse the existing order. For interrupted checkouts, use Check payment status on the booking page.

Optional: expose the back end via an HTTPS development tunnel and register `/api/payments/razorpay/webhook` with the `payment.captured` event in the test dashboard. Set RAZORPAY_WEBHOOK_SECRET to the webhook secret chosen there. A captured payment for an expired/cancelled reservation is flagged `refund_required` for manual sandbox reconciliation; no inventory is re-acquired and no real funds move. Automated refunds, live payments, taxes and receipts are not implemented.

## Sally travel workspace

From the repository root: `docker compose up -d mysql redis qdrant`.
From backend: configure the existing .env with AI_API_KEY, AI_BASE_URL
(default Groq), AI_MODEL, AI_EMBEDDING_MODEL and QDRANT_URL (local defaults
in .env.example). Run `alembic upgrade head` then
`uvicorn app.main:app --reload`. Never put the AI key in the Vite environment.
The default provider is OpenAI-compatible Chat Completions with function calls
endpoint; alternate providers must support compatible schemas. Embeddings now use local FastEmbed.

At /workspace, authenticated users can create, resume and delete MySQL-backed
conversations. The model calls two read-only inventory tools: hotel search and
comparison, with actual daily stock, room subtotal, amenities, cancellation
terms and completed-stay review data. Rates without dates are estimates; checkout
must revalidate all rates. The agent cannot execute payments or reservations.

Cross-conversation semantic memory is opt-in via Sally's settings. The worker embeds
opted-in user messages and Sally queries Qdrant with an
owner filter and rechecks every retrieved message against MySQL ownership.
Explicit preferences can be edited or cleared. Turning memory off clears
preferences and requests vector deletion; deleting a trip removes its SQL
history and attempts vector cleanup. If Qdrant fails, current chat still works.
Chats and retrieved memories are sent to the configured chat model; embeddings run locally.
Use non-sensitive travel information. A production deployment needs provider
privacy review, authenticated Qdrant, per-user request limits, background
incremental indexing, deletion retries, and concurrent-turn coordination.
Local attractions and itinerary agents are not connected in this milestone.

## Continuous ingestion worker
Install requirements and run `alembic upgrade head`. Set AI_EMBEDDING_MODEL=BAAI/bge-small-en-v1.5
in backend/.env; embedding API keys and Ollama are no longer needed.
Start Redis and Qdrant. In separate terminals in backend, run:
    celery -A app.worker:celery worker --pool=solo --concurrency=1 --loglevel=INFO
    celery -A app.worker:celery beat --loglevel=INFO
On Windows, Celery's solo pool is development-only; production should run Linux.
The first run downloads the embedding model. One scheduler dispatches a
reconciliation every 30 seconds. A Redis lock prevents concurrent sweeps.
MySQL fingerprints track successful Qdrant writes; only changed records
are embedded, and removed or ineligible records are deleted. Existing source
data is backfilled automatically. Current implementation scans source rows
each sweep (not transactional outbox/CDC); production should use incremental
events, durable tombstones and chunked pagination. Hotel/review vectors are
populated for later agent retrieval; Sally currently uses direct SQL for them.
Past conversational retrieval uses only the new local memory collection.
Older embedding-provider collections are not automatically migrated/deleted.

### Sally booking specialist

After `alembic upgrade head`, Sally can find live room options, prepare a
reservation quote, check availability, and retrieve the signed-in customer's
booking status and history. Booking cards are generated from SQL quote results
and saved as message attachments. They contain no authorization token or guest
contact information. "Review & reserve" opens the existing room checkout with
the selected hotel, room, dates and party size. Any price in the card is an
estimate until checkout revalidates; the amount in the URL is display-only.
No AI tool creates a booking, reserves inventory, cancels a reservation or
collects payment. Checkout still requires explicit guest input and consent.
Demo checkout uses Razorpay test mode only when configured; otherwise eligible
properties can use the existing pay-at-property flow.

## Sally destination research and itinerary planner

Pull the feature branch, keep your current backend .env, and add:
    
    TINYFISH_API_KEY=your_tinyfish_key
    ORS_API_KEY=your_openrouteservice_key
    OPEN_METEO_API_KEY=

Use a licensed Open-Meteo customer endpoint key for commercial use; the empty
key uses the non-commercial/development endpoint. Obtain TinyFish and ORS keys
from their official dashboards (https://agent.tinyfish.ai/ for TinyFish) and check provider quotas and terms before
production. Research uses only TinySearch and TinyFetch (free within provider allowances), not paid TinyAgent automation. No new Python or frontend dependencies are required.

Run `alembic upgrade head` (0008_sally_itinerary), restart FastAPI and Vite.
In Sally's workspace, ask for a dated destination itinerary, visitor-review
based recommendations, a ticket price, opening hours, weather or route
estimates. The itinerary tab supports rescheduling and removing visits; the
Recheck trip button refreshes route/weather and searches for source updates.
No customer information should be included in research queries. The model
receives active trip context and enabled memory, and selects typed specialist
tools; source excerpts must match current retrieved evidence. The source
retrieval timestamp does NOT certify the publisher's last update date.

Optional scheduled rechecks (disabled by default to conserve provider quotas):

    TRAVEL_REFRESH_ENABLED=true
    TRAVEL_REFRESH_INTERVAL_SECONDS=21600

Restart Celery worker and the single beat scheduler after changing these
settings. One due upcoming trip is checked per cycle; the schedule stays
unchanged. Open/reopen the conversation to see updated checks. The task
refreshes source references and flags old excerpts for re-reading; it does
not guarantee ticket prices or opening hours have been independently verified.

Limits: these tools do not purchase attraction tickets, guarantee review
authenticity, infer opening hours, verify real-time traffic, or provide an
official severe-weather alert feed. Weather is a forecast with a 16-day
horizon. Route times are road-network estimates. Missing or conflicting
source evidence must be explicitly shown as unverified; budget is a target,
not a calculated total. TinyFish review-related search results are not a native
Google Places or Tripadvisor review API. Review provider terms and content
retention requirements before production.

Focused tests: `python -m unittest discover -s tests -p test_travel_agent.py -v`

### Research recovery and diagnostics

Sally ranks government domains for published facts and review/discussion sources
for visitor evidence. It attempts one alternative query per named place/topic
when matching evidence is missing, bounded to 10 search and 5 fetch calls per
turn. Authentication and quota failures stop additional TinyFish attempts.
Valid excerpts survive partial publishing failures, and a server-side recovery
pass renders relevant exact excerpts even if the model forgets to publish.
Search snippets are distinguished from fetched page passages and are not
guarantees of fact, current admission or authentic visitor reviews. Conflicting
reports stay separate; missing requested place/topic checks are identified.
The original retrieval time is retained on a five-minute, bounded, per-process
public research cache (64 entries). Errors and empty results are not cached.
Logs show search acceptance counts, fetch success, publishing rejection reason,
provider HTTP status and cache hits, without recording queries, keys or response
bodies. The cache does not share data across processes or replace the RAG store.

Run focused offline tests:
`python -m unittest discover -s tests -p 'test_travel*.py' -v`
and `python -m unittest discover -s tests -p 'test_tinyfish.py' -v`.

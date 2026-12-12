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

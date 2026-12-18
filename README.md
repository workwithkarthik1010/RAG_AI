# MiniHoney General Store Chatbot Portal

MiniHoney is a FastAPI chatbot portal with a static browser dashboard, chatbot-specific knowledge sources, retrieval-augmented responses, and public chatbot sharing. The existing frontend currently displays the product name “RAG AI”; this preparation does not redesign or rename the interface.

## Architecture

```text
Browser --> Vercel static frontend --> Railway FastAPI
                                         |--> Existing Supabase PostgreSQL + pgvector
                                         \--> Groq chat completions
```

- `app/static/index.html` contains the dashboard, registration/login, chatbot management, knowledge management, and authenticated chat UI.
- `app/static/public_chat.html` renders public chatbot pages. `app/static/widget.js` provides an embeddable website widget.
- `app/main.py` defines the FastAPI application, SQLAlchemy models, and API routes.
- `app/knowledge.py`, `app/embeddings.py`, `app/embedding_jobs.py`, `app/vector_search.py`, `app/rag_service.py`, and `app/security.py` implement knowledge ingestion, local embeddings, pgvector retrieval, RAG prompt construction, and security helpers.
- Supabase application tables use the `rag_ai_` prefix. Do not point production at local PostgreSQL or create another production database.

## Configuration

Use [.env.example](./.env.example) as a placeholder-only template. Copy it to a local ignored file such as `.env.local`, then configure credentials for a separate development/test Supabase project. Never copy production credentials into local or test configuration, and never commit `.env` files.

For production, set environment variables in Railway and Vercel dashboards, not in source files:

- Railway: `APP_ENV=production`, `DATABASE_PROVIDER=supabase`, explicit `SUPABASE_DB_HOST`, `SUPABASE_DB_PORT`, `SUPABASE_DB_NAME`, `SUPABASE_DB_USER`, `SUPABASE_DB_PASSWORD`, `SUPABASE_DB_SSLMODE=require`, `SECRET_KEY`, `GROQ_API_KEY`, `FRONTEND_ORIGINS`, `PUBLIC_APP_BASE_URL`, and `PUBLIC_API_BASE_URL`. For forgot-password OTP email, configure `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASSWORD`, and `SMTP_FROM`.
- Vercel: `RAG_API_BASE_URL` set to the Railway HTTPS origin.
- Railway volume paths: set `KNOWLEDGE_STORAGE_ROOT=/data/knowledge` and `HF_HOME=/data/huggingface`, and attach a persistent volume at `/data`. Newly uploaded files are stored in Supabase; the model cache and legacy file-backed sources may use the volume.

See [deployment instructions](./docs/deployment.md) for setup details and safety checks.

## Local development

1. Install a supported Python version and the dependencies in `requirements.txt`.
2. Copy `.env.example` to `.env.local`.
3. Use a separate development/test Supabase project and replace the placeholders. Do not use production credentials or data.
4. Start the API:

   ```powershell
   python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
   ```

5. Open `http://127.0.0.1:8000`. The local URL is not shareable with other people.

The app's current configuration supports a local database for non-production development, but production startup rejects it. For automated tests that write records, configure a dedicated test database first.

## Frontend build

Vercel runs `npm run build:frontend`. Configure `RAG_API_BASE_URL` as an HTTPS Railway origin in the Vercel project settings. The build writes the dashboard and public chat page to `dist/` and injects that API origin; no backend secrets belong in frontend variables.

## Database migrations

Migration SQL is under `migrations/`. The current sequence is phase 2, phase 3, phase 4, phase 5, phase 7, security hardening, phase 9 access hardening, then phase 10 persistence completeness. Review the current Supabase schema and each migration before applying anything. Migrations are not automatically applied by the app or deployment configuration. Do not apply or roll back a production migration without explicit approval and a recovery plan.

## Tests

The focused production-configuration tests do not require a database connection:

```powershell
python -m pytest -q tests/test_security_hardening.py -k production_security_config
```

Other test modules create users and application records. Run them only against an isolated test database, never production.

## Credential history

Git history contains a prior `.env` path with a non-empty Groq-key assignment. Treat that key as exposed: rotate it in Groq, update Railway's secret, and verify the replacement works. History cleanup is a separate, destructive operation that rewrites commit IDs; make a backup, coordinate with collaborators, and obtain explicit approval before using a history-rewriting tool or force-pushing. Removing `.env` from the current tree alone does not remove it from old commits.

Do not commit, push, deploy, or modify the production database as part of local preparation.

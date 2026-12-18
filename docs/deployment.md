# Railway + Vercel deployment

The FastAPI API and public-chat routes run on Railway. Vercel serves the dashboard as a static site and sends its API requests to Railway.

## 1. Push the source to GitHub

Commit the application, migrations, deployment config, and `package.json`. Do not commit `.env`, `.env.local`, database passwords, API keys, or generated credentials. Review the Git history as well as the latest commit before publishing.

## 2. Deploy the API on Railway

Create a Railway service from the GitHub repository. Railway uses `railway.json` and `requirements.txt` to build and start the FastAPI service.

Set these Railway service variables:

| Variable | Value |
|---|---|
| `APP_ENV` | `production` |
| `DATABASE_PROVIDER` | `supabase` |
| `SUPABASE_DB_PASSWORD` | Database password from Supabase |
| `SUPABASE_DB_HOST` | Hostname for the Supabase database |
| `SECRET_KEY` | Random secret of at least 32 bytes |
| `PUBLIC_APP_BASE_URL` | Vercel HTTPS origin used for public chatbot pages |
| `PUBLIC_API_BASE_URL` | Railway HTTPS origin used for API and widget URLs |
| `GROQ_API_KEY` | Groq API key |
| `SMTP_HOST` | `smtp.gmail.com` |
| `SMTP_PORT` | `587` |
| `SMTP_USER` | Gmail address used to send OTP emails |
| `SMTP_PASSWORD` | Gmail 16-character app password |
| `SMTP_FROM` | Sender address, normally the same Gmail address |
| `FRONTEND_ORIGINS` | Vercel production origin, e.g. `https://your-dashboard.vercel.app` |
| `KNOWLEDGE_STORAGE_ROOT` | `/data/knowledge` |
| `HF_HOME` | `/data/huggingface` |

Set all Supabase connection variables explicitly: `SUPABASE_DB_HOST`, `SUPABASE_DB_PORT`, `SUPABASE_DB_NAME`, `SUPABASE_DB_USER`, `SUPABASE_DB_PASSWORD`, and `SUPABASE_DB_SSLMODE=require`. Production requires the configured Supabase project host (`db.oivsezsjsevgvvynuacz.supabase.co`) or its Supabase pooler with a project-scoped username, a valid port, and encrypted PostgreSQL connections. Attach a Railway persistent volume at `/data` to preserve the embedding model cache and any legacy file-backed sources. A local volume is not shared between multiple Railway replicas.

Before production traffic, review the migration plan, confirm the schema and required extensions, and obtain approval before applying any migration to production. Do not run rollback scripts as part of deployment.

The expected migration order for a new or separately approved schema setup is: `phase2_multitenancy.sql`, `phase3_chatbot_configuration.sql`, `phase4_knowledge_base.sql`, `phase5_embeddings.sql`, `phase7_public_publishing.sql`, `phase_security_jwt_rate_limits.sql`, `phase9_supabase_access_hardening.sql`, then `phase10_persistence_completeness.sql`. The migration runner scripts are not a complete migration manager; phases 9 and 10 do not have corresponding Python apply wrappers. Review each SQL file and the actual Supabase schema before running it. The Phase 4 migration creates the chunks table before adding its composite source foreign key.

### Storage behavior

The current upload endpoint stores uploaded file bytes in Supabase's `rag_ai_knowledge_sources.file_content` (`BYTEA`) column. Reprocessing reads those bytes from Supabase, so new uploads do not depend on Railway's local filesystem. `KNOWLEDGE_STORAGE_ROOT` is used to validate and access legacy sources that have a `storage_path`; the current upload endpoint does not write new files there.

`HF_HOME=/data/huggingface` directs Hugging Face model downloads/cache to the Railway volume. `KNOWLEDGE_STORAGE_ROOT=/data/knowledge` is available for any file-backed legacy sources. Attach the Railway volume at `/data` in the Railway service settings; `railway.json` cannot attach a volume. The code and local checks do not prove that a Railway volume is mounted or that files survive a Railway restart.

## 3. Deploy the dashboard on Vercel

Import the same GitHub repository into Vercel, using the repository root as the project root. Add this build-time environment variable:

| Variable | Value |
|---|---|
| `RAG_API_BASE_URL` | Railway HTTPS service origin, e.g. `https://your-api.up.railway.app` |

The included `vercel.json` builds the dashboard and public chat page. It rewrites `/chat/{public_chatbot_id}` to the static chat page, which loads chatbot data from the Railway API. The build rejects a missing or non-HTTPS API origin. Add the final Vercel origin to Railway's `FRONTEND_ORIGINS` and redeploy Railway if that origin changes.

`PUBLIC_APP_BASE_URL` should be the Vercel origin. `PUBLIC_API_BASE_URL` should be the Railway origin. The public chat page runs on Vercel, while `/static/widget.js` is loaded from Railway.

## Safe non-production test setup

Do not run the real E2E script against the production Supabase project. It creates users, organizations, chatbots, knowledge, sessions, and messages, and then attempts to clean up its test records.

1. Create a separate Supabase project for testing. Use its host, username, password, port, and database name only; do not copy production database credentials or data.
2. Create a separate Railway staging service connected to that test project. Set `APP_ENV=test`, `DATABASE_PROVIDER=supabase`, the test `SUPABASE_DB_*` values, a newly generated test `SECRET_KEY`, and a separate test Groq key.
3. Use a Vercel Preview origin and a separate Railway staging origin. Set `PUBLIC_APP_BASE_URL` to the preview origin, `PUBLIC_API_BASE_URL` to staging Railway, `FRONTEND_ORIGINS` to the preview origin, and Vercel Preview `RAG_API_BASE_URL` to staging Railway.
4. Configure the staging volume at `/data` and the storage/cache paths above. Apply the required schema migrations to the test Supabase project only.
5. Before running `scripts/phase7_real_e2e.py`, supply these values explicitly in the process environment: `APP_ENV=test`, `DATABASE_PROVIDER=supabase`, all `SUPABASE_DB_*` connection variables, `SECRET_KEY`, `E2E_TEST_GROQ_API_KEY`, `PUBLIC_APP_BASE_URL`, `PUBLIC_API_BASE_URL`, `FRONTEND_ORIGINS`, `E2E_TEST_WIDGET_ORIGIN`, and `E2E_TEST_CONFIRMATION=I_ACKNOWLEDGE_TEST_DATA_WRITES`. The script fails closed if settings are missing, the origin is local/non-HTTPS, the app origin is not allow-listed, or its test database host/password, Groq key, or `SECRET_KEY` matches a value in `.env` or `.env.local`.
6. Run the test-only database suite against this project, then run the real E2E script. Open the generated public URL in the Vercel Preview site and test the widget from the separate HTTPS test website. Confirm the upload can be reprocessed after restarting the staging service and that the model cache remains in the mounted volume.

The real E2E script uses FastAPI's in-process test client; it does not itself run a browser against Vercel or an external website. The Vercel Preview page, actual external widget UI, and persistence across a Railway restart require those staging services and a manual/browser check.

## Verify

- Open the Vercel dashboard and register/log in; check browser network errors for CORS or API URL problems.
- Check Railway's `/health/db` endpoint and confirm its database connection.
- Test chatbot publishing and a public chat on the Vercel domain.
- Test knowledge uploads and verify database-backed files can be reprocessed after a Railway restart.
- Verify `HF_HOME` model files remain in the mounted Railway volume after a staging restart.

## Git and credential safety

- Keep `.env`, `.env.local`, and all other `.env.*` files private. `.env.example` contains placeholders and is intentionally allowed by `.gitignore`.
- The prior `.env` file in this repository's Git history contained a non-empty Groq-key assignment. Rotate that credential in the Groq dashboard, update the Railway variable, and verify the replacement before sharing the repository. Never paste the key into a commit or support message.
- Removing the file from the current checkout does not remove older copies from Git history. History cleanup is destructive: make a backup, coordinate with everyone using the repository, and obtain approval before rewriting history. After rotation and approval, use a fresh clone and a history-filtering tool such as `git filter-repo --path .env --invert-paths` to remove `.env` from reachable commits. Carefully coordinate any force-push and require collaborators to reclone; do not perform this operation as part of routine deployment.

## Production database guard

When `APP_ENV=production`, the application requires `DATABASE_PROVIDER=supabase` and explicit `SUPABASE_DB_HOST`, `SUPABASE_DB_PORT`, `SUPABASE_DB_NAME`, `SUPABASE_DB_USER`, `SUPABASE_DB_PASSWORD`, and `SUPABASE_DB_SSLMODE` settings. It rejects the local provider, hosts that do not identify the configured Supabase project, invalid ports, and SSL modes that do not require encrypted connections. Local development may use its separate provider only when `APP_ENV` is not production.

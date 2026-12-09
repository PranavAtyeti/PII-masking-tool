# Privy GCP prototype deployment

## Prototype architecture

- One Cloud Run service contains the FastAPI API and built React frontend. Both use the same HTTPS origin.
- Keep Cloud Run minimum instances at zero and set the maximum to two. SQLAlchemy uses at most two pooled connections per instance, with no overflow.
- Cloud SQL for PostgreSQL is the persistent database. Start with one small, non-HA instance and a fresh database.
- Cloud KMS wraps application encryption keys. Secret Manager stores the JWT, blind-index, and LLM provider secrets.
- Cloud Run scales to zero; Cloud SQL remains provisioned and is the main fixed monthly cost.
- GCS is not enabled for this prototype because the current file lifecycle stores encrypted content in PostgreSQL.

This is a development prototype, not a high-availability production service. Keep real customer data out until backups, recovery, access policy, and operational ownership have been reviewed.

## Repository deployment support

The root `Dockerfile` builds the Vite frontend and Python API into one Cloud Run image. `backend/app/main.py` serves the frontend build only when `frontend_dist` is present; local Vite development remains unchanged. Database migrations are intentionally a separate, one-time release step and do not run from every API instance at startup.

## Required GCP values

Choose and record:

- `PROJECT_ID`
- `REGION` (keep Cloud Run, Cloud SQL, Artifact Registry, and KMS co-located when supported)
- `INSTANCE_CONNECTION_NAME` in the form `PROJECT_ID:REGION:INSTANCE_ID`
- Cloud SQL database name and application user
- Cloud KMS CryptoKey resource name
- Deployed Cloud Run URL. During the first Cloud Run boot, `*.run.app` is accepted for the host check. After deployment, set `ALLOWED_HOSTS` to the exact assigned hostname. Same-origin frontend/API needs no CORS origin; leave `ALLOWED_ORIGINS` empty unless a separate frontend origin is introduced.

Create a random `PRIVY_JWT_SECRET` with at least 32 bytes and a separate stable `PRIVY_BLIND_INDEX_KEY` containing 32 random bytes encoded as URL-safe base64. Store both in Secret Manager. Do not copy local development keys or commit populated environment files. Do not rotate the blind-index key after data is stored without planning a mapping migration.

Create a dedicated Cloud Run runtime service account. Grant it only Cloud SQL client access, decrypt/encrypt access to the selected KMS key, and access to the specific Secret Manager versions it needs. Use Cloud Run's Cloud SQL attachment and a Unix socket in `DATABASE_URL`, for example:

```text
postgresql+psycopg://APP_USER:URL_ENCODED_PASSWORD@/DATABASE_NAME?host=/cloudsql/PROJECT_ID:REGION:INSTANCE_ID
```

## Deployment sequence

1. Enable Cloud Run, Cloud SQL Admin, Cloud Build, Artifact Registry, Secret Manager, and Cloud KMS APIs.
2. Create the Artifact Registry repository, small Cloud SQL instance, fresh database/user, KMS key, runtime service account, and secrets.
3. Build the image from the repository root and push it to Artifact Registry.
4. Create a Cloud Run Job from that image with the same database connection and secret settings; run `alembic upgrade head` once against the fresh database.
5. Deploy the Cloud Run service with the Cloud SQL instance attached, runtime service account, production environment, secrets, `PRIVY_REFRESH_COOKIE_SECURE=true`, `PRIVY_ALLOW_PUBLIC_REGISTRATION=false`, `PRIVY_ALLOW_GUEST_ACCESS=false`, `--min 0`, `--max 2`, and `--timeout 1800`. Set `PRIVY_MAX_REQUEST_BYTES=31457280` (30 MiB, below the Cloud Run HTTP/1 request limit) and `PRIVY_ACTIVE_TURN_TIMEOUT_SECONDS=1800`.
6. After the URL is assigned, restrict `ALLOWED_HOSTS` to that exact hostname. Keep `ALLOWED_ORIGINS` empty for the same-origin frontend/API; set only explicit HTTPS origins if the frontend is later hosted separately.
7. Before sharing the service URL, create a one-off Cloud Run Job from the same image, with the production database/KMS configuration and `PRIVY_BOOTSTRAP_USER_EMAIL` and `PRIVY_BOOTSTRAP_USER_PASSWORD` injected from temporary Secret Manager secrets. Override its command to `python -m app.bootstrap_user`, run once, then remove the temporary bootstrap secrets/job. This creates the initial admin account without opening public signup.
8. Verify `/api/health`, login, streamed model responses, upload/masking, and a write/read flow that exercises Cloud KMS. Registration and guest access should return 403.
9. Configure a budget alert and confirm the first GCP billing report before increasing resources.

Do not run production migrations from the application container's startup command: Cloud Run can start multiple instances concurrently. Run the migration job once for each release, then roll out the service image. Application startup only checks database connectivity; it does not create or migrate schema.

## Local development after deployment

- Continue running the Vite dev server and FastAPI locally with the existing setup. Local API calls still go through the Vite `/api` proxy.
- Use a separate local PostgreSQL database and local development encryption key. Do not point ordinary local development at the prototype database.
- Keep a separate GCP staging service/database for validating cloud-only behavior when needed. Staging must have its own KMS key and blind-index key.
- Commit code to a feature branch, review it, and merge to the deployment branch. Build and deploy to staging first; run migrations as a distinct release step; verify the app; then promote the same image to the prototype service.
- Later, add a Cloud Build trigger or GitHub Actions workflow with workload identity federation. Avoid service-account key files and avoid automatic production deployment from every local save.

## Cost controls

- Keep Cloud Run minimum instances at zero and cap maximum instances.
- Use one region, one small non-HA Cloud SQL instance, and modest storage/backups while the user count is very small.
- Set budget notifications, but remember budgets alert rather than stop spending.
- Check Cloud SQL, network, backup, and provider-model usage in billing reports. Gemini/Groq charges are separate from GCP.
- Stop or delete idle prototype resources when the project is not in use; deleting Cloud SQL also deletes its database unless it is backed up/exported first.

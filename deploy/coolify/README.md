# Deploy Nova with Coolify

Create a Git-based **Docker Compose** application in Coolify. Select the branch containing this deployment, set the base directory to `/` and the Compose location to `/compose.yaml`. Use the standard Compose mode. The first deployment downloads the Ollama image and `qwen3:0.6b` before starting FastAPI. [Coolify Docker Compose guide](https://coolify.io/docs/docs/applications/builds/docker-compose)

## Configure protected access

Add these runtime variables in Coolify before deploying. Generate a fresh value for each token with `python3 -c "import secrets; print(secrets.token_urlsafe(32))"`.

| Variable | Value |
| --- | --- |
| `NOVA_ADMIN_TOKEN` | The owner’s token |
| `NOVA_CUSTOMER_TOKENS` | A JSON object mapping customer IDs to distinct tokens, such as `{"user_alex":"<generated customer token>"}` |
| `FRONTEND_URL` | The existing Vercel HTTPS origin, without a path or trailing slash |

Keep the tokens in Coolify’s environment settings and share each token only with its intended user. The backend validates the token configuration at startup. The Compose stack uses protected server mode and demo payments. [Coolify environment variables](https://coolify.io/docs/applications/configuration/environment-variables)

## Deploy and verify

1. Deploy with public domains unset. From the deployment’s Compose project directory on the Ubuntu server, check the API readiness endpoint and the loaded model.

   ```sh
   docker compose exec backend python -c "from urllib.request import urlopen; print(urlopen('http://127.0.0.1:8000/api/ready').read().decode())"
   docker compose exec ollama ollama ps
   ```

   Expect SQLite readiness and `qwen3:0.6b` at `100% CPU` with context `2048`.
2. Assign the HTTPS API domain to **backend** with container port **8000**. Leave Ollama without a domain. Verify that `/api/health` reports `access_mode: "server"`, `payment_mode: "demo"`, `ai_ready: true` and `background_agents_enabled: false`. Verify an unauthenticated request to `/api/admin/runtime` or `/api/user` returns HTTP 401. [Coolify domains](https://coolify.io/docs/core/networking/domains)
3. In the existing Vercel project set the server-side `NOVA_BACKEND_URL` to the API HTTPS origin, without `/api` or a port suffix. Redeploy through Vercel to apply the environment change. Check that `/api/health` on the Vercel origin returns Nova’s JSON. Sign in as a customer and ask Nova to list all the laptops.

FastAPI uses one Uvicorn worker. Ollama accepts one active inference request. Automatic agent cycles and simulated shoppers start disabled. The `nova-runtime` volume holds the protected SQLite runtime under `/app/.runtime/server`, and the `ollama-models` volume holds downloaded models. Keep both volumes across redeployments. The backend has no Docker host-port binding. Coolify’s HTTPS proxy provides the external route to port 8000.

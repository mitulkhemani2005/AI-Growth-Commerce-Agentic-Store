# Deploy Nova on Coolify

Create a Git-based **Application** for `mitulkhemani2005/AI-Growth-Commerce-Agentic-Store`. Use these settings. [Coolify Docker Compose applications](https://coolify.io/docs/docs/applications/builds/docker-compose)

| Setting | Value |
| --- | --- |
| Branch | `cpu-main` |
| Build Pack | **Docker Compose** |
| Base Directory | `/` |
| Docker Compose Location | `/compose.yaml` |
| Compose mode | Standard |
| Public service | `backend`, container port `8000` |
| Private service | `ollama`, container port `11434` |

The Compose build uses the root `Dockerfile` with Python 3.13 and `uv.lock`. FastAPI listens on `0.0.0.0:8000` with one worker. SQLite runs in-process and has no network port. The stack publishes no host ports.

## Configure runtime variables

Copy the contents of the Git-ignored `.env.deploy` into the application’s production **Environment Variables → Developer view**. Its `# coolify:` directives set each variable to **Runtime** only. If entering values in Normal view, enable **Available at runtime** and disable **Available during build**. [Coolify environment variables](https://coolify.io/docs/applications/configuration/environment-variables)

| Variable | Value |
| --- | --- |
| `NOVA_ADMIN_TOKEN` | Owner token for Operations and Office |
| `NOVA_CUSTOMER_TOKENS` | Single-line JSON mapping `user_alex` and `user_sarah` to their respective tokens |
| `FRONTEND_URL` | `https://ai-growth-commerce-agentic-store.vercel.app`, the default frontend URL and allowed CORS origin |

Set both token variables before starting the application. The build can run without credentials. FastAPI refuses to start in protected server mode without a valid owner token and at least one distinct customer token. Use the owner token at the owner sign-in and the individual customer token at the storefront sign-in. The token selects the customer ID. If you change `FRONTEND_URL`, use the exact HTTPS origin without a path or trailing slash.

## Deploy and verify

1. Deploy with public domains unset. On first boot, Ollama downloads `qwen3:0.6b` if it is missing. The backend starts after Ollama’s model check passes. Both services use the `unless-stopped` restart policy.
2. From the deployment’s Compose project directory on the server, check the API and the loaded model.

   ```sh
   docker compose exec backend python -c "from urllib.request import urlopen; [print(path, urlopen('http://127.0.0.1:8000/api/' + path).read().decode()) for path in ('live', 'ready', 'health')]"
   docker compose exec ollama ollama ps
   ```

   Expect HTTP 200 for all three API endpoints, SQLite readiness, and `qwen3:0.6b` at `100% CPU` with context `2048`. Health should report `access_mode: "server"`, `payment_mode: "demo"`, `ai_ready: true`, and `background_agents_enabled: false`.
3. In Coolify, assign your HTTPS API domain to **backend** with internal port **8000**. Leave **ollama** without a domain. Verify that unauthenticated requests to `/api/admin/runtime` and `/api/user` return HTTP 401. [Coolify domains](https://coolify.io/docs/core/networking/domains)
4. In the existing Vercel project, set the server-side `NOVA_BACKEND_URL` to the API’s HTTPS origin without `/api` or the internal port. Redeploy the Vercel project to apply that setting. Verify that `/api/health` on the Vercel site returns Nova’s JSON, then sign in and ask Nova to list all the laptops.

The `nova-runtime` volume holds `/app/.runtime/server/nova.sqlite3` and the rest of the runtime directory. The `ollama-models` volume holds the downloaded model. Retain both volumes across redeployments. The CPU profile keeps one model loaded, serves one inference request at a time, and starts with automatic agent cycles, simulated shoppers, and semantic embeddings disabled.

For a local Compose configuration check that keeps token values out of the output, run `docker compose --env-file .env.deploy config --quiet`. To test the credentials-free image build, run `docker compose build backend` from a checkout with no deployment variables loaded.

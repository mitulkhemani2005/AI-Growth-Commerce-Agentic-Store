# Deploy Nova on Coolify

The `cpu-main` branch runs FastAPI and Ollama on a CPU-only Ubuntu host. The public demo opens the storefront, Operations, the system explorer and the Agent Office without sign-in. Visitors share a synthetic store. Use sample addresses and messages. Payments, refunds and the shoppers’ purchases are simulated.

## Coolify application

Create an application from the Git repository with these settings. [Coolify Docker Compose applications](https://coolify.io/docs/applications/builds/docker-compose)

| Setting | Value |
| --- | --- |
| Branch | `cpu-main` |
| Build pack | Docker Compose, standard mode |
| Base directory | `/` |
| Compose file | `/compose.yaml` |
| Domain | Assign your HTTPS API domain to `backend`, internal port `8000` |
| Network | Leave **Connect to Predefined Network** off |
| Ollama | Leave the domain empty |

Compose publishes no host ports. Ollama listens on the private Compose network at `ollama:11434`. It uses outbound internet access to download model weights. SQLite runs inside FastAPI and has no database service or listening port.

Set these values in **Environment Variables**. Use the exact Vercel origin without a path or trailing slash. A local copy of `.env.deploy` can hold the same values for `docker compose --env-file .env.deploy`. Keep it out of Git. In Coolify, enable **Runtime** and turn off **Buildtime**. The Developer view also accepts `# coolify: runtime=true buildtime=false` directly above each variable. [Coolify environment variables](https://coolify.io/docs/applications/configuration/environment-variables)

```dotenv
NOVA_ACCESS_MODE=public_demo
PAYMENT_MODE=demo
FRONTEND_URL=https://ai-growth-commerce-agentic-store.vercel.app
CORS_ORIGINS=
BACKGROUND_AGENTS_ENABLED=true
BUYER_SIMULATION_ENABLED=true
```

An empty `CORS_ORIGINS` uses `FRONTEND_URL`. Set a comma-separated list of exact origins if you also run an authorized preview. Leave `NOVA_ADMIN_TOKEN`, `NOVA_CUSTOMER_TOKENS` and the Razorpay variables empty for the demo. The Dockerfile installs locked Python dependencies without runtime credentials.

## Vercel frontend

Build this branch with **Root Directory** set to `frontend` and source files outside that directory included. The checked-in Vercel configuration installs both frontend projects and builds the storefront and `/office/` together. It serves `dist`. [Vercel monorepo configuration](https://vercel.com/docs/monorepos/monorepo-faq)

Set the server-side `NOVA_BACKEND_URL` to the public HTTPS origin of the Coolify backend, such as `https://api.example.com`. Use the origin without `/api` or `:8000`. The same-origin Vercel function forwards API traffic, Office streaming, product images, and the discovery manifests. [Vercel function duration](https://vercel.com/docs/functions/configuring-functions/duration)

## First boot and verification

1. Ollama downloads `qwen3:0.6b` when it is missing from the model volume. Allow time for the roughly 523 MB download. FastAPI starts after the model is present and preloads it on CPU. [Qwen3 0.6B on Ollama](https://ollama.com/library/qwen3:0.6b)
2. From the deployed Compose project directory, check the process, model, and SQLite.

   ```sh
   docker compose exec backend python -c "from urllib.request import urlopen; [print(path, urlopen('http://127.0.0.1:8000/api/' + path).read().decode()) for path in ('live', 'ready', 'health')]"
   docker compose exec ollama ollama ps
   ```

   Expect `storage: SQLite` on readiness, `public_demo`, `payment_mode: demo`, and `ai_ready: true` on health, and `qwen3:0.6b` at **100% CPU** with a 4,096-token context. The container health check uses `/api/live` so the store remains reachable if Ollama needs to reload. `/api/ready` checks the model and SQLite.
3. From the Vercel site, open the storefront and ask Nova to list all laptops. Add an item, complete demo checkout, and view the order. Open Operations and Agent Office and check that both load without a token. In Operations, check the AI shoppers, agent fleet, live activity and CPU status.
4. Confirm the API domain serves only `backend` and that neither service publishes a host port. `ollama` should have no domain.

## Resource and storage settings

The Intel i3-4130 profile uses one Uvicorn worker and one Ollama model with two CPU inference threads. One inference runs at a time. Up to three requests can wait for ten seconds in Nova’s queue. To leave RAM for Ubuntu and Coolify, Compose caps FastAPI at 512 MiB and Ollama at 1,280 MiB. Specialist cycles run every two to six minutes and shoppers every five to fifteen minutes. Both schedules can be paused via runtime environment variables and manually triggered from Operations. Semantic embeddings are disabled.

The public demo limits AI actions to 12 per minute per peer and 24 across the instance. It limits ordinary writes to 90 per minute per peer and 180 across the instance. Read polling has its own quota. Visitors behind the same reverse proxy can share a peer quota. Keep one backend replica.

| Volume | Content |
| --- | --- |
| `nova-runtime` | `/app/.runtime/public-demo/nova.sqlite3` and its runtime files |
| `ollama-models` | `/root/.ollama`, including downloaded model weights |

Keep both volumes through redeployments. Stop the backend before copying its runtime volume for a backup. A reset in Operations resets the shared demo workspace for all visitors.

Validate Compose locally with `docker compose --env-file .env.deploy config --quiet`. Build the image with `docker compose build backend`.

## Protected production profile

Use a separate Coolify application for production data. Set `NOVA_ACCESS_MODE=server` and `PAYMENT_MODE=razorpay`. Configure `NOVA_ADMIN_TOKEN` and `NOVA_CUSTOMER_TOKENS`, a single-line JSON map from customer IDs to tokens. Generate each token separately with `python -c "import secrets; print(secrets.token_urlsafe(32))"`. The owner signs in at Operations and each customer signs into the storefront with the token for their ID.

Set `RAZORPAY_KEY_ID`, `RAZORPAY_KEY_SECRET`, and `RAZORPAY_WEBHOOK_SECRET` as runtime-only variables. Register the webhook against the Coolify API domain at `/api/payment/webhook`. Start with Razorpay test credentials. Protected mode requires gateway payment and uses `/app/.runtime/gateway` for its store. See [Access and payments](README.md#access-and-payments) for gateway and reconciliation details.

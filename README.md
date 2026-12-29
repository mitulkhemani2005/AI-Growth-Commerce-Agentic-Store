# Nova

Nova is a local agentic commerce application with a separate React frontend, FastAPI API, seven autonomous specialist agents, synthetic shoppers, and an Ollama model with GPU acceleration and CPU fallback.

## Run from a fresh clone

From the repository root, use Docker Engine 28 or newer with Docker Compose:

```sh
docker compose up --build -d --wait
```

Compose starts Nova and Ollama, and a one-time setup container downloads `qwen3:0.6b` if it is missing. The first run needs internet access and takes longer while the images and model download. The API uses open access and SQLite. Host ports are bound to loopback by default. Open [API docs](http://127.0.0.1:8000/docs) or check [model readiness](http://127.0.0.1:8000/api/ready). Ollama stays on the private Compose network. [Docker port publishing](https://docs.docker.com/engine/network/port-publishing/)

```sh
docker compose logs ollama-model
docker compose exec ollama ollama ps
```

The `nova-data` and `ollama-models` volumes keep store data and downloaded models across restarts and `docker compose down`. On a host with NVIDIA container support, add `-f compose.yaml -f compose.gpu.yaml` before `up` to grant Ollama GPU access. The base command works on CPU. For settings such as `NOVA_API_PORT` or `OLLAMA_MODEL`, copy `.env.docker.example` to `.env.docker` and pass `--env-file .env.docker`. [Ollama Docker hardware support](https://docs.ollama.com/docker)

## Deploy the backend on Coolify

Use `compose.coolify.yaml` to run the same Razorpay Test Mode workflows as the local setup at `ec3a27d`. FastAPI listens on container port `8000` and runs the embedded worker. The `api-browser` image bundles Node and Playwright Chromium for automated shopper checkout. Coolify handles HTTPS, Vercel serves the frontend, and the API connects to your existing Ollama. The `nova-data` volume at `/app/.runtime` persists SQLite and runtime state. Keep one API instance for that volume and back it up while the service is stopped.

### Connect the existing Ollama service

Create `shared-ai` once on the same Docker server Coolify uses. Attach the running Ollama container if it is not already on that network. Replace `YOUR_OLLAMA_CONTAINER` with its actual name.

```sh
docker network inspect shared-ai >/dev/null 2>&1 || docker network create shared-ai
docker network connect --alias ollama shared-ai YOUR_OLLAMA_CONTAINER
docker exec YOUR_OLLAMA_CONTAINER ollama show qwen3:0.6b
```

For a durable attachment, declare `shared-ai` as an external network in Ollama's own Compose project and give its service the `ollama` alias on that network. If it already has a resolvable name on `shared-ai`, use that name in `OLLAMA_BASE_URL`. Ollama must listen on a container interface accessible to its peers, such as `OLLAMA_HOST=0.0.0.0:11434` inside its container. Keep port `11434` private. If the model is missing, install it on that instance with `docker exec YOUR_OLLAMA_CONTAINER ollama pull qwen3:0.6b`. Nova connects to the configured daemon and loads the installed model when it becomes available. [Docker external networks](https://docs.docker.com/compose/how-tos/networking/#use-an-existing-network) · [Ollama network configuration](https://docs.ollama.com/faq#how-can-i-expose-ollama-on-my-network)

### Configure Coolify and Vercel

1. Create a Git-based **Docker Compose** application on the Ollama server. Use the repository root as the base directory, `/compose.coolify.yaml` as the Compose location, and standard Compose deployment mode so Coolify generates proxy routing. Update the Compose location on any existing API-only Coolify deployment before redeploying.
2. In **Domains**, select service `api` and enter `https://api.example.com:8000`, replacing the hostname with your API domain. Point DNS at the Coolify server. The `:8000` selects the internal port. Outside Coolify, use `https://api.example.com` on the standard HTTPS port. [Coolify Compose domains](https://coolify.io/docs/applications/builds/docker-compose#configure-public-services)
3. In **Environment Variables**, set the runtime values below. The Coolify Compose file fixes access mode to `open` and does not require access tokens.

| Variable | Value |
| --- | --- |
| `NOVA_ACCESS_MODE` | `open` |
| `OLLAMA_BASE_URL` | `http://ollama:11434` |
| `OLLAMA_MODEL` | `qwen3:0.6b` |
| `FRONTEND_URL` | `https://ai-growth-commerce-agentic-store.vercel.app` or your exact frontend origin |
| `CORS_ORIGINS` | Optional comma-separated additional origins |
| `AI_ENABLED` / `BACKGROUND_AGENTS_ENABLED` | `true` / `true` |
| `AGENT_CYCLE_TIMEOUT_SECONDS` | `180`, matching the local setup |
| `PAYMENT_MODE` | Fixed to `razorpay_test` in the Coolify Compose file |
| `RAZORPAY_KEY_ID` | Your Razorpay Test Mode key ID beginning with `rzp_test_` |
| `RAZORPAY_KEY_SECRET` | Matching test secret, stored only in Coolify |
| `RAZORPAY_WEBHOOK_SECRET` | Optional test webhook secret. If configured, point the test webhook directly to the Coolify API at `/api/payment/webhook`. |
| `BUYER_SIMULATION_ENABLED` | Fixed to `true` in the Coolify Compose file |
| `NOVA_DATABASE_URL` | Empty for persistent SQLite, or a reachable PostgreSQL DSN |

The storefront and Operations are on the Vercel frontend at `/` and `/admin`. The architecture explorer is at `/system` and Agent Office is at `/office/`. The backend runs the specialist workers and AI shoppers in the same API container. No separate frontend container is needed on Coolify.

Visitors and the five AI shoppers use Razorpay's hosted Test Mode checkout. Captured test payments update orders, stock, and the test treasury. Shoppers use the API's container-local address for their browser runner. The container needs outbound HTTPS access to Razorpay. Pause the automatic shopper schedule in Operations if needed.

Open access lets visitors use the admin dashboard, view customer and order data, change inventory, and reset the test store. Use a database dedicated to this public project and enter only test customer information.

Set the Razorpay test key and secret before redeploying. Startup validates the test key prefix and requires the matching secret. If you configure `NOVA_TRUSTED_PROXY_IPS`, use the Coolify proxy's IP on the network it shares with the API.

4. In the Vercel project's server-side environment, set `NOVA_BACKEND_URL=https://api.example.com` with your API domain and redeploy Vercel. Use the origin without `/api` or `:8000`.
5. Deploy in Coolify. In **Persistent Storage**, confirm that the volume for `/app/.runtime` stays attached across redeploys. Coolify reads the Dockerfile check on `/api/live` automatically. `/api/ready` checks storage and AI readiness separately and can return `503` during an Ollama outage while the store API stays available. [Coolify health checks](https://coolify.io/docs/applications/builds/docker-compose#health-checks)

### Verify the deployment

```sh
curl -fsS https://api.example.com/api/live
curl -fsS https://api.example.com/api/health
curl -fsS https://api.example.com/api/ready
curl -fsS https://ai-growth-commerce-agentic-store.vercel.app/api/health
curl -fsS https://ai-growth-commerce-agentic-store.vercel.app/api/admin/buyers
curl -fsS https://ai-growth-commerce-agentic-store.vercel.app/api/v1/office/models
curl -fsS https://ai-growth-commerce-agentic-store.vercel.app/.well-known/ap2-manifest.json
```

`/api/live` returns `alive: true`. Once Ollama is ready, `/api/health` reports `ai_ready: true` and `/api/ready` reports `ready: true`. The Vercel request should return the same JSON health response. On the server, verify Docker DNS and Ollama from the API container without opening a host port:

```sh
docker exec YOUR_NOVA_API_CONTAINER python -c 'from backend.ollama_loader import get_base_host, get_available_models; print(get_base_host(), get_available_models())'
```

In Vercel, use the `frontend` root, Vite, `npm run build` and output `dist`. Include repository source files outside the root directory so the Agent Office assets are available. On the public API, verify that `/api/health` reports `razorpay_test: true` and `payment_configured: true`, and that `/api/admin/buyers` reports `mode: razorpay_test`. In **AI shoppers**, trigger a shopper and check **Orders & delivery** and **Treasury & salaries** for the captured test order. Open `/office/` and send a short message to check streaming. Open `/system` for the architecture explorer.

An existing Coolify volume gets a separate SQLite database at `/app/.runtime/gateway-test/nova.sqlite3` for Razorpay Test Mode. With a dedicated PostgreSQL DSN, point Nova at a separate test database before switching profiles. The test store starts from the repository catalog unless you restore a backup of the local test store. Stop the workers before restoring a backup and keep local customer and payment data out of Git.

To run this API-only configuration outside Coolify, use a private env file with the same runtime settings and run `docker compose --env-file .env.docker -f compose.coolify.yaml up -d --build`. Its `api` service accepts requests from peers on its Docker networks.

### Optional local Docker storefront

To run the storefront, Operations, and Agent Office locally with the bundled Ollama, include the web override:

```sh
docker compose -f compose.yaml -f compose.web.yaml up --build -d --wait
```

Open [Nova on port 8080](http://127.0.0.1:8080/). The web image also contains Agent Office. Use `NOVA_DOCKER_API_TARGET=api-browser` for automated local Razorpay test buyers, which need Chromium.

## Start the project

Use two terminals from the project directory. Python 3.13+ and Node 20.19+ or 22.13+ are required.

**Terminal 1 — backend**

```powershell
# Copy .env.example to .env only when .env does not already exist.
uv run run.py
```

If port 8000 is occupied, check the [existing API health endpoint](http://127.0.0.1:8000/api/health). Keep using the storefront if Nova is already running. To change the API port, launch with `uv run run.py --port 8001` and set `NOVA_API_TARGET=http://127.0.0.1:8001` in the frontend terminal before starting Vite. Keep one worker for each local store database.

**Terminal 2 — frontend**

```powershell
cd frontend
npm ci
npm run dev
```

| Service | Address |
| --- | --- |
| Storefront | http://127.0.0.1:5173/ |
| 3D architecture, guided flows and graphs | http://127.0.0.1:5173/system |
| Operations, live activity, agents | http://127.0.0.1:5173/admin |
| Optional agent office visualization | http://127.0.0.1:5173/office/ |
| Backend API | http://127.0.0.1:8000/ |
| API documentation | http://127.0.0.1:8000/docs |
| GPU and runtime health | http://127.0.0.1:8000/api/health |

The backend does **not** serve the React app or an admin HTML page. Vite owns the frontend and proxies `/api`, `/static`, and `/.well-known` to the API. For a separate production-style frontend preview, run `npm run build` followed by `npm run preview` in `frontend/`; its address is port 4173.

`python run.py` deliberately runs a single backend worker without automatic reload. The API starts the embedded worker once. Frontend source changes still use Vite hot reload.

For backend development, `.\.venv\Scripts\python -m uvicorn backend.main:app --reload --reload-dir backend --reload-dir agents_office/app` also works. Keep only one backend instance running against a data directory. Use the explicit venv Python to avoid another Python installation's launcher.

On Windows, legacy JSON writes use atomic replacement and briefly retry file-sharing conflicts (`WinError 5`, `32`, or `33`), such as a reader or scanner holding the previous snapshot. Persistent permission failures remain visible and preserve the previous file. Startup also generates the complete OpenAPI schema before starting agents, so an undefined request model cannot remain hidden until `/docs` is opened.

## GPU model and autonomous agents

### Vercel frontend with an ngrok backend

Use `frontend` as the Vercel project root (Vite, build `npm run build`, output `dist`).
Run the backend locally with `.venv/bin/python -m uvicorn backend.main:app --host 127.0.0.1 --port 8000`
and forward it with `ngrok http 8000`. Keep both processes running.
Set the Vercel server environment variable `NOVA_BACKEND_URL` to the ngrok HTTPS origin, without `/api`,
and redeploy when it changes. The existing `VITE_API_BASE_URL` setting is supported as a server fallback.
Vercel builds use relative browser API URLs regardless of that legacy setting.
`frontend/api/backend.js` proxies `/api/*` and `/static/*`, preserves owner bearer tokens,
and skips ngrok's browser warning so API calls return JSON and images return image bytes.
Check `/api/health` on the Vercel domain: it must return JSON, not the SPA HTML.
The proxy does not supply ngrok Basic Auth credentials. The local demo's public deployment limitations below still apply.


The provided local configuration uses the installed **qwen3:0.6b** model. Install it with `ollama pull qwen3:0.6b` on another machine. Ollama must be running on port 11434.

```dotenv
OLLAMA_MODEL=qwen3:0.6b
OLLAMA_BASE_URL=http://localhost:11434/v1
OLLAMA_NUM_CTX=4096
AI_ENABLED=true
BACKGROUND_AGENTS_ENABLED=true
BUYER_SIMULATION_ENABLED=true
PAYMENT_MODE=demo
FRONTEND_URL=http://127.0.0.1:5173
```

Each process uses the configured `OLLAMA_MODEL` and a single inference lane. Ollama uses a compatible GPU when available, can split the model between GPU and CPU when VRAM is limited, and falls back to CPU when needed. Nova checks that Ollama has loaded the configured model before running inference. If the local model is unavailable, the store API stays up and Operations offers **Retry model load**.

Qwen 3 0.6B uses native Ollama tool calling. The server validates the requested tool and its arguments before executing a lookup, then sends the customer-visible result to the model to write the store chat reply. If the model cannot produce a usable final reply, the server displays the verified lookup directly. The catalog and permission checks remain authoritative.

The Operations dashboard shows model name, VRAM bytes, processor placement, completed inference requests, agent states, and session cycle counts. The **Live activity** view refreshes every two seconds and includes start, completion, error, audit, and shopper events. Inter-agent messages can be included with the Messages checkbox. Activity is saved to the active store. The most recent 500 log entries are retained.

Run `ollama ps` to check where the model is loaded. The **Processor** column reports `100% GPU`, `100% CPU`, or a split between the two. [Ollama processor documentation](https://docs.ollama.com/faq#how-can-i-tell-if-my-model-was-loaded-onto-the-gpu)

A larger model can be selected by installing it and changing `OLLAMA_MODEL`, then restarting the backend. Larger models may need more system memory and run more slowly on CPU. Catalog discovery uses actual product categories and budget filters to account for the small default model's limited reasoning ability.

## Shopping and management

- Storefront: category/search filters, sorting, stock availability, bag quantities, checkout, order history, and Nova Copilot.
- Operations: live activity, manual fleet/individual runs, schedules, products, stock, orders, treasury, salaries, shoppers, campaigns, refunds, reviews, and CEO chat.
- Price floors, stock limits, refund windows, and legal order transitions are validated in the backend.
- Checkout intents are bound to customer and cart, expire, and reject replay that would create a duplicate order. Treasury accounting is applied once.

Background agents change the store: they audit and adjust prices, restock within the treasury budget, dispatch/advance orders, review feedback, and coordinate through persisted messages. Synthetic shoppers create demo purchases and reviews. A low treasury balance can legitimately block restocking; the activity stream records those decisions.

## Follow a request

Open **How it works** at `/system`. Drag to rotate the 3D map, select any of the six components, or follow Product search, Checkout or Refund step by step. A keyboard-accessible list is available if WebGL fails. The walkthrough illustrates the code paths. Graphs use live aggregates from `GET /api/system/overview?days=7` or `days=30`. Daily counts use UTC creation dates. Status counts cover all recorded orders, including completed orders. Inventory bars show current units. Model counters reset with the API process.

1. FastAPI validates requests and scopes orders and carts to the signed-in customer in server mode. The public catalog omits wholesale costs. Operations uses a separate owner endpoint.
2. When AI is enabled, Qwen selects a read-only store tool through native Ollama tool calling. Nova checks the tool and its arguments before running it. With AI disabled, Nova uses its built-in store lookups. The application renders prices, stock and orders from store data. Nova stores the last 24 messages per customer and keeps ordered product IDs for follow-ups, including “compare the first two” and “add the second one”. A request for checkout always goes to customer review. Owner chat has a separate read-only history and looks up inventory, sales, orders, treasury and agent activity. Each chat has a clear-history control. Local demo identity selection is for testing. Use protected access for real accounts. The Office dispatcher can pass a short task to an allowed specialist. File uploads, arbitrary SQL and third-party model overrides are disabled.
3. The backend uses the local Ollama chat endpoint with thinking disabled and bounded output. It checks for sensitive input, screens output, validates tool arguments and prioritizes interactive requests. The default waiting capacity is eight and admission timeout is 12 seconds. A rejected or unavailable model leaves catalog and checkout controls usable. Prompt filters are defense in depth. Authorization and business constraints must stay in application code.
4. A payment intent binds an owner, an itemized quote, a delivery address and a 15-minute stock hold. The same idempotency key reuses a matching quote. A confirmed payment writes the order, stock change, treasury entry and event in a SQL transaction. An interrupted checkout can be checked from the bag. Demo holds can be released immediately.
5. The embedded worker delivers events and scheduled work. From **Operations → Agent fleet**, review schedules, pause or resume specialists, request a cycle, and inspect failed deliveries.

## Storage and recovery

SQLite is the default. The first local demo uses a copy of the repository’s JSON seed in `.runtime/store`. The active database is `.runtime/store/nova.sqlite3`. Protected demo and gateway defaults use separate `.runtime/server` and `.runtime/gateway` directories and copy only the catalog. A custom `NOVA_DATA_DIR` must contain a valid `inventory.json` before the first start. Never share a directory or database across demo and gateway environments.

- Set `NOVA_DATABASE_URL` to a dedicated PostgreSQL connection string for PostgreSQL. Leave it empty for SQLite. Both use the schema in `backend/schema.sql`. The first startup imports missing collections and verifies their contents. Existing SQL records take precedence on restart.
- Orders, users, inventory and payment intents are keyed entities with JSON bodies and indexed fields. Agent state and other collections use JSON documents. The ledger records integer paise. Some operations still read whole collections and serialize writes. Measure before scaling.
- Stop writers before backing up or restoring. Preserve the complete runtime directory and, for PostgreSQL, take a database backup with `pg_dump`. Restore to an isolated directory or database and compare stock, order counts and treasury before switching over. Changing the DSN alone does not move data between SQL databases. `NOVA_STORAGE=json` is a legacy local test adapter without SQL transaction guarantees.
- Keep the default single-process setup for local use. To run the worker separately, set `NOVA_WORKER_MODE=external` for both processes, start exactly one `python -m backend.worker` and one API with the same database and runtime path. Job claims have a five-minute lease and five attempts. Delivery is at least once. Review side effects before retrying. Each process has independent model admission and rate limits. Use the embedded mode for a single shared inference lane.
- `/api/live` reports process liveness. `/api/ready` checks SQL connectivity, the external heartbeat when enabled, and local model readiness when AI is enabled. `/api/admin/jobs` lists outstanding jobs and `POST /api/admin/jobs/{id}/retry` requeues a failed job.

## Access and payments

Open access is the default. Storefront profiles and Operations are available without sign-in. Visitors share the store's data and can modify it through the admin API. Use a trusted network or an authenticating reverse proxy. For built-in protection with `compose.yaml` or a native deployment, set `NOVA_ACCESS_MODE=server`, a unique `NOVA_ADMIN_TOKEN` and `NOVA_CUSTOMER_TOKENS` as a JSON object mapping user IDs to unique random tokens of at least 32 characters. Generate each with `python -c "import secrets; print(secrets.token_urlsafe(32))"`. The frontend then presents the corresponding sign-in forms. Keep tokens out of Git and browser build variables.

Payment verification, webhook signatures and server-side credential protection remain enabled. Live payment mode never charges synthetic shoppers and does not allow test-store resets. Shopper simulation can be enabled separately with `BUYER_SIMULATION_ENABLED=true`. For local payment testing only, explicitly set `PAYMENT_MODE=demo` or use the Razorpay test profile.

### Test Razorpay with customer approval

Demo checkout charges no money and never grants a mandate automatically. To use hosted Razorpay test checkout on localhost, put the test key ID and secret in the root server .env and start the API with `python run.py --razorpay-test`. Alternatively set `PAYMENT_MODE=razorpay_test` and restart the API. This profile requires an rzp_test_ key and SQL storage. It starts with the catalog in .runtime/gateway-test by default. Keep custom database URLs and data directories separate from live data. Leave the frontend on its usual development port.

1. Add an item, enter the delivery address and select **Review AP2 checkout**, or ask Nova for “AP2 checkout”.
2. Review the products, quantities and price. Approve a single checkout of up to ₹25,000. Complete the hosted test payment in Razorpay.
3. If the window closes, open the bag again. **Check payment status** reconciles the provider record. **Resume Razorpay checkout** checks the same order before reopening it. An authorized payment awaits capture. Contact the store about a late capture before starting another payment.

Nova implements a local human-present test flow. The server signs a 15-minute quote covering the exact SKUs, variants, quantities, prices, customer and delivery address. After review, the browser checks the quote and signs separate [checkout](https://ap2-protocol.org/ap2/checkout_mandate/) and [payment](https://ap2-protocol.org/ap2/payment_mandate/) mandates using a non-exportable P-256 key. Nova verifies both signatures, links the transaction hash to the Razorpay order notes and checks the approval again during settlement. A repeated approval cannot create a second gateway order.

Nova acts as the local test wallet and verifier. The temporary browser key demonstrates possession for one approved quote. It does not authenticate a real-world identity, enroll an external wallet or authorize unattended payments. Razorpay Standard Checkout authenticates the instrument and captures the payment. Only the transaction hash is forwarded in payment notes. Use test data only.

In this profile, **Operations → AI shoppers** runs buyer checkouts through Razorpay Test Mode. Each shopper selects an in-stock item, signs the exact checkout and payment mandates using Nova’s local synthetic buyer credential, and completes Razorpay’s hosted Netbanking mock-bank payment in Chromium. Nova checks the callback and fetches the captured payment before it records the order, deducts stock and credits the test treasury. Open **Orders & delivery** to see the confirmed order.

Install Node dependencies in frontend and run npx playwright install chromium there before starting the buyer fleet. The scheduler starts with the specialist agents and AI shoppers enabled by default. Operation controls preserve an explicit pause across restarts. Use **Operations → AI shoppers** to run one shopper or the full fleet on demand. The runner uses the local API directly, requires a test key, and verifies the mock bank before submitting a payment. A pending payment is reconciled or resumed before the worker starts a new one.

**Reset store data** takes priority over scheduled work and stops automated test checkout. It clears local orders and checkout holds. Existing test transactions remain available in the Razorpay Dashboard.

For a browser test on port 5173, start with an empty bag and ask Nova to “order NOVA AeroPods Pro ANC Wireless Earbuds”. Confirm the reviewed bag and look for the Razorpay **Test Mode** ribbon. Choose Netbanking and select **Success** on the mock bank page. Check the verified approval on the receipt, one sale in Treasury, the stock decrement and the cleared bag. Use an order ID in either chat to verify the same record.

### Protected gateway

For a protected gateway configure protected access, SQL storage, `PAYMENT_MODE=razorpay`, test credentials and a separate `RAZORPAY_WEBHOOK_SECRET`. Register `POST /api/payment/webhook` for `payment.captured`, `refund.processed` and `refund.failed`. The server verifies raw-body signatures and persists deliveries before acknowledging them. It checks captured payment amount, currency and order with the gateway. A pending or uncertain refund pauses fulfillment. Reconcile late or missing captures and ambiguous refunds against provider records before taking further action. No live charge was used during development. AP2, zero-tax policy, carrier tracking and simulated shoppers are demonstrations.

## Rebuild and verify

Use an activated virtual environment in the repository root. Both frontend packages have lockfiles.

```powershell
.\.venv\Scripts\Activate.ps1
python -m pytest -q tests
python -m pytest -q agents_office/tests
python -m ruff check backend tests
npm --prefix agents_office/frontend ci
npm --prefix agents_office/frontend run lint -- --max-warnings=0
cd frontend
npm ci
npm run lint -- --max-warnings=0
npm test
npm run build:all
npx playwright install chromium
$env:NOVA_ISOLATED_BROWSER='1'
$env:NOVA_DISPOSABLE='1'
npm run test:e2e
```

The isolated browser harness starts a disposable SQLite API on port 18282 and a frontend on 15282. It disables the model, shoppers and scheduler. The checkout test writes to the disposable store. Leave `NOVA_DISPOSABLE` unset when targeting an existing store. To exercise PostgreSQL, point `NOVA_TEST_POSTGRES` at an empty test database and run `python -m pytest -q tests/test_sql_workflow.py` from the root. The optional Razorpay test is skipped unless explicitly enabled with `--run-external` and test credentials.

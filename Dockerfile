# syntax=docker/dockerfile:1

FROM node:22-slim AS frontend-dependencies
WORKDIR /build
COPY frontend/package.json frontend/package-lock.json ./frontend/
RUN npm --prefix frontend ci

FROM frontend-dependencies AS frontend-build
COPY agents_office/frontend/package.json agents_office/frontend/package-lock.json ./agents_office/frontend/
RUN npm --prefix agents_office/frontend ci
COPY frontend ./frontend
COPY agents_office/frontend ./agents_office/frontend
RUN VITE_API_BASE_URL= npm --prefix frontend run build:all

FROM python:3.13-slim-bookworm AS api
WORKDIR /app
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
COPY requirements.txt requirements-dev.lock ./
RUN pip install --no-cache-dir -r requirements.txt -c requirements-dev.lock \
    && groupadd --gid 10001 nova \
    && useradd --uid 10001 --gid nova --create-home nova \
    && install -d -o nova -g nova /app/.runtime /app/uploads /app/frontend
COPY backend ./backend
COPY agents_office/app ./agents_office/app
COPY static ./static
COPY data/inventory.json ./data/inventory.json
COPY --chmod=755 deploy/docker/start-api.sh /usr/local/bin/start-api
USER nova
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=60s --start-interval=5s --retries=3 \
    CMD ["python", "-c", "from urllib.request import urlopen; urlopen('http://127.0.0.1:8000/api/live', timeout=3).close()"]
CMD ["start-api"]

# Optional runtime for automated Razorpay test checkouts.
FROM api AS api-browser
USER root
ENV PLAYWRIGHT_BROWSERS_PATH=/opt/playwright
COPY --from=frontend-dependencies /usr/local/bin/node /usr/local/bin/node
COPY --from=frontend-dependencies /build/frontend/node_modules/playwright ./frontend/node_modules/playwright
COPY --from=frontend-dependencies /build/frontend/node_modules/playwright-core ./frontend/node_modules/playwright-core
COPY frontend/scripts/razorpay-test-buyer.mjs ./frontend/scripts/
RUN node frontend/node_modules/playwright/cli.js install --with-deps --only-shell chromium \
    && rm -rf /var/lib/apt/lists/*
USER nova

FROM nginxinc/nginx-unprivileged:1.28-alpine AS web
COPY deploy/docker/nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=frontend-build /build/frontend/dist /usr/share/nginx/html

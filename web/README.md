# clamav-ntfy web UI

Nuxt console for the ClamAV scan service. In production the static build is served by the API (`WEB_DIST`); locally use the dev server.

## Develop

Requires Node 22+ and Yarn 4; run `corepack enable` once so `yarn` matches the `packageManager` pin in `package.json`.

```sh
# API on :8080
NTFY_TOPIC=dev SCAN_PATH=/tmp python -m api

# UI on :3000 (proxies /api → CLAMAV_API_URL)
yarn install
yarn dev
```

## Production static build

```sh
yarn generate
# Output: .output/public  → set WEB_DIST to this path for python -m api
```

## Scripts

- `yarn format-check` / `yarn format`
- `yarn lint-check`
- `yarn build` / `yarn generate`

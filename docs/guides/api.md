# HTTP API

[Back to docs index](../README.md)

Search, parse, convert, and compare screenplays over HTTP. You host the server. Authentication is off until you set `RTFS_API_KEYS`, so set it before you expose a port.

[![A protected request is authenticated and rate limited before a provider lookup or an inline v2 parse or conversion.](../diagrams/api-request.svg)](../diagrams/api-request.html)

## Installation

```bash
pip install "pyrtfs[api]"
```

## Starting the Server

```bash
rtfs serve --host 0.0.0.0 --port 8000 --cache-url disk://~/.cache/rtfs
```

Query the running server:

```bash
curl -s "http://127.0.0.1:8000/health"
curl -s "http://127.0.0.1:8000/search?q=The%20Matrix&source=all"
curl -s -X POST "http://127.0.0.1:8000/parse" \
  -H "Content-Type: application/json" \
  -d '{"query_or_url": "The Matrix", "source": "all"}'
curl -s "http://127.0.0.1:8000/metrics" | head
```

When `RTFS_API_KEYS` is set, send the key on protected requests. `/health` stays public. `/metrics` is public by default and follows the configured authentication and rate limit when `RTFS_METRICS_PUBLIC=false`.

```bash
curl -s -H "X-API-Key: $RTFS_API_KEY" "http://127.0.0.1:8000/stats?query_or_url=The%20Matrix"
```

Programmatic usage:

```python
from rtfs.api import create_app

app = create_app(cache_url="memory://")
```

## Endpoints

| Method | Path | Parameters / Body | Description |
| :--- | :--- | :--- | :--- |
| `GET` | `/health` | - | Returns `{"status": "ok"}`. Remains public when API keys are set. |
| `GET` | `/metrics` | - | Prometheus text exposition metrics (`rtfs_http_requests_total`, `rtfs_http_rate_limited_total`). Public by default. |
| `GET` | `/search` | `q`, `source=all`, `allow_transcript=false` | Searches configured providers and returns ranked `SearchResult` objects. |
| `POST` | `/parse` | `{"query_or_url": "...", "source": "all", "allow_transcript": false}` | Fetches and parses a script into a `ScriptDocument` JSON payload. |
| `GET` | `/stats` | `query_or_url`, `source=all` | Computes scene, dialogue/action, and normalized character statistics. |
| `POST` | `/v2/parse` | `content`, `content_type`, optional `title` | Parses inline content into an AST v2 document and returns parser diagnostics. |
| `POST` | `/v2/convert` | Same fields as `/v2/parse`, plus `target_format` and optional `strict` | Returns the converted script and any export losses. |
| `POST` | `/v2/diff` | `before`, `after`, optional `before_snapshot` and `after_snapshot` | Semantic diff report. Identity mode when both snapshots are supplied. |
| `POST` | `/v2/identity/init` | `document`, `lineage_id`, `revision_id` | Starts a lineage and returns its identity `snapshot`. |
| `POST` | `/v2/identity/advance` | `snapshot`, `before`, `after`, `revision_id`, optional `decisions` | Advances the lineage, or returns status `pending` with the decisions it needs. |
| `POST` | `/v2/patch` | `before`, `after`, `before_snapshot`, `after_snapshot` | Compiles a semantic `patch`. |
| `POST` | `/v2/patch/apply` | `patch`, `document`, `snapshot`, optional `target_format` and `strict` | Applies the patch to its exact source revision and returns the revised document. |

### Parse and convert inline scripts

Both endpoints take a JSON body with `content` and a `content_type` of `fountain`, `fdx`, `html`, or `text`. The optional `title` defaults to `Untitled`. The server parses the supplied text directly without contacting screenplay providers. Both routes follow the API's configured authentication and rate limit.

`/v2/parse` returns `document`, `diagnostics`, and parser metadata, including `native_v2`. `/v2/convert` accepts `target_format` values `json`, `fountain`, `fdx`, and `txt`. It returns `content`, `format`, `media_type`, `schema_version`, and `losses`. Set `strict: true` to reject unsupported semantic data when exporting Fountain, FDX, or plain text. A strict export rejection returns HTTP `422` with `detail.error` and `detail.losses`.

### Semantic revision

The revision endpoints share the [semantic revision pipeline](../semantic-revision.md#revision-surfaces-milestone-19d) with the CLI and MCP server. Documents are AST v2 JSON objects, such as the `document` field of a `/v2/parse` response. Snapshots and patches are the JSON objects these endpoints return; send them back unchanged. A snapshot binds the exact document it was created for, so keep each document as returned and do not re-parse it.

A typical flow parses two drafts, calls `/v2/identity/init` on the first, `/v2/identity/advance` to the second, then `/v2/patch`. `/v2/patch/apply` returns `status` (`applied` or `already_applied`), `patch_id`, the revision IDs, `format`, `content`, `losses`, and `element_ids`.

Failures return a structured `detail` with `status`, `code`, and `error`. A revision that is not the patch's exact source returns HTTP `409` with `detail.status` `conflict` and a `detail.conflicts` list. Invalid documents, snapshots, patches, and strict export losses return HTTP `422`.

## Docker & GHCR Deployment

Run `rtfs serve` with `tesseract-ocr` (`pyrtfs[ocr]`) and a `redis://` cache backend in one command:

```bash
docker compose up -d
```

Or pull the multi-arch (`linux/amd64`, `linux/arm64`) GHCR image directly:

```bash
docker run -d -p 8000:8000 -e RTFS_CACHE_URL=memory:// ghcr.io/atacanymc/rtfs:latest
```

`latest` follows the `main` branch. Releases after `0.1.15` also publish a version tag, such as `ghcr.io/atacanymc/rtfs:X.Y.Z`; use it for deployments. Images are signed; see [how to verify one](../../SECURITY.md#verifying-docker-images).

## Environment Variables & Error Responses

| Variable / Status | Description |
| :--- | :--- |
| `RTFS_CACHE_URL` | Cache backend URI (`disk://~/.cache/rtfs`, `redis://redis:6379/0`, `memory://`, `none://`). |
| `RTFS_API_KEYS` | Comma-separated API keys. The server also accepts `API_KEYS` as a fallback. An empty key list disables authentication. |
| `RTFS_RATE_LIMIT` | Requests per client in a sliding 60-second window. Default `60`. Set to `0` to disable rate limiting. |
| `RTFS_METRICS_PUBLIC` | Default `true`. Set to `false` to apply the configured authentication and rate limit to `/metrics`. |
| `200 OK` | JSON payload (`list[SearchResult]`, `ScriptDocument`, or `ScriptStats`). |
| `401 Unauthorized` | Missing or invalid API key when `RTFS_API_KEYS` is configured. |
| `404 Not Found` | Returned by `/parse` and `/stats` when no matching script is found (`LookupError`). |
| `409 Conflict` | Returned by `/v2/patch/apply` when the document is not the patch's source revision. |
| `422 Unprocessable Entity` | Invalid v2 input, snapshot or patch, or a strict export loss. |
| `429 Too Many Requests` | Client exceeded `RTFS_RATE_LIMIT` requests per minute. |

Clients can send `X-API-Key` or `Authorization: Bearer <key>`. Both headers share the same quota for a given key. Each configured key has its own quota. With authentication disabled, the quota is per client IP. Quotas are tracked in memory by each server process.

## Bruno API Collection

The [Bruno collection](../../bruno/bruno.json) checks health, public metrics, search, parse, stats, both inline v2 endpoints, and the revision flow. The provider-backed `/search`, `/parse`, and `/stats` checks require access to the configured providers or a populated cache.

1. Start the server with `rtfs serve --host 127.0.0.1 --port 8000`.
2. Open the `bruno/` folder and select the `local` environment.
3. For a server with API keys enabled, set `apiKey` in your local Bruno environment or pass it with the CLI's `--env-var` option. Keep real credentials out of committed files.
4. From the repository root, run `make bruno-test` for the default local server.

### Run the v2 requests locally

The v2 requests include a Fountain scene in the request body. They check the native parse result and a strict Fountain export with no reported losses. With the local server running, execute just these two requests.

```bash
cd bruno
npx @usebruno/cli run v2-parse.bru v2-convert.bru --env local
```

### Run the revision flow

The [revision folder](../../bruno/revision) runs seven chained requests on the Gallery example: parse both drafts, start and advance the identity lineage, diff, compile the patch, and apply it as strict Fountain. Each request stores its result in a runtime variable for the next one. It needs no providers.

```bash
cd bruno
npx @usebruno/cli run revision --env local
```

### Authentication and rate limit checks

The separate [auth suite](../../bruno/auth) uses protected metrics so it can run without screenplay providers. Use a dedicated local server with two test keys and a one-request quota.

```bash
RTFS_API_KEYS=bruno-demo-one,bruno-demo-two RTFS_RATE_LIMIT=1 RTFS_METRICS_PUBLIC=false \
  rtfs serve --host 127.0.0.1 --port 8000 --cache-url none://
```

In another terminal, run the requests in order.

```bash
cd bruno
npx @usebruno/cli run auth --env local \
  --env-var apiKey=bruno-demo-one --env-var secondApiKey=bruno-demo-two
```

The suite expects `401` without a key, `200` for the first key via `X-API-Key`, `429` for the same key via Bearer, and `200` for the second key via Bearer. Restart the test server or wait 60 seconds before rerunning.

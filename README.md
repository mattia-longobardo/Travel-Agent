# Travel Agent

Self-hosted AI travel planning assistant on `travel.longobardo.me`. A LangGraph multi-agent backend (FastAPI) and a Next.js 16 frontend, connected through Server-Sent Events, find and compare flights, hotels and flight+hotel packages by dates, budget and preferences. Search data comes from six MCP providers (see Search providers) through the native Python MCP client (`mcp` SDK, pinned). `GET /api/health/mcp` (admin only) checks every provider (`ok`, `degraded` = some answer, 200; `unavailable` = none, 503; cached 30 s, one check at a time). Multi-user, with per-user chat history, sharing and autosave to PostgreSQL.

## Architecture

- **Backend** (`backend/`, FastAPI): a LangGraph graph `understand → (ask) → plan → (choose) → flight/hotel/package → optimizer → presenter`. `understand` reads only the new message against the saved brief (one LLM call: intent `new_search | keep | chat` and a `BriefDelta`; origin from browser geolocation). `ask` (missing brief fields) and `choose` (destination proposals) stop the run with `interrupt()`: the next message resumes them with the answer, so a turn never re-reads the chat. The budget question ends with a minimum (`1500 € o più`, stored as `budget_min_per_person`: no ceiling, cards ranked quality first); for one named destination its brackets come from a quick search (one period, 20 s per provider: quartiles of the prices per person), else the fixed brackets 500/750/1000/1500. `plan` resolves the destinations (the last ones on `keep`, the named place or hotels, or 3-5 proposals). A request for better places ("posti migliori") after a search is a `keep`, not new proposals. `optimizer` puts the cards within the budget first, best quality first (stars, then review score), then the price; with a minimum of 4★ or more, homes (no stars) are not searched unless the user asked only for homes. The search agents ask the provider registry for a capability, never a tool. The agent state (brief, destination episode, this turn's cards; no chat history and no raw offers) is checkpointed to PostgreSQL (`AsyncPostgresSaver`, `checkpoint_*` tables, see Data retention).
- **SSE contract**: `POST /api/chats/{chat_id}/messages` streams JSON lines: `agent_step` (`running` when a node starts, `done` when it ends), `question` (an interrupt of `ask` or `choose`: stops the stream, the next message answers it), `package` (streamed by the Presenter as each card is ready, before the summary), `failures` (providers that did not answer this turn), `message`, `done`.
- **Frontend** (`frontend/`, Next.js 16, React 19, Tailwind v4, shadcn/ui): `/login` and the chat at `/` (agent timeline, question chips, package cards).
- **Data**: shared PostgreSQL (`db_internal`) for users, chats, messages and settings; shared Redis DB 4 for sessions and DB 8 for the search cache.
- **Search providers** (`app/agent/providers/`): a `ProviderRegistry` with capabilities `search_flights`, `search_stays`, `search_packages`, `enrich`, `checkout`. Each MCP is an adapter `SearchQuery → MCP tool → Offer` (price per person in EUR, `provider`, opaque checkout ids or a deeplink on the provider's domain). A new MCP is one adapter in `ADAPTERS`. Policies per provider, shared by the whole process: at most `Adapter.concurrency` calls in flight, one retry with backoff on transient errors (timeout, connection, 5xx), a circuit breaker (5 consecutive transient failures skip the provider for 60 s, then one trial call; contract errors such as a tool removed upstream (`UnknownTool`) or a tool error never count) and a 75 s deadline per query. Offers that do not match the `Offer` contract are dropped. A provider that fails adds no offers and does not block the others: `search` returns it in `failures`, the user reads which source is missing ("Fonti non disponibili in questa ricerca: hotel e case (lastminute)") and the failure is a `provider` span in `run_telemetry`. The checkout redirect and the property page call lastminute through `ProviderRegistry.direct` (allowlist, concurrency and breaker, no cache, no retry; only transient errors count in the breaker, so a bad id from one client cannot switch the provider off). Per-user limits: 10 checkout links and 30 property pages per minute (`429` above).

  | Provider | Capability | Transport | Tools allowed | Pin |
  |---|---|---|---|---|
  | lastminute | flights, stays, checkout | remote HTTP | 6 search/checkout tools (`search_flight_and_hotel_package` was removed upstream) | — |
  | Kiwi.com | flights | remote HTTP | `search-flight` | `tools/list` sha256 |
  | fli (Google Flights) | flights | stdio, `/opt/fli` (commit `f43a92d`, v0.11.1) | `search_flights` | build commit + our lock `backend/mcp-servers/fli/uv.lock` |
  | trivago | stays (not with a requested area) | remote HTTP | 3 `trivago-*` | `tools/list` sha256 |
  | Open-Meteo | enrich: weather | stdio, `/opt/open-meteo-mcp` (`open-meteo-mcp-server@2.5.7`) | `geocoding`, `weather_forecast`, `weather_archive` | lockfile |
  | OctoTrip | enrich: car rental (affiliate links) | remote HTTP | `search` | `tools/list` sha256 |

  Security Gatekeeper conditions: tools outside the allowlist are never indexed by `McpManager`; a `tools/list` whose hash differs from the pin disables the provider (error in the log and in `/api/health/mcp`) until a new verdict updates the pin; trivago gets fixed `IT`/`IT_IT`/`EUR`; OctoTrip never gets the driver age; fli runs only on stdio and reaches only `*.google.com` through the CONNECT allowlist proxy (`egress.py`), Open-Meteo only `*.open-meteo.com`; both stdio servers run as UID/GID 1001 through `/usr/local/sbin/mcp-sandbox` (`sandbox/mcp-sandbox.c`: fixed target UID/GID 1001, no argument chooses it, `CAP_SETUID`/`CAP_SETGID`, executable only by GID 1000, so it cannot lead to UID 0), so they cannot read the backend environment in `/proc/<pid>/environ`; tool output is parsed as data and never reaches the LLM.
- **LLM contracts** (`app/agent/contracts.py`): every JSON answer of the LLM is a Pydantic model (`BriefDelta`, `SearchPlan`, the classifiers); its strict schema goes to the API and the answer is validated. An invalid answer moves to the fallback model; invalid on both raises `LLMOutputError` and the node shows its error message or uses its deterministic fallback.
- **Search cache** (`app/agent/search_cache.py`): the results of the MCP search tools stay in Redis for `SEARCH_CACHE_TTL_SECS` (default 15 min), key `search:<provider>:<tool>:<sha256 of the sorted arguments>`; identical calls in flight run once. Errors are not cached. Checkout (cart and link) always calls the provider, so the price is checked again.
- **Chat traces** (`app/tracing.py`, Phoenix): with `PHOENIX_COLLECTOR_ENDPOINT` set, every agent turn is one OpenInference trace in the Phoenix project `PHOENIX_PROJECT_NAME`: root span `chat_turn` (user message, final answer, `session.id` = chat id, `user.id` = user id), the LangGraph nodes, every LLM call (prompt, answer, tokens; OpenAI instrumentor) and every MCP call (`TOOL` span: arguments, full result up to 500k characters, cache outcome). Chat analysis is done in Phoenix; the app keeps only the cost page. The export is batched in a background thread: when Phoenix is down the spans are dropped with a log line and the chat is not affected. FastAPI's native HTTP spans are off.
- **Telemetry** (`run_telemetry`, admin page "Costi" `/admin/costs`, API `/api/admin/costs`): per run, tokens per model with `cached_tokens`, search cache hits and misses, and `spans` (one per node, MCP call and LLM call: start, duration, outcome; one `provider` span per provider with calls and last error).
- **Image**: one container (`travel-agent`). `entrypoint.sh` runs the migrations, then FastAPI on `:8000` and Next.js on `:3000`; Next.js proxies `/api` to the backend on loopback. Traefik routes to `:3000` on `proxy_public`.

## Run

```bash
make help      # list the targets
make install   # frontend dependencies (the backend runs through uv)
make lint      # ESLint on the frontend
make test      # backend tests (SQLite + fakeredis) and frontend tests; the checkpointer tests also need TEST_POSTGRES_CONNINFO (a disposable Postgres, as in CI)
```

Release: push a tag `vX.Y.Z` on `main`; `.github/workflows/release.yml` publishes `ghcr.io/mattia-longobardo/travel-agent:vX.Y.Z` and `:latest` (public). The homeserver runs `:latest` from the homelab `travel/` stack and Watchtower updates it; `docker-compose.yml` here is for local runs only.

## Configure

Copy `.env.example` to `.env` and fill it in. On the homeserver the variables are rendered from Infisical (`/travel/travel-agent`) into `travel/.env` of the homelab stack.

| Variable | Purpose |
|---|---|
| `TRAVEL_HOST` | Public hostname (Traefik rule) |
| `TZ` | Time zone |
| `SESSION_SECRET` | Session signing key (32+ chars) |
| `POSTGRES_USER`, `POSTGRES_DB`, `DB_TRAVEL_PASSWORD` | Shared PostgreSQL |
| `TRAVEL_AGENT_REDIS_PASSWORD` | Shared Redis |
| `TRAVEL_AGENT_OPENAI_API_KEY` | LLM calls |
| `OPENAI_MODEL`, `OPENAI_MODEL_FALLBACK` | Presenter summary (default `gpt-6.1-terra`, fallback `gpt-6-luna`) |
| `OPENAI_MODEL_FAST`, `OPENAI_MODEL_FAST_FALLBACK` | understand, plan, chat title (default `gpt-6-luna`, fallback `gpt-6.1-terra`) |
| `OPENAI_REASONING_EFFORT` | `reasoning_effort` of every call (default `none`; empty for models without reasoning) |
| `SEARCH_CACHE_TTL_SECS`, `SEARCH_CACHE_REDIS_DB` | Search cache lifetime (default `900`, `0` disables it) and Redis DB (default `8`) |
| `LASTMINUTE_MCP_URL` | lastminute MCP endpoint (anonymous search) |
| `MCP_PROVIDERS` | Enabled providers (default `lastminute,kiwi,fli,trivago,openmeteo,octotrip`) |
| `FLI_MCP_COMMAND`, `OPEN_METEO_MCP_COMMAND` | Commands of the stdio servers (defaults: the copies installed in the image; empty disables) |
| `ADMIN_USERNAME`, `ADMIN_PASSWORD`, `ADMIN_EMAIL` | First admin, created at startup (`ADMIN_PASSWORD`: at least 12 characters) |
| `CHECKPOINT_RETENTION_DAYS` | Days of inactivity before the agent state of a chat is deleted (default `90`, minimum `1`) |
| `AGENT_RATE_LIMIT`, `AGENT_RATE_WINDOW_SECS` | Messages to the agent per user per window (default `30` per `600` s); above, `429` and the chat shows "troppi messaggi" |
| `BUDGET_SEARCH_RATE_LIMIT`, `BUDGET_SEARCH_RATE_WINDOW_SECS` | Quick budget searches per user per window (default `10` per `3600` s); above, the budget question gets the fixed brackets |
| `PHOENIX_COLLECTOR_ENDPOINT` | OTLP/HTTP traces endpoint (homelab: `http://phoenix:6006/v1/traces` on the Docker network, never through Traefik); empty: tracing off |
| `PHOENIX_API_KEY` | Phoenix system API key for the ingestion (Phoenix has auth on) |
| `PHOENIX_PROJECT_NAME` | Phoenix project of the traces (default `travel-agent`) |
| `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASSWORD`, `SMTP_FROM` | Password reset e-mail (Stalwart, port `465` implicit TLS or STARTTLS on another port; `SMTP_FROM` defaults to `SMTP_USER`). Empty `SMTP_HOST`: no e-mail, the admin creates the reset link |

## Models and prompt caching

- **Choice** (2026-12-06, prices per 1M tokens input/output): `gpt-6-luna` ($0.10/$0.50) for the short JSON classifiers, `gpt-6.1-terra` ($1/$5, "clear, natural writing") for the summary. On the test conversations they match `gpt-4.1`/`gpt-4.1-mini` in quality at about a third of the cost. A failed call is sent again to the fallback model of its tier; if that fails too, the node uses its deterministic answer.
- **Prompt caching** (GPT-5.6 and later): every request puts the static system prompt in a `developer` message with an explicit cache breakpoint (`prompt_cache_options.mode = explicit`), so only the static prefix is written to the cache (1.25× the input price, once per 30 min) and read at 0.05–0.1×; the variable part after it is never written. A prefix is cached only from 1,024 tokens: today only the Intake prompt (with its examples) is long enough, and it runs on every turn. Keep dynamic values (dates, user data) out of the system prompts. Models that reject the cache options (e.g. `gpt-4.1`) get a plain request.

## Password reset

- **Request** (`/reset-password`, `POST /api/auth/password-reset/request`): the same answer for every e-mail (no user enumeration); the e-mail is sent after the response. Rate limit: 3 requests per e-mail per 15 minutes (`429` above, for any e-mail); at most 30 reset e-mails per 15 minutes in total (above, the e-mail is skipped with the same answer).
- **Admin link** (users page, "Genera link di reset", `POST /api/admin/users/{id}/password-reset-link`): for users without a working e-mail or when SMTP is not configured. The admin passes the link on.
- **Token**: 256 bits, valid 1 hour and once; Redis (DB of the sessions) keeps only its SHA-256 (`pwreset:<sha256>`), a new token replaces the previous one. The token is in the URL fragment (`/reset-password#<token>`), so it never reaches a server log.
- **Confirm** (`POST /api/auth/password-reset/confirm`): new password of at least 12 characters, then every session of the user is closed.

## Guardrails

`app/agent/guardrails.py`: the agent handles travel only and treats user text and provider/MCP content as data. Every system prompt ends with the same security rules; a deterministic check refuses prompt-injection patterns before any LLM call; understand returns `off_topic` and the node answers with a fixed refusal (the LLM text is never shown); a reply or summary that quotes a system prompt is replaced.

## Data retention

The LangGraph agent state of each chat (thread `chat-<id>`) is in the `checkpoint_*` tables of the `travel` database. It contains the full conversation, so it is not kept forever:

- **Deleted chats**: deleting a chat, emptying the trash or deleting a user deletes the agent state of those chats at once (best effort: a failure only logs and leaves the rows to the daily job).
- **Daily job** (`app/checkpoint_retention.py`, at start-up and then every 24 h): deletes the threads whose chat no longer exists and the threads with no checkpoint newer than `CHECKPOINT_RETENTION_DAYS`. It logs `checkpoint retention (N days): deleted X threads, Y checkpoints, Z blobs, W writes`.
- **Costs** (`run_telemetry`, no FK to `chats` or `messages`): the rows stay when a chat is deleted or the trash is emptied, so the cost totals keep them. Each row stores the chat owner at run time (`owner_id`): the cost page attributes the run to the owner also after the chat is deleted (rows before `b7` of a deleted chat: to the user who ran them). The same daily job deletes the rows older than 365 days (`analytics retention (365 days): deleted N runs`). Deleting a user still deletes its rows.
- **Why 90 days**: a trip is usually planned and booked within about three months; a chat untouched for longer refers to a trip that is done or abandoned. Only the agent state goes: the messages stay in `messages` and are still shown, and the next message in that chat starts a new search.

## License

Copyright (c) 2026 Mattia Longobardo. Licensed under [CC BY-NC-ND 4.0](https://creativecommons.org/licenses/by-nc-nd/4.0/), see [LICENSE](LICENSE): no commercial use and no derivative versions.

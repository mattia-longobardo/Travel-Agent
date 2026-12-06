# AGENTS.md — Travel-Agent

Git, PR and deploy rules: skill `git-policy`. Here only the data of this repo and the exceptions.

Remote: `git@github-personal:mattia-longobardo/Travel-Agent.git`. The Next.js rules for the frontend are in `frontend/AGENTS.md`.

## Coding hygiene

Follow skill `coding-hygiene` and the "Coding hygiene" section of `/home/mattia/docker/AGENTS.md` (HARD rules, defaults, end-of-task checklist).

## Commands

| Target | What it runs |
|---|---|
| `make install` | `npm ci` in `frontend/` |
| `make lint` | ESLint on the frontend |
| `make test` | backend pytest (SQLite + fakeredis, through uv with `uv.lock`) and frontend vitest |
| `make ci` | install, lint, test: the only step of `.github/workflows/ci.yml` |

## Repo

- Main branch: `main`
- Local tests that must pass before each push: selection of `test-policy` §1. Before a deploy: selection of `test-policy` §6 on `PREV..SHA`.
- Full suite: `make test` (only for a reason in the diff, `test-policy` §6 point 3)
- Smoke after the deploy: health check 3 below (the repo has no `@smoke` tests)
- Services deployed from this repo: `travel-agent`
- Tag filter per service: not necessary
- Work across more runs on `main`: not necessary

## Module map

| Changed files | Module | Command | Used by |
|---|---|---|---|
| `backend/**` | `backend/tests/` | `cd backend && uv run --frozen --extra dev pytest -q` | — |
| `frontend/**` | `frontend/__tests__/` | `cd frontend && npm test` | — |

## Critical or shared code

A file in this list starts the full suite:

- Data: `backend/alembic/**`, `backend/app/models.py`
- Auth: `backend/app/security.py`, `backend/app/sessions.py`, `frontend/middleware.ts`
- Dependencies: `backend/pyproject.toml`, `backend/uv.lock`, `frontend/package.json`, `frontend/package-lock.json`, `Dockerfile`
- CI: `Makefile`, `.github/workflows/ci.yml`, `.github/workflows/release.yml`

## Release and deploy

The server has no checkout of this repo: it runs the image from GHCR, and `make deploy` does not exist any more.

Production runs `ghcr.io/mattia-longobardo/travel-agent:latest` and Watchtower updates it (Mattia's choice of 2026-12-06, it replaces the version + digest pin). Every image on `:latest` goes to production within the Watchtower poll interval (6 h), without a Homelab commit.

1. Before the tag: set in Infisical (`/travel/travel-agent`) every new or changed variable of the release, then `dock render travel`. A new variable also needs its `environment:` line in Homelab `travel/docker-compose.yml` (signed commit, the GitOps recreates the current version with it); a changed value of an existing variable needs `cd /home/mattia/docker/travel && docker compose up -d --wait travel-agent`. Reason: Watchtower recreates the container with the environment of the running container, it does not read `.env`.
2. Release: tag `vX.Y.Z` on a commit of `main` (`git-policy`) and push it, only after the security review and Mattia's OK. `.github/workflows/release.yml` runs only on `vX.Y.Z` tags, fails if the tagged commit is not on `main`, and publishes `:vX.Y.Z`, `:sha-<full SHA>` and `:latest`. A push to `main` without a tag never changes `:latest`.
3. Deploy: Watchtower pulls `:latest` and recreates `travel-agent` (next poll; to deploy now: `cd /home/mattia/docker/travel && docker compose pull travel-agent && docker compose up -d --wait travel-agent`).
4. Active version: `docker inspect -f '{{index .Config.Labels "org.opencontainers.image.version"}}' travel-agent` = `vX.Y.Z`; `docker buildx imagetools inspect ghcr.io/mattia-longobardo/travel-agent:vX.Y.Z --format '{{json .Manifest.Digest}}'` = `docker image inspect -f '{{index .RepoDigests 0}}' "$(docker inspect -f '{{.Image}}' travel-agent)"`.

## Health check

All must pass, with timeout `300s` (GitOps `--wait`):

1. Active version: step 4 above.
2. Essential dependencies: `docker inspect -f '{{.State.Health.Status}}' travel-agent` = `healthy` (the entrypoint stops on a failed migration).
3. Functional flow: `curl -fsS https://travel.longobardo.me/api/health` returns `{"status":"ok"}` and `https://travel.longobardo.me/login` returns `200`.
4. External search (informative, does not block the deploy): `GET /api/health/mcp` is admin only: from the internet without a session it returns `401`; with an admin session it returns `{"status":"ok",...}` or `503` when the lastminute MCP is not reachable.

## Rollback and notification

- Code rollback: in Homelab `travel/docker-compose.yml`, temporarily pin `image:` to the previous `:vX.Y.Z@sha256:<digest>` and set the label `com.centurylinklabs.watchtower.enable=false` on `travel-agent`; signed commit and push, the GitOps recreates it. After the fix release, revert that commit (back to `:latest` and Watchtower). Do not move `:latest` back by hand: release a new `vX.Y.Z`.
- Data: shared PostgreSQL, no backup of its own; a migration is restored only from a dump taken before the deploy (`git-policy` §6 #1).
- Agent state: at start-up `AsyncPostgresSaver.setup()` creates or migrates the `checkpoint_*` tables in the `travel` DB (not Alembic). A rollback to a version with `MemorySaver` leaves them unused. A daily job deletes orphan and inactive threads (README "Data retention").
- Notification: `homelab-notify travel-agent "<text>"`

## Exceptions to the skill

- None.

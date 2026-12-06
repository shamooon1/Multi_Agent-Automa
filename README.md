# Automa

**A neuro-symbolic, multi-agent orchestration platform for business workflows.**

Automa combines LLM planning with deterministic validation, database-managed tools, and a
bounded execution engine. A Supervisor turns a request into a validated plan, a deterministic
selector narrows each step to an explicit tool set, and the Universal Worker executes the step
through a controlled Composio gateway.

The original monolithic LangGraph orchestrator remains available as a fallback. The new
database-managed engine is opt-in.

## Architecture

```mermaid
flowchart LR
    U[Browser] --> D[Next.js dashboard]
    D --> P[Next.js /api/engine proxy]
    P --> A[Django engine API]
    A --> PL[Supervisor planner]
    PL --> TS[Deterministic tool selection]
    TS --> PR[Plan runs]
    PR --> W[Universal Worker]
    W --> G[Tool gateway]
    G --> C[Composio / MCP tools]

    D -->|legacy flag off| O[POST /api/orchestrate/]
    O --> L[Legacy orchestrator]
```

### Main layers

- **Next.js dashboard** — chat, agents, toolkits, tool registry, and execution trace.
- **Django API** — authentication, legacy orchestration, and authenticated engine endpoints.
- **Supervisor** — LangGraph/Pydantic planner that selects agents and emits a validated `Plan`.
- **Tool catalog** — database records for `Toolkit`, `ManagedTool`, `AgentToolkit`, and
  `AgentToolPermission`.
- **Tool selection** — deterministic, per-step selection with no LLM call.
- **Universal Worker** — one-step execution with scoped tools, review, bounded retries, and
  idempotency.
- **Gateway** — the only engine module that talks to Composio; every list/execute call requires
  an explicit user ID.
- **Run services** — authenticated APIs that execute one step or a full plan and expose polling.

The new engine does not store OAuth tokens, API keys, or raw Composio credentials. Connected
accounts remain in Composio and are queried per authenticated user.

## Features

- **Supervisor–worker orchestration** with validated structured output.
- **Database-managed toolkits and tools**, including per-agent toolkit grants and per-tool
  permissions.
- **Deny-by-default tool access** for the new engine.
- **Per-user Composio connection status** without persisting credentials.
- **Idempotency ledger** for mutating tool calls.
- **Budgets, deterministic review, and bounded semantic retries.**
- **Legacy orchestration fallback** controlled by an environment flag.
- **JWT authentication**, email verification, password reset, and OAuth bridging.
- **Dashboard views** for toolkits, agents, tools, connections, and execution traces.

## Repository structure

```text
.
├── src/
│   ├── app/
│   │   ├── api/auth/[...nextauth]/   # NextAuth route and OAuth bridge
│   │   ├── api/engine/[...path]/     # Same-origin engine API proxy
│   │   └── dashboard/                # Chat, agents, toolkits, tools, workflows
│   ├── data/fallbackTools.js         # Offline UI catalog only, not live execution
│   └── lib/
│       ├── api.js                    # API URL and engine request helpers
│       └── orchestrationMode.mjs     # Build-time engine flag
├── backend/
│   ├── authentication/               # User model, JWT auth, verification, reset
│   ├── core/                         # Settings, URLs, legacy views, tool registry
│   ├── engine/                       # Supervisor, worker, gateway, services, APIs
│   ├── tests/test_pipeline.py        # Legacy offline graph test
│   ├── orchestrator.py               # Legacy supervisor–worker graph
│   ├── manage.py
│   └── requirements.txt
├── docs/                             # SRS, audit, decisions, open questions
├── .env.example
└── package.json
```

## Tech stack

| Layer | Technologies |
| :--- | :--- |
| Frontend | Next.js 16 App Router, React 19, Tailwind CSS 4, Lucide icons |
| Auth (frontend) | NextAuth.js with credentials and Google/GitHub OAuth |
| Backend | Python 3.11+, Django 5, Django REST Framework, SimpleJWT |
| Orchestration | LangGraph, LangChain, Google Gemini |
| Integrations | Composio SDK, MCP-style tool registry |
| Validation | Pydantic V2 structured outputs |
| Storage | SQLite for local development |

## Getting started

### Prerequisites

- Node.js 20+
- Python 3.11+
- Optional: a Gemini API key and a Composio API key for live execution

### 1. Configure the environment

```bash
cp .env.example .env
```

Set at least:

- `SECRET_KEY`
- `NEXTAUTH_SECRET`
- `ENGINE_INTERNAL_TOKEN` (same value for Django and the Next.js server)
- `NEXT_PUBLIC_API_URL`
- `GEMINI_API_KEY` for live planning/worker calls
- `COMPOSIO_API_KEY` for live tool catalog sync and execution

`NEXT_PUBLIC_*` values are embedded at build time. Restart or rebuild Next.js after changing
them.

#### Environment variables

| Variable | Required | Purpose |
| :--- | :--- | :--- |
| `SECRET_KEY` | Production | Django signing secret |
| `DEBUG` | No | Django debug mode, default `true` |
| `ALLOWED_HOSTS` | No | Comma-separated Django hosts |
| `CORS_ALLOWED_ORIGINS` | No | Allowed browser origins when `DEBUG=false` |
| `ENGINE_INTERNAL_TOKEN` | Engine mode | Shared server-only token for `/api/engine/*` and the Next.js proxy |
| `NEXT_PUBLIC_API_URL` | Yes | Django base URL, default `http://127.0.0.1:8000` |
| `NEXT_PUBLIC_USE_ENGINE_ORCHESTRATION` | No | `true` enables the database engine; anything else keeps legacy mode |
| `NEXTAUTH_URL` | Yes | Public frontend URL |
| `NEXTAUTH_SECRET` | Yes | NextAuth session signing secret |
| `DEMO_EMAIL` / `DEMO_PASSWORD` / `DEMO_NAME` | No | Optional password demo login |
| `GOOGLE_CLIENT_ID` / `GOOGLE_CLIENT_SECRET` | No | Google OAuth |
| `GITHUB_CLIENT_ID` / `GITHUB_CLIENT_SECRET` | No | GitHub OAuth |
| `GEMINI_API_KEY` | Live AI | Gemini planning and worker calls |
| `COMPOSIO_API_KEY` | Live tools | Composio catalog sync and execution |
| `PLANNER_MODEL` | No | Planner model override; default `gemini-3.5-flash-lite` |
| `WORKER_MODEL` | No | Worker model override |
| `REVIEW_MODEL` | No | Optional LLM reviewer override |
| `GEMINI_MODEL` | No | Legacy orchestrator model / planner fallback |
| `GEMINI_FALLBACK_MODELS` | No | Legacy orchestrator fallback list |
| `COMPOSIO_USER_ID` | No | Legacy orchestrator only; not used by new engine execution |
| `AUTOMA_ALLOW_MOCK_PUBLISH` | No | Legacy mock publishing guard |
| `EMAIL_BACKEND` | No | Defaults to Django console email |
| `EMAIL_HOST`, `EMAIL_PORT`, `EMAIL_USE_TLS` | No | SMTP configuration |
| `EMAIL_HOST_USER`, `EMAIL_HOST_PASSWORD` | No | SMTP credentials |
| `DEFAULT_FROM_EMAIL` | No | Outgoing sender address |

The repository-root `.env` is loaded by Django and Next.js. Do not commit it.

### 2. Backend setup

From `backend/`:

```bash
python -m venv venv

# Windows
.\venv\Scripts\activate
# macOS / Linux
source venv/bin/activate

pip install -r requirements.txt
python manage.py migrate
python manage.py seed_toolkit_domains
python manage.py runserver
```

The API is served at `http://127.0.0.1:8000`.

### 3. Frontend setup

From the repository root:

```bash
npm install
npm run dev
```

Open `http://localhost:3000`.

## Database and migrations

Migrations are standard Django migrations:

```bash
cd backend
python manage.py migrate
```

Engine migrations:

- `engine.0001_initial` — agent roster table.
- `engine.0002_seed_agents` — initial agents.
- `engine.0003_idempotency` — idempotency ledger for mutating calls.
- `engine.0004_toolkit_domains` — toolkits, managed tools, agent grants, permissions.

Check for missing migrations:

```bash
python manage.py makemigrations --check --dry-run
```

## Seed toolkit domains

The seed command is idempotent:

```bash
cd backend
python manage.py seed_toolkit_domains
```

It creates or updates the seven domain agents and their initial toolkit grants. It does not
delete custom records and does not enable imported tools.

| Agent | Initial toolkits |
| :--- | :--- |
| `it_agent` | github, gitlab, jira, linear, slack, notion, sentry, datadog, vercel, cloudflare |
| `crm_agent` | hubspot, salesforce, pipedrive, zoho_crm, airtable, googlesheets, whatsapp |
| `sales_agent` | gmail, outlook, linkedin, hubspot, googlecalendar, slack, googlesheets |
| `marketing_agent` | linkedin, canva, mailchimp, hubspot, googleanalytics, googleads, meta_ads, youtube, slack |
| `hr_agent` | gmail, outlook, microsoft365, googlecalendar, googledrive, googledocs, notion |
| `research_agent` | web_search, notion, googledrive, googledocs, googlesheets |
| `security_ops_agent` | jira, slack, github, sentry, datadog, cloudflare |

Security operations is limited to defensive and administrative use. The seed command does not add
offensive-security or unrestricted infrastructure-control tools.

## Toolkit catalog sync

Toolkit metadata is refreshed through the authenticated engine API. There is no separate CLI sync
command.

```bash
curl -X POST http://127.0.0.1:8000/api/engine/toolkits/sync/ \
  -H "Content-Type: application/json" \
  -H "X-Engine-Token: $ENGINE_INTERNAL_TOKEN" \
  -H "X-Engine-User-Id: demo-user" \
  -d '{"toolkit_slugs":["github","jira"]}'
```

Response shape:

```json
{
  "results": [
    {"slug": "github", "status": "synced", "tool_count": 12, "synced_at": "..."},
    {"slug": "jira", "status": "failed", "error": "toolkit_sync_failed"}
  ],
  "count": 2
}
```

Imported tools are created disabled. A sync failure is recorded on the toolkit as `failed` and is
returned in the per-toolkit result. The dashboard shows sync failures explicitly.

The browser does not receive `ENGINE_INTERNAL_TOKEN`. It calls the same-origin
`/api/engine/[...path]` proxy, which adds the token and authenticated user ID server-side.

## Composio connection requirements

The new engine uses the authenticated Automa user identity for Composio calls:

1. The user signs in to Automa.
2. The Next.js proxy forwards the user ID as `X-Engine-User-Id`.
3. The gateway lists and executes tools with that explicit user ID.
4. `GET /api/engine/connections/` reports per-toolkit connection status.

A toolkit is usable only when the matching Composio connected account exists for that user. Automa
does not store the account credentials. If no account is connected, the dashboard reports the
toolkit as available but not connected, and live execution cannot complete that action.

The legacy orchestrator still uses `COMPOSIO_USER_ID`; it is not the per-user engine path.

## Enabling a toolkit and tool for an agent

Engine access is deny-by-default. All three layers are required:

1. **Assign the toolkit to the agent**

```bash
curl -X POST http://127.0.0.1:8000/api/engine/agents/it_agent/toolkits/ \
  -H "Content-Type: application/json" \
  -H "X-Engine-Token: $ENGINE_INTERNAL_TOKEN" \
  -H "X-Engine-User-Id: demo-user" \
  -d '{"toolkit_slug":"github"}'
```

2. **Enable the managed tool globally**

```bash
curl -X PATCH http://127.0.0.1:8000/api/engine/tools/GITHUB_CREATE_AN_ISSUE/ \
  -H "Content-Type: application/json" \
  -H "X-Engine-Token: $ENGINE_INTERNAL_TOKEN" \
  -H "X-Engine-User-Id: demo-user" \
  -d '{"enabled":true}'
```

3. **Grant the tool permission to the agent**

```bash
curl -X POST http://127.0.0.1:8000/api/engine/agents/it_agent/tools/ \
  -H "Content-Type: application/json" \
  -H "X-Engine-Token: $ENGINE_INTERNAL_TOKEN" \
  -H "X-Engine-User-Id: demo-user" \
  -d '{"tool_slug":"GITHUB_CREATE_AN_ISSUE","enabled":true}'
```

To disable access, set `enabled:false` on the permission or the managed tool. To unassign a
toolkit, post `{"toolkit_slug":"github","assigned":false}` to the agent toolkits endpoint.

If an agent has no `AgentToolPermission` records at all, selection falls back to legacy
`Agent.tool_ids` for compatibility. Once permission rows exist, the explicit permission model
applies.

## Live toolkit activation

Live integration is **not** considered verified until a real connected account successfully loads
and executes an approved tool. Use this checklist:

1. Set `ENGINE_INTERNAL_TOKEN` in both the Next.js server environment and the Django environment.
2. Set `GEMINI_API_KEY` and `COMPOSIO_API_KEY` only on the server. Never expose them to the browser.
3. Run `python backend/manage.py migrate`.
4. Run `python backend/manage.py seed_toolkit_domains`.
5. Connect the real user's accounts in Composio.
6. Sync the selected toolkits through `POST /api/engine/toolkits/sync/`.
7. Enable the selected tools and grant the agent tool permissions.
8. Set `NEXT_PUBLIC_USE_ENGINE_ORCHESTRATION=true` and rebuild the frontend.
9. Restart both the backend and frontend.
10. Run a simple real test, such as a read-only GitHub or HubSpot lookup.

If any step fails, keep the toolkit disabled and report the failure. Do not claim that fallback or
mock catalog entries are live Composio executions.

## Execution modes

| Mode | Flag | Execution path | Tool behavior |
| :--- | :--- | :--- | :--- |
| Legacy (default) | `NEXT_PUBLIC_USE_ENGINE_ORCHESTRATION` unset/false | `POST /api/orchestrate/` | Legacy orchestrator and global Composio user |
| Engine | `NEXT_PUBLIC_USE_ENGINE_ORCHESTRATION=true` | `/api/engine/plans/` then `/api/engine/plan-runs/` | Database-managed selection and per-user connections |

The legacy endpoint remains available in both modes. The dashboard only switches its default
execution path.

### Engine flow

1. `POST /api/engine/plans/` creates a validated plan and runs deterministic tool selection for
   each step.
2. The dashboard displays selected agents, toolkits, tools, unavailable requests, and missing
   connections.
3. `POST /api/engine/plan-runs/` starts the plan.
4. The dashboard polls `GET /api/engine/plan-runs/<plan_run_id>/` until the run is `completed` or
   `failed`.
5. The final answer and step results are rendered in the existing chat and trace UI.

The plan registry is currently in memory and is not durable across process restarts. The engine
uses polling, not streaming.

## API reference

All endpoints are prefixed with `/api`.

### Authentication and legacy

| Method | Endpoint | Description |
| :--- | :--- | :--- |
| `POST` | `/auth/register/` | Create an account and send verification email |
| `POST` | `/auth/login/` | Obtain JWT access and refresh tokens |
| `GET` | `/auth/email-verify/?token=…` | Verify an email address |
| `POST` | `/auth/token/refresh/` | Refresh an access token |
| `POST` | `/auth/request-reset-email/` | Request a password reset |
| `POST` | `/auth/password-reset-complete/` | Set a new password |
| `GET` | `/auth/profile/` | Current user profile |
| `POST` | `/orchestrate/` | Legacy LangGraph orchestration |
| `GET` | `/tools/` | Legacy MCP-style tool registry |
| `POST` | `/tools/test/` | Legacy dry-run |
| `POST` | `/tools/sync/` | Legacy Composio status sync |

### Engine

Engine endpoints require `X-Engine-Token` and `X-Engine-User-Id`. Browser requests use the
same-origin proxy instead of sending those headers directly.

| Method | Endpoint | Description |
| :--- | :--- | :--- |
| `GET` | `/engine/connections/` | Per-user Composio connection status |
| `GET` | `/engine/toolkits/` | List toolkits; filters `domain`, `enabled`, `agent_id` |
| `POST` | `/engine/toolkits/sync/` | Sync selected toolkit slugs |
| `GET` | `/engine/tools/` | List managed tools; filters `toolkit`, `domain`, `enabled`, `agent_id` |
| `PATCH` | `/engine/tools/<slug>/` | Update enabled state, domains, or risk level |
| `GET` | `/engine/agents/<agent_id>/toolkits/` | Assigned toolkits and counts |
| `POST` | `/engine/agents/<agent_id>/toolkits/` | Assign or unassign a toolkit |
| `POST` | `/engine/agents/<agent_id>/tools/` | Enable or disable a tool permission |
| `POST` | `/engine/tool-selection/` | Deterministic selection preview |
| `POST` | `/engine/plans/` | Create a validated plan with tool selections |
| `POST` | `/engine/plan-runs/` | Start a full plan run |
| `GET` | `/engine/plan-runs/<id>/` | Poll plan-run status |
| `POST` | `/engine/runs/` | Start one validated step |
| `GET` | `/engine/runs/<id>/` | Poll a single-step run |

## Testing

Backend engine suite:

```bash
backend\venv\Scripts\python.exe backend\manage.py test engine.tests
```

Legacy offline pipeline:

```bash
backend\venv\Scripts\python.exe backend\tests\test_pipeline.py
```

Frontend lint:

```bash
npm run lint
```

Feature-flag unit test:

```bash
node --test src/lib/orchestrationMode.test.mjs
```

Automated tests use fake Composio clients and fake Gemini/LLM implementations. They do not require
live credentials.

## Committee demo

1. Copy `.env.example` to `.env`, set `SECRET_KEY`, `NEXTAUTH_SECRET`, and
   `ENGINE_INTERNAL_TOKEN`.
2. Run migrations and `python manage.py seed_toolkit_domains`.
3. Start Django and Next.js. Sign in with the configured demo account or OAuth.
4. Open **Toolkits**, select a toolkit, and request sync. Show `synced` or the explicit failure.
5. Open **Agents**, assign a toolkit, enable a tool, and grant the tool permission.
6. Set `NEXT_PUBLIC_USE_ENGINE_ORCHESTRATION=true`, rebuild/restart Next.js, and send a prompt.
   Show the plan, selected agents/tools, polling status, final answer, and trace.
7. Set the flag to `false`, rebuild/restart, and send the same prompt to show that legacy
   `/api/orchestrate/` still works.
8. If Composio is not connected, show the missing-connection message and explain that the tool
   catalog is visible but live execution is unavailable.

## Known limitations

- Live Composio actions require both a valid API key and a connected account for the same user.
  Without them, sync and execution fail or report missing connections.
- There is no in-app Composio OAuth linking flow yet; connect accounts in Composio.
- Toolkit sync is synchronous and does not stream progress.
- The plan-run registry is in memory and is not restart-safe.
- The engine polls instead of streaming; the dashboard has a 120-second polling limit.
- The connection API requests at most 100 connected accounts and does not paginate further.
- Tool selection is deterministic and lexical, not embedding-based.
- Token accounting can fall back to an estimate when the provider does not report usage.
- The legacy orchestrator still uses a global `COMPOSIO_USER_ID`.
- The offline fallback tool catalog is for UI continuity only and must not be presented as live
  Composio execution.
- The installed Next.js version reports a security advisory. Upgrade before production.
- SQLite and Django's development server are intended for local development only.

## License

All rights reserved.

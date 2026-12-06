# Backend

Django REST API and execution engine for Automa.

## Responsibilities

- Email-based authentication with JWT access/refresh tokens.
- Email verification and password reset flows.
- Legacy supervisor–worker orchestration at `POST /api/orchestrate/`.
- Database-managed supervisor planning, tool selection, plan runs, and single-step runs.
- Per-user Composio connection status.
- Toolkit catalog sync and agent tool permissions.
- Controlled tool execution through a gateway with retries, idempotency, review, and budgets.

## Layout

```text
backend/
├── authentication/              # User model, serializers, auth views
├── core/                        # Settings, URLs, legacy views, legacy tool registry
├── engine/
│   ├── api/                     # Authenticated engine endpoints
│   ├── gateway/                 # Composio gateway, resilience, idempotency
│   ├── graph/                   # Supervisor schemas, planner, validation, dispatch
│   ├── management/commands/     # seed_toolkit_domains
│   ├── migrations/              # Agent, idempotency, toolkit, permission tables
│   ├── registry/                # Active agent roster loader
│   ├── services/                # Planning, selection, runs, catalog, connections
│   ├── tests/                   # Engine unit, API, and integration tests
│   └── worker/                  # Universal Worker profile/reason/act/finalize graph
├── tests/test_pipeline.py       # Offline legacy graph test
├── orchestrator.py              # Legacy supervisor–worker StateGraph
├── manage.py
└── requirements.txt
```

## Architecture

The engine is additive. It does not replace the legacy orchestrator.

1. **Planning** — the Supervisor receives a prompt and the active agent roster, then returns a
   Pydantic-validated `Plan`.
2. **Selection** — `ToolSelectionService` deterministically chooses tools for each `PlanStep`
   from enabled database records. No LLM is used for selection.
3. **Dispatch** — the plan-run service selects ready steps, skips dependents of failed steps, and
   runs one step at a time.
4. **Worker** — the Universal Worker loads only selected tools, reasons, executes through the
   gateway, and finalizes a validated `StepResult`.
5. **Review and retry** — deterministic review runs before an optional LLM judge. Semantic
   failures retry up to three times; infrastructure retries stay in the gateway.
6. **Idempotency** — mutating calls use a durable key based on session, step, tool, and normalized
   redacted arguments.
7. **Aggregation** — final answers are built from `StepResult` records only. Unconfirmed
   mutations cannot be reported as successful.

Tool access is deny-by-default in the new engine:

- `AgentToolkit` must be enabled for the agent.
- `ManagedTool.is_enabled` must be true.
- `AgentToolPermission` must exist and be enabled.

If an agent has no `AgentToolPermission` rows, selection falls back to legacy `Agent.tool_ids` for
compatibility.

## Setup

Run these commands from `backend/`:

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

The API listens on `http://127.0.0.1:8000`. Configuration is read from the repository-root `.env`
file. See the root `.env.example`.

## Environment

| Variable | Required | Purpose |
| :--- | :--- | :--- |
| `SECRET_KEY` | Production | Django signing secret |
| `DEBUG` | No | Defaults to `true` |
| `ALLOWED_HOSTS` | No | Comma-separated allowed hosts |
| `CORS_ALLOWED_ORIGINS` | No | Allowed browser origins when debug is off |
| `ENGINE_INTERNAL_TOKEN` | Engine APIs | Shared server-only token; empty means engine APIs fail closed |
| `GEMINI_API_KEY` | Live AI | Planner and worker model access |
| `COMPOSIO_API_KEY` | Live tools | Catalog sync and tool execution |
| `PLANNER_MODEL` | No | Planner override; defaults to `gemini-3.5-flash-lite` |
| `WORKER_MODEL` | No | Worker model override |
| `REVIEW_MODEL` | No | Optional LLM reviewer override |
| `GEMINI_MODEL` | No | Legacy model and planner fallback |
| `GEMINI_FALLBACK_MODELS` | No | Legacy fallback model list |
| `COMPOSIO_USER_ID` | No | Legacy orchestrator only |
| `AUTOMA_ALLOW_MOCK_PUBLISH` | No | Legacy mock publishing guard |
| `EMAIL_BACKEND` | No | Defaults to Django console email |
| `EMAIL_HOST`, `EMAIL_PORT`, `EMAIL_USE_TLS` | No | SMTP configuration |
| `EMAIL_HOST_USER`, `EMAIL_HOST_PASSWORD` | No | SMTP credentials |
| `DEFAULT_FROM_EMAIL` | No | Outgoing sender address |

The new engine never uses a global Composio user ID. Every gateway list/execute request requires
the authenticated user's ID.

## Composio compatibility

The supported dependency contract is:

```text
composio==0.13.0
composio-client==1.37.0
composio-langchain==0.13.0
```

The `composio` 0.13.0 distribution embeds the SDK runtime that reports
`composio.__version__ == "1.0.0-rc2"`. This is expected: the distribution version and the
embedded runtime version are different. `composio==0.13.0` requires
`composio-client==1.37.0`, which provides the methods used by this project.

The engine relies on these Composio methods:

- `client.toolkits.get(slug=...)`
- `client.tools.get_raw_composio_tools(toolkits=[...], limit=...)`
- `client.tools.get(user_id=..., tools=[...])`
- `client.tools.execute(slug=..., arguments=..., user_id=...)`
- `client.connected_accounts.list(user_ids=[...], toolkit_slugs=[...], limit=...)`

These pins are kept together because upgrading Composio independently can change the legacy
`Composio(provider=LangchainProvider())` behavior and the toolkit/connection API surface. A clean
virtual environment installed from `backend/requirements.txt` is verified by
`engine.tests.test_composio_contract`.

## Migrations

```bash
cd backend
python manage.py migrate
```

Engine migrations:

- `engine.0001_initial` — agent roster.
- `engine.0002_seed_agents` — initial agents.
- `engine.0003_idempotency` — idempotency ledger.
- `engine.0004_toolkit_domains` — toolkit, managed tool, agent toolkit, and permission models.

Check for missing migrations:

```bash
python manage.py makemigrations --check --dry-run
```

## Seed command

```bash
python manage.py seed_toolkit_domains
```

The command is idempotent. It creates or updates these agents and their initial toolkit grants:

| Agent | Toolkits |
| :--- | :--- |
| `it_agent` | github, gitlab, jira, linear, slack, notion, sentry, datadog, vercel, cloudflare |
| `crm_agent` | hubspot, salesforce, pipedrive, zoho_crm, airtable, googlesheets, whatsapp |
| `sales_agent` | gmail, outlook, linkedin, hubspot, googlecalendar, slack, googlesheets |
| `marketing_agent` | linkedin, canva, mailchimp, hubspot, googleanalytics, googleads, meta_ads, youtube, slack |
| `hr_agent` | gmail, outlook, microsoft365, googlecalendar, googledrive, googledocs, notion |
| `research_agent` | web_search, notion, googledrive, googledocs, googlesheets |
| `security_ops_agent` | jira, slack, github, sentry, datadog, cloudflare |

The seed command does not delete custom records and does not enable imported tools. Security
operations is restricted to defensive and administrative toolkits.

## Toolkit catalog sync

There is no CLI sync command. Use the authenticated engine API:

```bash
curl -X POST http://127.0.0.1:8000/api/engine/toolkits/sync/ \
  -H "Content-Type: application/json" \
  -H "X-Engine-Token: $ENGINE_INTERNAL_TOKEN" \
  -H "X-Engine-User-Id: demo-user" \
  -d '{"toolkit_slugs":["github","jira"]}'
```

Each result includes `slug`, `status` (`synced` or `failed`), `tool_count`, `synced_at`, and an
`error` when failed. Imported tools remain disabled until explicitly enabled.

The dashboard calls the same API through the Next.js `/api/engine/[...path]` proxy. The internal
token stays on the server.

## Connections

`GET /api/engine/connections/` returns per-toolkit status:

```json
{
  "connections": [
    {
      "toolkit_slug": "github",
      "connected": true,
      "available": true,
      "connected_account_ids": ["ca_123"],
      "enabled_tool_count": 4,
      "error": null,
      "message": null
    }
  ],
  "count": 1
}
```

A Composio connected account must exist for the same authenticated user ID. Automa does not store
OAuth tokens or raw credentials. Missing accounts are reported as available but not connected.

## Enabling a toolkit and tool for an agent

1. Assign the toolkit:

```bash
curl -X POST http://127.0.0.1:8000/api/engine/agents/it_agent/toolkits/ \
  -H "Content-Type: application/json" \
  -H "X-Engine-Token: $ENGINE_INTERNAL_TOKEN" \
  -H "X-Engine-User-Id: demo-user" \
  -d '{"toolkit_slug":"github"}'
```

2. Enable the tool globally:

```bash
curl -X PATCH http://127.0.0.1:8000/api/engine/tools/GITHUB_CREATE_AN_ISSUE/ \
  -H "Content-Type: application/json" \
  -H "X-Engine-Token: $ENGINE_INTERNAL_TOKEN" \
  -H "X-Engine-User-Id: demo-user" \
  -d '{"enabled":true}'
```

3. Grant the tool permission:

```bash
curl -X POST http://127.0.0.1:8000/api/engine/agents/it_agent/tools/ \
  -H "Content-Type: application/json" \
  -H "X-Engine-Token: $ENGINE_INTERNAL_TOKEN" \
  -H "X-Engine-User-Id: demo-user" \
  -d '{"tool_slug":"GITHUB_CREATE_AN_ISSUE","enabled":true}'
```

To unassign a toolkit, send `{"toolkit_slug":"github","assigned":false}` to the agent toolkits
endpoint. To disable a permission, send `{"enabled":false}` to the agent tools endpoint.

## Live toolkit activation

Live integration is not verified until a real connected account successfully loads and executes an
approved tool. Checklist:

1. Set `ENGINE_INTERNAL_TOKEN` in both the Next.js server environment and Django.
2. Set `GEMINI_API_KEY` and `COMPOSIO_API_KEY` only on the server.
3. Run `python manage.py migrate`.
4. Run `python manage.py seed_toolkit_domains`.
5. Connect the real user's accounts in Composio.
6. Sync selected toolkits through `POST /api/engine/toolkits/sync/`.
7. Enable selected tools and grant agent tool permissions.
8. Set `NEXT_PUBLIC_USE_ENGINE_ORCHESTRATION=true`.
9. Restart the backend and frontend.
10. Run a simple read-only GitHub or HubSpot lookup.

Keep toolkits disabled if a step fails, and never present fallback/mock catalog entries as live
Composio executions.

## Execution modes

| Mode | Frontend flag | Backend path |
| :--- | :--- | :--- |
| Legacy | `NEXT_PUBLIC_USE_ENGINE_ORCHESTRATION` unset/false | `POST /api/orchestrate/` |
| Engine | `NEXT_PUBLIC_USE_ENGINE_ORCHESTRATION=true` | `/api/engine/plans/` + `/api/engine/plan-runs/` |

The legacy route is never removed. In engine mode the dashboard:

1. creates a plan and tool selections;
2. displays selected agents, toolkits, tools, unavailable requests, and missing connections;
3. starts a plan run;
4. polls `GET /api/engine/plan-runs/<id>/` until completion or failure;
5. renders the final answer, steps, tool calls, and failures.

## Engine API

Engine endpoints require:

```text
X-Engine-Token: <ENGINE_INTERNAL_TOKEN>
X-Engine-User-Id: <authenticated-user-id>
```

| Method | Endpoint | Description |
| :--- | :--- | :--- |
| `GET` | `/api/engine/connections/` | Per-user connection status |
| `GET` | `/api/engine/toolkits/` | List/filter toolkits |
| `POST` | `/api/engine/toolkits/sync/` | Sync toolkit metadata |
| `GET` | `/api/engine/tools/` | List/filter managed tools |
| `PATCH` | `/api/engine/tools/<slug>/` | Update enabled state, domains, or risk |
| `GET` | `/api/engine/agents/<agent_id>/toolkits/` | Assigned toolkits |
| `POST` | `/api/engine/agents/<agent_id>/toolkits/` | Assign/unassign toolkit |
| `POST` | `/api/engine/agents/<agent_id>/tools/` | Enable/disable tool permission |
| `POST` | `/api/engine/tool-selection/` | Deterministic selection preview |
| `POST` | `/api/engine/plans/` | Create validated plan with selections |
| `POST` | `/api/engine/plan-runs/` | Start full plan run |
| `GET` | `/api/engine/plan-runs/<id>/` | Poll plan run |
| `POST` | `/api/engine/runs/` | Start one step |
| `GET` | `/api/engine/runs/<id>/` | Poll one-step run |

Legacy endpoints remain under `/api/auth/`, `/api/orchestrate/`, and `/api/tools/`.

## Testing

From the repository root:

```bash
backend\venv\Scripts\python.exe backend\manage.py test engine.tests
backend\venv\Scripts\python.exe backend\tests\test_pipeline.py
```

Focused migration and seed verification:

```bash
backend\venv\Scripts\python.exe backend\manage.py test \
  engine.tests.test_registry \
  engine.tests.test_toolkit_models \
  engine.tests.test_seed_toolkit_domains
```

Tests use fake Composio clients and fake LLM implementations. They do not require live keys.

## Known limitations

- Live tool execution requires a valid `COMPOSIO_API_KEY` and a connected account for the same
  user ID.
- There is no in-app Composio OAuth linking flow.
- Sync is synchronous and does not stream progress.
- The plan-run registry is in memory and is not restart-safe.
- Polling replaces streaming; the dashboard has a 120-second limit.
- Connection listing is limited to 100 accounts.
- Tool selection is lexical and deterministic, not semantic.
- Token accounting may use an estimate when the provider does not report usage.
- The legacy orchestrator still uses `COMPOSIO_USER_ID`.
- The installed Next.js version reports a security advisory; upgrade before production.
- SQLite is for local development only.

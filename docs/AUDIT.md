# Automa Phase 0 Audit

**Date:** 2026-12-02  
**Scope:** Read-only inspection of the existing repository. No product code, configuration, or behavior was changed. Only this document plus `docs/DECISIONS.md` and `docs/OPEN_QUESTIONS.md` were added.

Per `AGENTS.md` and `node_modules/next/AGENTS.md`, the installed Next.js is version 16 with breaking changes. The relevant installed guides were read before any frontend work was considered: `node_modules/next/dist/docs/01-app/02-guides/streaming.md`, `01-app/02-guides/upgrading/version-16.md`, and `01-app/01-getting-started/15-route-handlers.md`. Phase 0 does not modify frontend code.

Target architecture reference: `docs/Automa-SRS.docx` (Modules 3, 5, 6, 7, 8; UC-02, UC-03, UC-11, UC-12) and `README.md`.

---

## 1. Existing architecture

### Frontend (Next.js 16 / React 19 / next-auth v4)
- `src/lib/api.js`: `API_BASE_URL` from `NEXT_PUBLIC_API_URL` (default `http://127.0.0.1:8000`) and `apiUrl(path)`. No auth header helper exists.
- `src/app/api/auth/[...nextauth]/route.js`: NextAuth v4 `authOptions`. Credentials provider accepts only the configured demo email/password and issues **mock** `accessToken: "mock-jwt-token"` / `refreshToken: "mock-refresh-token"`. Google/GitHub providers use placeholder client IDs unless env is set. The `jwt` callback POSTs the provider token to Django `/api/auth/social-login/` and stores the returned real JWT `accessToken` and `user` in the session; the `session` callback exposes them.
- `src/app/dashboard/page.js`: chat UI. `startExecution` POSTs `{prompt, messages}` to `/api/orchestrate/` (line ~159), awaits the entire JSON response, then appends the assistant message, trace, and `agents_used`. No `Authorization` header, no thread/conversation id, no streaming, no EventSource/WebSocket.
- `src/app/dashboard/tools/page.js`: GET `/api/tools/`, POST `/api/tools/sync/`, POST `/api/tools/test/`; falls back to the static `src/data/fallbackTools.js` catalog when the backend is unavailable.
- `src/app/dashboard/layout.js`: uses `useSession()` only for display name/email. No other component consumes `session.accessToken`.
- `src/app/login/page.js`: `signIn('credentials' | provider)`.
- No `EventSource`, `WebSocket`, SSE, or `ReadableStream` usage exists in `src/`.

### Django backend
- `backend/core/settings.py`: `BASE_DIR` is `backend/`; `PROJECT_ROOT` is repo root. Loads root `.env` with `override=False`, then root `.env.local` with `override=True`. SQLite database at `backend/db.sqlite3`. `WSGI_APPLICATION=core.wsgi.application` only; **no ASGI config, no `channels`, no channel layers/consumers**. DRF default authentication is `JWTAuthentication` only; SimpleJWT access lifetime 60 min, refresh 1 day, rotation and blacklist enabled, `Bearer` header. CORS allows `localhost:3000` / `127.0.0.1:3000` and all origins when `DEBUG` is on. Email backend defaults to console. The only DB model is the custom `authentication.User`; there are no conversation, checkpoint, connected-account, agent-profile, or audit-log models.
- `backend/core/urls.py`: `admin/`, `api/auth/` include, `api/orchestrate/`, `api/tools/`, `api/tools/test/`, `api/tools/sync/`.
- `backend/core/views.py`: imports the orchestrator at module import time (guarded by `try/except` setting `ORCHESTRATOR_LOADED`). **All four functional endpoints are decorated `@permission_classes([AllowAny])`** — orchestrate, tools, test, and sync are unauthenticated.
  - `run_orchestrator` builds `HumanMessage`/`AIMessage` history and an initial state (`messages`, `plan`, `next_agent`, `current_task_index`, `tasks`, `retry_count`, `last_evaluation`, `trace`), then calls `app.invoke(initial_state, config={"recursion_limit": 50})` **synchronously in the Django request thread**. It truncates trace fields for JSON and returns `status/response/plan/tasks/trace/agents_used`.
  - `get_tool_registry` calls `get_registered_tools(...)` and a **synchronous live Composio `sync_composio_live_status()` on every GET**, then computes toolkits/agents metrics.
  - `test_tool_execution` calls `execute_tool_dry_run` (may perform a live Composio execute) synchronously.
  - `sync_composio_tools` calls `sync_composio_live_status()` synchronously.
  - No streaming response, no async views, no WebSocket code.

### LangGraph orchestrator (`backend/orchestrator.py`, ~71 KB)
- Imports `ChatGoogleGenerativeAI`, `StateGraph/START/END`, and `Composio(provider=LangchainProvider())`; injects `COMPOSIO_API_KEY` into a private client header (`_composio._client._client.headers['x-api-key']`).
- Globals: `MAX_RETRIES=3`; `GEMINI_MODEL` default `gemini-3.5-flash-lite`; `GEMINI_FALLBACK_MODELS` default `gemini-3.5-flash,gemini-2.5-flash-lite,gemini-2.5-flash`; `COMPOSIO_USER_ID` default `default` (line ~62).
- `AGENT_REGISTRY`: four hard-coded domains — `it_agent`, `crm_agent`, `sales_agent`, `hr_agent` — each with name, description, system prompt, Composio tool slugs, and toolkits. (The SRS describes three core operational agents: IT, HR, Sales; CRM is an implementation addition.)
- `FALLBACK_TOOLS` (~30 `@tool` functions, lines ~213–908) are deterministic sandbox stand-ins for CRM/IT/Sales/HR/MCP-style actions.
- `web_search_research` (lines ~356–367) uses blocking `urllib.request.urlopen(..., timeout=7)`.
- `_publish_to_linkedin_mcp` (lines ~413–525) uses two blocking `urllib.request.urlopen` calls (10 s / 15 s) to `https://connect.composio.dev/mcp` with JSON-RPC `COMPOSIO_MULTI_EXECUTE_TOOL`, a **hard-coded `account_alias`** and a **hard-coded fallback LinkedIn author URN**.
- `AgentState(TypedDict)`: `messages` (`Annotated[List[BaseMessage], operator.add]`), `plan`, `next_agent`, `current_task_index`, `tasks`, `retry_count`, `last_evaluation`, `trace` (`Annotated[List[Dict], operator.add]`).
- Pydantic schemas: `SubTask`, `SupervisorPlan`, `SupervisorEvaluation` (`verdict: pass|fail|clarify`); `AGENT_CHOICES` is a `Literal` over the four agents, `clarification`, and `FINISH`.
- `_get_llm(...)`: builds the primary and fallback `ChatGoogleGenerativeAI` instances (`max_retries=1`, temperature `0.1` only for non-lite models), optionally binds tools and/or `with_structured_output`, and composes `primary_llm.with_fallbacks(fallback_llms)`.
- `_load_tools_for_agent` (line ~1056) calls `_composio.tools.get(user_id=COMPOSIO_USER_ID, tools=tool_slugs)` and caches results forever in a module-global `_TOOLS_CACHE` keyed only by agent key.
- `supervisor_node`: planning mode uses `_SUPERVISOR_PLANNING_PROMPT` (prompt-level HITL rule: never publish to LinkedIn initially, draft first, require explicit approval); evaluation mode uses `_SUPERVISOR_EVALUATION_PROMPT`, handles pass/fail/clarify with `MAX_RETRIES=3`, and appends trace entries.
- `worker_node` factory: up to `MAX_WORKER_STEPS=5` LLM invocations, executes `tool.invoke(tool_call["args"])` synchronously (line ~1449), collects `ToolMessage`s, then may make a summary LLM call (line ~1484).
- `clarification_node` emits a HITL-style message and routes to `END` — there is no real pause/resume.
- Graph: `START -> supervisor`, conditional edges to the four workers / clarification / `END`; workers return to supervisor; clarification goes to `END`. `app = workflow.compile()` uses **no checkpointer, no `interrupt()`, and no streaming APIs**. `extract_final_response` returns the last non-evaluation `AIMessage`.
- CLI harness (line ~1637) uses the same `app.invoke(..., recursion_limit=50)`.

### Tool registry (`backend/core/tool_registry.py`)
- Module globals `COMPOSIO_API_KEY` / `COMPOSIO_USER_ID`; `TOOL_CATALOG` (lines ~36–856) contains 30+ tool definitions with schema, `sample_params`, `risk_level`, `agent_domain`, and `toolkit`.
- `get_registered_tools(toolkit_filter, agent_filter)` filters the static catalog.
- `sync_composio_live_status()` (line ~873) creates `Composio(api_key=...)` and calls `client.connected_accounts.list()` with **no user scope**, masking the API key in the response and returning `live_connected/connected_apps/timestamp`.
- `execute_tool_dry_run(tool_slug, params)` (line ~922) can call `client.tools.execute(action=..., params=..., user_id=COMPOSIO_USER_ID)` synchronously; otherwise it returns a deterministic sandbox JSON-RPC payload.

### Authentication (`backend/authentication/`)
- Custom email-based `User`/`UserManager`; serializers for register/login (via `RefreshToken.for_user`), profile, password reset, and new password.
- `RegisterView` sends a console email containing a verification JWT derived from `RefreshToken.for_user(user).access_token`; `VerifyEmailView` decodes HS256 with `SECRET_KEY`; `LoginView` checks `is_verified`.
- `RequestPasswordResetEmailView` sends email synchronously; `UserProfileView` is `IsAuthenticated`.
- `SocialLoginView` verifies Google/GitHub tokens with `requests.get(...)` **without a timeout** (lines ~174, 176, 184, 191) and pre-verifies created users.
- There is no link between a Django user and a Composio connected account/user id anywhere in the code or database.

### Streaming / WebSocket
- None. Django is WSGI-only; `channels` is not installed; the frontend uses one-shot `fetch` + `response.json()`; no `EventSource`, `WebSocket`, SSE, `StreamingHttpResponse`, or LangGraph `stream()`/`astream()` calls exist. The only `text/event-stream` strings are HTTP `Accept` headers in the LinkedIn MCP helper.

### Tests
- `backend/tests/test_pipeline.py` is a **standalone script**, not a Django/pytest test. It imports LangGraph and Pydantic but **not** the real `orchestrator.py`; it defines its own simplified state, fake supervisor/worker, and dummy tool, compiles its own graph, and checks five topology conditions (two supervisor calls, populated plan, a `ToolMessage`, `next_agent='FINISH'`, and a final AI summary). It proves the supervisor → worker → supervisor → FINISH shape only, not production behavior.

---

## 2. Installed / pinned versions

Source: `backend/requirements.txt`, cross-checked with `backend/venv/Scripts/python.exe -m pip show`.

| Package | Version |
| --- | --- |
| langgraph | 1.1.10 |
| langchain | 1.2.18 |
| langchain-core | 1.3.3 |
| langchain-google-genai | 4.2.2 |
| langgraph-checkpoint | 4.0.3 |
| langgraph-prebuilt | 1.0.13 |
| langgraph-sdk | 0.3.14 |
| composio | 0.13.0 |
| composio-client | 1.37.0 |
| composio-langchain | 0.13.0 |
| pydantic | 2.13.4 |
| pydantic_core | 2.46.4 |
| Django | 5.0.6 |
| djangorestframework | 3.15.1 |
| djangorestframework-simplejwt | 5.3.1 |
| django-cors-headers | 4.3.1 |
| google-genai | 1.75.0 |
| PyJWT | 2.8.0 |
| requests | 2.31.0 |
| python-dotenv | 1.2.2 |
| websockets | 16.0 |
| websocket-client | 1.9.0 |
| asgiref | 3.11.1 (transitive Django dependency only) |

**Not installed / not pinned:** `channels`, `daphne`, `langgraph-checkpoint-sqlite`, `langgraph-checkpoint-postgres`. `websockets`/`websocket-client` are present but are not wired into Django ASGI or the frontend.

---

## 3. Reusable components

| Component | Location | Reuse value |
| --- | --- | --- |
| `AgentState`, `SubTask`, `SupervisorPlan`, `SupervisorEvaluation`, `AGENT_CHOICES` | `backend/orchestrator.py` | Keep as the canonical Pydantic/TypedDict state contract for the new graph adapter. |
| Supervisor planning/evaluation prompts and retry logic | `_SUPERVISOR_PLANNING_PROMPT`, `_SUPERVISOR_EVALUATION_PROMPT`, `supervisor_node` | Reuse the reasoning and self-correction behavior; replace only the HITL suspension mechanism. |
| `worker_node` factory and tool-call loop | `backend/orchestrator.py` | Can become the body of a single Universal Worker node that reads a persona from the DB. |
| `FALLBACK_TOOLS` sandbox | `backend/orchestrator.py` lines ~213–908 | Useful for offline tests/dry runs; should remain behind an explicit fallback path. |
| `TOOL_CATALOG` and API shapes | `backend/core/tool_registry.py` | Reuse as seed data for a DB-backed registry; keep the public `/api/tools/` response shape stable. |
| `extract_final_response` | `backend/orchestrator.py` | Reuse for the non-streaming compatibility response. |
| JWT stack (`User`, serializers, SimpleJWT settings) | `backend/authentication/` | Reuse for authenticated orchestration once the frontend sends the JWT. |
| NextAuth OAuth → Django social-login bridge | `src/app/api/auth/[...nextauth]/route.js` | Already obtains a real Django JWT for OAuth users; extend it rather than inventing a second auth flow. |
| `apiUrl` helper and dashboard/chat rendering | `src/lib/api.js`, `src/app/dashboard/page.js` | Keep the working chat UI and JSON contract; streaming can be added without rewriting the component. |
| `src/data/fallbackTools.js` | Frontend | Existing offline catalog fallback for the tools page. |

---

## 4. Gemini model name validation

Configured values are in the root `.env` (gitignored, not committed):

```
GEMINI_MODEL=gemini-3.5-flash-lite
GEMINI_FALLBACK_MODELS=gemini-3.5-flash,gemini-2.5-flash-lite,gemini-2.5-flash
```

Checked against the official Gemini API model catalog and per-model pages (fetched 2026-12-02). No live API request was made with the configured key.

| Configured name | Status | Notes |
| --- | --- | --- |
| `gemini-3.5-flash-lite` (primary) | Valid, stable | Listed as a current stable model; supports function calling and structured outputs, which the code uses. |
| `gemini-3.5-flash` (fallback 1) | Valid endpoint but deprecated | Requests are automatically routed to `gemini-3.6-flash`; no longer selectable in AI Studio. |
| `gemini-2.5-flash-lite` (fallback 2) | Valid but access-restricted | Still served, but access is limited to users who have actively used 2.5 models; unsuitable as a new-project fallback guarantee. |
| `gemini-2.5-flash` (fallback 3) | Valid endpoint but deprecated | Requests are automatically routed to `gemini-3.5-flash-lite`. |

**Conclusion:** no configured name is outright invalid, so Phase 0 changes none. Two fallbacks are deprecated and one is access-limited; the fallback chain should be refreshed in a later change after verifying quota/model access. The dashboard header says "Gemini 3.5 Flash" while the backend primary is actually `gemini-3.5-flash-lite` — a UI/config mismatch to resolve.

---

## 4a. Phase 1 contract alignment (applied)

- Planner model resolution is `PLANNER_MODEL` (primary), then `GEMINI_MODEL` (backwards-compatible fallback), then `DEFAULT_PLANNER_MODEL = gemini-3.5-flash-lite`. No deprecated Gemini model is used as a default. The `GEMINI_MODEL` references elsewhere in this audit describe the unchanged legacy `backend/orchestrator.py`.
- `AgentState.results`, `attempts`, and `review_feedback` are mergeable dictionaries keyed by `step_id`: `Dict[str, StepResult]`, `Dict[str, int]`, and `Dict[str, str]` respectively. Each is wired to a pure reducer that returns `{**left, **right}`, so independent step updates merge without overwriting one another; on duplicate keys the later value wins.
- Ingest initializes all three maps as `{}`. Clarification feedback is stored under the sentinel key `__clarification__` because no plan step exists yet; the LangGraph `interrupt()` / `Command(resume=...)` behavior is unchanged.

## 4b. Phase 3A sequential dispatch (applied)

- `backend/engine/graph/supervisor/dispatcher.py` is pure deterministic Python. It selects one ready step, enforces direct `success` dependencies, marks downstream work skipped after failed/rejected/skipped dependencies, detects deadlocks/budget exhaustion, and routes terminal plans to aggregation. It never calls an LLM or external tool.
- `backend/engine/graph/supervisor/aggregator.py` builds the final answer exclusively from validated `StepResult` records and separates completed, failed, rejected, skipped, and not-run work. IDs/URLs are rendered only from `StepResult.data`.
- `backend/engine/graph/supervisor/failure.py` returns a structured failure with the reason and any already-successful work instead of raising an unhandled exception.
- `backend/engine/services/plan_runs.py` executes a validated `Plan` sequentially in a `ThreadPoolExecutor`, merges each worker `StepResult` by `step_id`, passes only successful direct dependency results to the next worker, and uses the existing worker/gateway identity contract (`user_id`, `session_id`). The registry is in-memory and non-durable, like the Phase 2B single-step registry.
- `POST /api/engine/plan-runs/` and `GET /api/engine/plan-runs/{plan_run_id}/` are additive internal endpoints using the same `X-Engine-Token` / `X-Engine-User-Id` authentication as the single-step run API. No `AllowAny` was introduced.
- `StepResult` now additively supports `status="rejected"` and a `data` mapping. The single-step endpoint, legacy orchestrator, dashboard, and migrations are unchanged.

## 5. Composio connected-account resolution per user

Current behavior:

1. A single module-global `COMPOSIO_USER_ID` (default `default`) is read from env in both `orchestrator.py` and `core/tool_registry.py`.
2. Tool discovery uses `_composio.tools.get(user_id=COMPOSIO_USER_ID, tools=tool_slugs)` and caches by agent key only — not by user id.
3. Tool dry-run execution uses `client.tools.execute(..., user_id=COMPOSIO_USER_ID)`.
4. `sync_composio_live_status()` calls `client.connected_accounts.list()` with **no user filter**, so it reports connected apps globally.
5. The LinkedIn MCP helper bypasses the SDK and hard-codes both an `account_alias` and a fallback LinkedIn author URN, so it cannot select a connected account per user at all.
6. `/api/orchestrate/`, `/api/tools/`, `/api/tools/test/`, and `/api/tools/sync/` are `AllowAny`; the frontend does not send the JWT from `session.accessToken`; no request supplies a Django user id to the orchestrator.
7. No Django model or migration stores `user -> Composio user_id/entity -> connected_account_id`.

**Effect:** every request shares one integration identity. There is no per-user account isolation, no attribution for audit logs, and HITL approval cannot be tied to the requesting user's connected account. Phase 1 must introduce a resolver that takes the authenticated Django user, resolves the correct Composio user/connected account (including multi-account aliases), and keys tool caches by `(user_id, agent)` or `(connected_account_id, agent)`. Verify the exact `connected_accounts.list` filtering capability in `composio-client==1.37.0` before committing to a schema.

---

## 6. Synchronous / blocking paths that must leave Django request threads

| Path | Location | Problem |
| --- | --- | --- |
| `app.invoke(...)` for the whole graph | `core/views.py::run_orchestrator` | Synchronous LLM + tool calls hold a WSGI request thread for the entire workflow. |
| `structured_llm.invoke` / `llm_with_tools.invoke` / summary `llm.invoke` | `orchestrator.py` lines ~1182, ~1289, ~1430, ~1484 | Synchronous network calls to Gemini inside the request. |
| `_composio.tools.get(...)` | `orchestrator.py` line ~1056 | Synchronous Composio discovery inside worker execution; global cache. |
| `tool.invoke(...)` | `orchestrator.py` line ~1449 | Synchronous tool execution, including the blocking HTTP calls below. |
| `urllib.request.urlopen(..., timeout=7)` | `orchestrator.py` lines ~359–367 | Blocking web search inside the graph. |
| Two `urlopen` calls to the MCP gateway (10 s / 15 s) | `orchestrator.py` lines ~442, ~501 | Blocking LinkedIn publish inside the graph, with hard-coded account identity. |
| `sync_composio_live_status()` on every GET | `core/views.py::get_tool_registry` → `tool_registry.py::sync_composio_live_status` (line ~873) | Unbounded live network call on a read-only endpoint. |
| `sync_composio_tools` | `core/views.py::sync_composio_tools` | Synchronous network call in a POST. |
| `execute_tool_dry_run` live branch | `core/views.py::test_tool_execution` → `tool_registry.py` line ~922 | Synchronous Composio execute in a POST. |
| `requests.get(...)` with no timeout | `authentication/views.py` lines ~174, 176, 184, 191 | Social-login verification can block indefinitely. |
| `msg.send()` | `authentication/views.py` lines ~42, 105 | Synchronous email sends in request threads (console backend in dev, SMTP in prod). |

Recommended eventual model: Django accepts/authenticates the request, enqueues or starts the graph in a background worker/async task, and streams progress via SSE or Channels; the existing JSON endpoint remains as a compatibility wrapper until clients migrate.

---

## 7. Exact gaps against the target Supervisor + Universal Worker architecture

1. **No Universal Worker node.** The graph statically compiles four worker nodes (`it_agent`, `crm_agent`, `sales_agent`, `hr_agent`). SRS Module 5 FE-2 requires a single Universal Worker that reads a registered agent's persona/prompt/tool bindings at runtime.
2. **Agent roster is code, not data.** `AGENT_REGISTRY` is hard-coded; SRS requires a DB-backed active-agent roster, a registration API/interface, and dynamic injection of agent names/descriptions into the Supervisor prompt.
3. **No zero-trust per-persona tool binding.** Tool slugs are static per agent; the cache is global and keyed only by agent; SRS requires Pydantic/MCP binding derived from a registered agent's approved tool array for the current user.
4. **No persistence or checkpointer.** `workflow.compile()` has no checkpointer; SQLite has no thread/checkpoint tables; no `langgraph-checkpoint-postgres` is installed. SRS requires checkpointing after every node, time travel, and resumption after restart.
5. **No real HITL interruption.** HITL exists only as a prompt rule plus a `clarification_node` that ends the workflow. SRS requires `interrupt()`/breakpoint suspension, an approval queue, and approve/reject REST signals that resume from a checkpoint.
6. **No streaming/WebSocket observability.** The frontend awaits a single JSON response; SRS UC-03/CI-2 require streamed node/tool events with REST polling fallback. Django has no ASGI/Channels; Next 16 route handlers *can* stream, but nothing uses that today.
7. **No user identity in execution.** Endpoints are `AllowAny`, the dashboard does not send `session.accessToken`, and no `user_id`/`thread_id` reaches the graph. SRS requires authenticated users, per-user tool permissions, and auditable actions.
8. **Composio account resolution is global/hard-coded.** See section 5. Connected accounts are not resolved per user; a hard-coded LinkedIn alias/author would publish as the wrong identity for other users.
9. **No audit log or approval storage.** SRS requires immutable audit logging of tool executions and HITL decisions; the current `trace` is transient response JSON.
10. **No RAG / pgvector.** SRS Module 7 requires grounded policy retrieval; no vector store or embedding code exists.
11. **Incomplete reliability controls.** LLM `max_retries=1`, no explicit backoff, third-party HTTP calls without unified timeouts/retries, and no workflow-level error recovery beyond evaluation retries.
12. **Live network work on GET and in request threads.** See section 6; this conflicts with the SRS latency targets (<5 s to first action, <30 s for ≤3 tool calls).
13. **Tests do not cover production code.** The standalone test compiles a different graph and mocks the LLM/tool boundary; there are no Django API tests, no graph tests with a checkpointer, and no Composio isolation tests.
14. **Static catalog in production path.** `TOOL_CATALOG` and `FALLBACK_TOOLS` are in source; sandbox stand-ins can be selected during normal runs, which is acceptable for a prototype but not a data-driven registry.
15. **Minor mismatches.** SRS describes three core agents while four are implemented; UI advertises "Gemini 3.5 Flash" while the backend uses Flash-Lite; frontend credentials sign-in issues a mock JWT that is not accepted by Django (`AllowAny` currently masks this).

---

## 8. Recommended minimal migration path

The guiding constraint is to preserve current behavior while adding adapters behind flags; do not rewrite `orchestrator.py` or the dashboard wholesale.

1. **Phase 1 — foundations, no user-visible behavior change**
   - Add a thin `backend/orchestration/` adapter that imports the existing graph/builders from `orchestrator.py` instead of copying them.
   - Introduce an explicit execution context (`user_id`, `thread_id`, optional `checkpointer`) and a feature-flagged path that does not alter the current endpoint response shape.
   - Add configuration validation/startup checks for Gemini model names and Composio settings; log warnings only, no config changes.
   - Add tests for the adapter and for model-name validation with mocked clients; keep `backend/tests/test_pipeline.py` untouched.
2. **Phase 2 — identity and data model**
   - Add Django models/migrations for `AgentProfile` (seed from `AGENT_REGISTRY`), `UserConnectedAccount` (Django user → Composio user/connected account), `WorkflowThread`/checkpoint references, `HITLRequest`, and `AuditEvent`.
   - Add a per-user Composio resolver and key `_TOOLS_CACHE` by resolved account + agent; remove the hard-coded LinkedIn alias/author.
   - Behind a flag, require `IsAuthenticated` on orchestrate/tools/test/sync and have the frontend send `session.accessToken`; keep the old open behavior until the client is updated.
3. **Phase 3 — single Universal Worker**
   - Convert the four worker factories into one worker node that loads persona prompt and tool bindings from `AgentProfile` for the routed agent key.
   - Make the Supervisor prompt data-driven from active `AgentProfile` rows; keep the static registry only as seed/fallback.
   - Preserve the existing `AGENT_CHOICES`/routing keys so the graph shape and trace format stay compatible.
4. **Phase 4 — persistence and HITL**
   - Add a checkpointer (in-memory for tests, SQLite for local dev, PostgreSQL for production) and pass `thread_id` in the graph config.
   - Replace the prompt-only LinkedIn rule and `clarification_node -> END` with real `interrupt()`, `HITLRequest` records, and approve/reject endpoints that resume via `Command`.
5. **Phase 5 — streaming and background execution**
   - Move graph execution out of the request thread (async view + background task, or a dedicated worker service).
   - Stream node/tool events to the dashboard using SSE via a Next.js 16 Route Handler with a `ReadableStream`, or Django Channels if WebSockets are chosen; implement the SRS REST-polling fallback. Keep the existing one-shot JSON endpoint as a compatibility path.
   - Only then extend `src/app/dashboard/page.js` to consume events, preserving its existing message rendering.
6. **Phase 6 — hardening**
   - Timeouts/retries for all outbound HTTP, no live Composio call on `GET /api/tools/`, unified audit events, and refresh of deprecated Gemini fallback names after quota checks. RAG/pgvector is a separate later feature.

---

## 9. Risks and open questions

- Choosing SSE vs WebSockets affects Django deployment (WSGI vs ASGI/Channels) and proxy buffering; see `OPEN_QUESTIONS.md` Q1.
- `langgraph-checkpoint-postgres` is absent and PostgreSQL is not configured; adding persistence is a new dependency/infrastructure requirement (Q2).
- Composio's exact per-user connected-account filtering semantics in `composio-client==1.37.0` are not yet verified (Q4).
- Enabling authentication changes public endpoint behavior; it must be flag-gated and coordinated with the frontend (Q6).
- Replacing the global tool cache and hard-coded LinkedIn identity may break the currently working demo flow until per-user accounts exist (Q13).
- The installed `langgraph==1.1.10` emits a `LangChainPendingDeprecationWarning` about `allowed_objects` from `langgraph/checkpoint/serde/jsonplus.py`; non-blocking but should be tracked on upgrade.
- Root `.env` is gitignored but contains live credentials; docs intentionally omit all secret values.
- The SRS is a broad specification; RAG/pgvector, rate limiting, RBAC roles, and time travel are out of scope for the minimal migration path above unless explicitly prioritized.

See `docs/DECISIONS.md` for Phase 0 decisions and `docs/OPEN_QUESTIONS.md` for the full question list.

---

## 10. Verification performed (Phase 0)

| Command | Result |
| --- | --- |
| `backend\venv\Scripts\python.exe backend\tests\test_pipeline.py` | PASS — 5/5 checks; standalone graph topology test; prints a non-blocking `LangChainPendingDeprecationWarning` about `allowed_objects`. |
| `backend\venv\Scripts\python.exe backend\manage.py check` | `System check identified no issues (0 silenced).` (same non-blocking warning). |
| `backend\venv\Scripts\python.exe backend\manage.py test` | `Ran 0 tests`, `System check identified no issues (0 silenced).` — confirms no Django test suite exists yet. |
| `backend\venv\Scripts\python.exe -m pip show ...` | Versions in section 2 confirmed; `channels`, `daphne`, `langgraph-checkpoint-sqlite`, `langgraph-checkpoint-postgres` not found. |

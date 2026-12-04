# Automa

**A neuro-symbolic, multi-agent orchestration platform for autonomous business workflows.**

Automa pairs probabilistic LLM planning with deterministic routing and strict schema validation.
A supervisor agent decomposes a request into an ordered plan, routes each task to a specialist
worker, reviews the result, and decides whether to retry, continue, or finish.

[![Next.js](https://img.shields.io/badge/Next.js-16-black.svg)](https://nextjs.org/)
[![React](https://img.shields.io/badge/React-19-149ECA.svg)](https://react.dev/)
[![Tailwind CSS](https://img.shields.io/badge/Tailwind_CSS-4-38B2AC.svg)](https://tailwindcss.com/)
[![Django](https://img.shields.io/badge/Django-5-092E20.svg)](https://www.djangoproject.com/)
[![LangGraph](https://img.shields.io/badge/LangGraph-StateGraph-FF6F00.svg)](https://github.com/langchain-ai/langgraph)
[![Composio](https://img.shields.io/badge/Composio-Enterprise_Tools-6A1B9A.svg)](https://composio.dev/)

---

## Features

- **Supervisor–worker orchestration** — a typed LangGraph `StateGraph` maintains conversation
  state, the current plan, task progress, and an execution trace.
- **Deterministic routing** — Pydantic-validated structured output constrains the supervisor to
  valid worker targets, preventing hallucinated transitions.
- **Cyclic quality review** — each worker result is evaluated before the graph advances, with a
  bounded retry budget per task.
- **Enterprise tool registry** — 30+ actions across Slack, Gmail, WhatsApp, LinkedIn, Notion,
  Google Docs/Drive/Sheets, Microsoft 365, HubSpot, GitHub, Jira, and Canva. Tools are tagged by
  agent domain and risk level, and can be dry-run from the dashboard.
- **Full authentication stack** — Django REST Framework with an email-based user model, JWT
  access/refresh tokens, email verification, and password reset.
- **Dashboard** — live orchestration chat with a state trace, agent fleet view, workflow and
  analytics pages, governance view, and an interactive MCP tool registry.

## Architecture

```mermaid
graph TD
    A[Next.js Dashboard] -->|REST / JWT| B[Django API]
    B --> C[LangGraph START]
    C --> D[Supervisor Agent]
    D -->|validated plan + next_agent| E{Route}
    E -->|it_agent| F1[IT & Engineering]
    E -->|crm_agent| F2[CRM & Pipeline]
    E -->|sales_agent| F3[Sales & Marketing]
    E -->|hr_agent| F4[HR & Administrative]
    E -->|FINISH| H[END]
    F1 -->|tool results| D
    F2 -->|tool results| D
    F3 -->|tool results| D
    F4 -->|tool results| D
```

The supervisor owns planning and evaluation. Workers own domain execution through Composio-backed
tools. `backend/orchestrator.py` contains the graph; `backend/core/tool_registry.py` contains the
MCP tool catalog.

## Tech stack

| Layer | Technologies |
| :--- | :--- |
| Frontend | Next.js 16 (App Router), React 19, Tailwind CSS 4, Lucide icons |
| Auth (frontend) | NextAuth.js (credentials + Google/GitHub OAuth), proxied to Django |
| Backend | Python 3.11+, Django 5, Django REST Framework, SimpleJWT |
| Orchestration | LangGraph, LangChain, Google Gemini |
| Integrations | Composio SDK, MCP-style tool registry |
| Validation | Pydantic V2 structured outputs |

## Repository structure

```text
.
├── src/
│   ├── app/
│   │   ├── api/auth/[...nextauth]/   # NextAuth route + OAuth bridge
│   │   ├── dashboard/                # Chat, agents, tools, workflows, analytics, governance
│   │   ├── login/                    # Authentication screen
│   │   ├── layout.js
│   │   └── page.js                   # Landing page
│   ├── data/fallbackTools.js         # Offline tool catalog for the dashboard
│   └── lib/api.js                    # Shared API base URL helper
├── backend/
│   ├── authentication/               # Custom user, JWT auth, verification, reset
│   ├── core/                         # Django settings, API views, tool registry
│   ├── tests/test_pipeline.py        # Standalone offline graph test
│   ├── orchestrator.py               # LangGraph supervisor–worker engine
│   ├── manage.py
│   └── requirements.txt
├── docs/Automa-SRS.docx              # Software requirements specification
├── .env.example
└── package.json
```

## Getting started

### Prerequisites

- Node.js 20+
- Python 3.11+
- A [Gemini API key](https://ai.google.dev/) and a [Composio API key](https://composio.dev/)
  for live tool execution

### 1. Configure the environment

```bash
cp .env.example .env
```

Fill in the values you need. The app runs without AI keys for UI exploration; orchestration and
live tool calls require `GEMINI_API_KEY` and `COMPOSIO_API_KEY`.

Key settings:

| Variable | Purpose |
| :--- | :--- |
| `NEXTAUTH_SECRET` | Signing secret for NextAuth sessions |
| `NEXT_PUBLIC_API_URL` | Django API base URL (default `http://127.0.0.1:8000`) |
| `DEMO_EMAIL` / `DEMO_PASSWORD` | Optional password sign-in for local demos |
| `SECRET_KEY` | Django signing secret |
| `GEMINI_API_KEY` | Gemini access for the supervisor and workers |
| `COMPOSIO_API_KEY` | Composio access for enterprise tools |

### 2. Backend

```bash
cd backend
python -m venv venv

# Windows
.\venv\Scripts\activate
# macOS / Linux
source venv/bin/activate

pip install -r requirements.txt
python manage.py migrate
python manage.py runserver
```

The API is served at `http://127.0.0.1:8000`.

### 3. Frontend

From the repository root:

```bash
npm install
npm run dev
```

Open `http://localhost:3000`.

## API reference

All endpoints are prefixed with `/api`.

| Method | Endpoint | Description |
| :--- | :--- | :--- |
| `POST` | `/auth/register/` | Create an account and send a verification email |
| `POST` | `/auth/login/` | Obtain JWT access and refresh tokens |
| `GET` | `/auth/email-verify/?token=…` | Verify an email address |
| `POST` | `/auth/token/refresh/` | Refresh an access token |
| `POST` | `/auth/request-reset-email/` | Request a password reset link |
| `POST` | `/auth/password-reset-complete/` | Set a new password |
| `GET` | `/auth/profile/` | Current user profile (authenticated) |
| `POST` | `/orchestrate/` | Run the LangGraph orchestration pipeline |
| `GET` | `/tools/` | List the MCP tool registry |
| `POST` | `/tools/test/` | Dry-run a registered tool |
| `POST` | `/tools/sync/` | Sync live Composio connection status |

## Testing

The graph can be exercised without live API keys. The test is self-contained and mocks the
LLM/tool boundary:

```bash
python backend/tests/test_pipeline.py
```

Frontend linting:

```bash
npm run lint
```

## Notes

- Email delivery uses Django's console backend in development. Set `EMAIL_BACKEND` and SMTP
  credentials in `.env` to send real mail.
- SQLite is used for local development. `backend/db.sqlite3` is intentionally git-ignored.
- The database and Python virtual environment should be recreated locally, not committed.

## License

All rights reserved.

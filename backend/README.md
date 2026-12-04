# Backend

Django REST API and the LangGraph orchestration engine for Automa.

## Responsibilities

- Email-based authentication with JWT access/refresh tokens.
- Email verification and password reset flows.
- Orchestration endpoint that runs the supervisor–worker graph.
- MCP-style tool registry with dry-run execution and Composio status sync.

## Layout

```text
backend/
├── authentication/        # User model, serializers, auth views
├── core/                  # Settings, URLs, orchestration views, tool registry
├── tests/test_pipeline.py # Offline LangGraph pipeline test
├── orchestrator.py        # Supervisor–worker StateGraph
├── manage.py
└── requirements.txt
```

## Setup

Run these commands from the `backend/` directory:

```bash
python -m venv venv

# Windows
.\venv\Scripts\activate
# macOS / Linux
source venv/bin/activate

pip install -r requirements.txt
python manage.py migrate
python manage.py runserver
```

The API listens on `http://127.0.0.1:8000`. Configuration is read from the repository-root
`.env` file (see `.env.example`).

## Endpoints

| Method | Endpoint | Description |
| :--- | :--- | :--- |
| `POST` | `/api/auth/register/` | Register a user |
| `POST` | `/api/auth/login/` | Log in and obtain JWT tokens |
| `GET` | `/api/auth/email-verify/?token=…` | Verify an email address |
| `POST` | `/api/auth/token/refresh/` | Refresh an access token |
| `POST` | `/api/auth/request-reset-email/` | Request a password reset |
| `GET` | `/api/auth/password-reset/<uidb64>/<token>/` | Validate a reset token |
| `PATCH` | `/api/auth/password-reset-complete/` | Set a new password |
| `GET` | `/api/auth/profile/` | Authenticated user profile |
| `POST` | `/api/auth/social-login/` | Exchange an OAuth token for JWTs |
| `POST` | `/api/orchestrate/` | Run the orchestration graph |
| `GET` | `/api/tools/` | List registered tools |
| `POST` | `/api/tools/test/` | Dry-run a tool |
| `POST` | `/api/tools/sync/` | Sync Composio status |

## Testing

```bash
python tests/test_pipeline.py
```

The pipeline test is self-contained and does not require live API keys.

# Automa Django Backend

This is the Django backend for the Automa project, including a complete authentication module.

## Features
- Custom User Model (Email-based authentication)
- JWT Authentication (using `djangorestframework-simplejwt`)
- User Registration (Signup)
- Email Verification (Using JWT tokens)
- Login
- Password Reset (Forgot Password) module

## Setup Instructions

Since you may not have Python installed or in your system PATH, please ensure Python 3.x is installed from [python.org](https://www.python.org/downloads/) or the Microsoft Store.

1. **Create a virtual environment:**
```bash
python -m venv venv
```

2. **Activate the virtual environment:**
- On Windows: `.\venv\Scripts\activate`
- On macOS/Linux: `source venv/bin/activate`

3. **Install dependencies:**
```bash
pip install -r requirements.txt
```

4. **Run migrations:**
```bash
python manage.py makemigrations authentication
python manage.py migrate
```

5. **Run the server:**
```bash
python manage.py runserver
```

## API Endpoints

- `POST /api/auth/register/` - Register a new user
- `POST /api/auth/login/` - Login and get JWT tokens
- `GET /api/auth/email-verify/?token=<token>` - Verify email
- `POST /api/auth/request-reset-email/` - Request a password reset email
- `GET /api/auth/password-reset/<uidb64>/<token>/` - Verify password reset token
- `PATCH /api/auth/password-reset-complete/` - Set new password
- `POST /api/auth/token/refresh/` - Refresh JWT token
- `GET /api/auth/profile/` - Get user profile (requires authentication)

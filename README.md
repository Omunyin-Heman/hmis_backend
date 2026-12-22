# Hospital Management Information System (HMIS) – Backend

A modular Hospital Management Information System backend built with Django and Django REST Framework. The system provides backend services for clinical operations, patient management, appointments, laboratory, pharmacy, radiology, finance, human resources, insurance, supply chain and other hospital workflows.

## Technology Stack

- Python
- Django 6.0.4
- Django REST Framework 3.17.1
- PostgreSQL
- psycopg2-binary
- Django REST Framework Simple JWT
- Django Channels
- OpenAI API
- Google GenAI
- WHO ICD integration

## Main Application Modules

- AI services
- Appointments
- Clinical services and admissions
- Core authentication and access management
- Finance and billing
- Human resources
- Insurance
- Laboratory
- Patient management
- Pharmacy
- Radiology
- Supply chain
- Wards and related hospital workflows

## Prerequisites

- Python compatible with Django 6.0
- PostgreSQL
- Git
- pip

## Installation and Setup

### 1. Clone the repository

```bash
git clone https://github.com/Omunyin-Heman/hmis_backend.git
cd hmis_backend
```

### 2. Create and activate a virtual environment

Windows PowerShell:

```powershell
python -m venv venv
.\venv\Scripts\Activate.ps1
```

### 3. Install dependencies

```bash
python -m pip install --upgrade pip
pip install -r requirements.txt
```

### 4. Configure environment variables

Create a private `.env` file using `.env.example` as a reference.

Configure the following:

- `DJANGO_SECRET_KEY`
- `DEBUG`
- `DB_NAME`
- `DB_USER`
- `DB_PASSWORD`
- `DB_HOST`
- `DB_PORT`
- `AI_PROVIDER`
- `OPENAI_API_KEY`
- `GEMINI_API_KEY`
- `OLLAMA_BASE_URL`
- `WHO_ICD_CLIENT_ID`
- `WHO_ICD_CLIENT_SECRET`
- `WHO_ICD_RELEASE`
- `WHO_ICD_LANGUAGE`

Never commit your actual `.env` file.

### 5. Configure PostgreSQL

Create a PostgreSQL database and database user, then configure their credentials in your private `.env` file.

### 6. Review database migrations

Before applying migrations, review the migration plan:

```bash
python manage.py showmigrations
python manage.py migrate --plan
```

Apply migrations only after confirming the target database and reviewing the planned changes:

```bash
python manage.py migrate
```

### 7. Run Django system checks

```bash
python manage.py check
```

### 8. Start the development server

```bash
python manage.py runserver
```

## Testing

Run the test suite using:

```bash
python manage.py test
```

To run a specific application test:

```bash
python manage.py test apps.clinical
```

## Security Guidelines

- Never commit `.env` files or credentials.
- Never commit patient records or personally identifiable health information.
- Do not publish database backups or production data exports.
- Use environment variables for application secrets.
- Review access permissions and facility-level data isolation before deployment.
- Use secure production settings and HTTPS in deployed environments.

## Project Status

This repository contains the backend source code for an evolving modular HMIS. Database configuration, external integrations and deployment requirements should be reviewed for each environment.

## Author

**Heman Omunyin**

GitHub: [Omunyin-Heman](https://github.com/Omunyin-Heman)

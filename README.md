# Sinday Store POS Management System

## Project Overview

The Sinday Store POS Management System is a web-based application designed to help manage store operations. It provides features for handling product inventory, processing sales transactions, and monitoring store activities.

The system uses a web-based frontend, a FastAPI backend, and a MySQL database. The FastAPI backend handles API requests and communicates with the database.

## Technologies Used

- HTML, CSS, and JavaScript
- PHP
- Python and FastAPI
- MySQL / MariaDB
- Docker and Docker Compose
- XAMPP
- JWT authentication

## Project Structure

- `ADMIN/` – Admin interface and related files
- `USER/` – Staff interface and related files
- `auth/` – Authentication-related files
- `backend-fastapi-test/` – FastAPI backend and Docker configuration
- `video/` – System walkthrough video
- `MEMBERS.md` – Project member information

## How to Run the System

### 1. Start XAMPP

1. Open the XAMPP Control Panel.
2. Start Apache.
3. Open the project through your local browser.

### 2. Start the FastAPI Backend

Open PowerShell and run:

```powershell
cd "C:\xampp\htdocs\POS SYSTEM\backend-fastapi-test"
docker compose --env-file "C:\xampp\private\sinday-docker\.env" up -d
```

### 3. Check the Backend

Open these addresses in your browser:

- API Health: http://localhost:8012/api/health
- Database Health: http://localhost:8012/api/health/database
- API Documentation: http://localhost:8012/docs

### 4. Open the Frontend

The frontend is available through the local XAMPP server:

`http://localhost/POS%20SYSTEM/`

## Backend and Database

The FastAPI backend handles API requests and database operations. The frontend communicates with the backend through API endpoints.

The development and testing backend uses a separate test database to avoid modifying the production database during testing.

Database credentials and environment configuration are stored outside the project folder and must not be published.

## Testing

The backend includes automated tests for API functionality, authentication, authorization, inventory operations, and checkout processing.

Run the backend tests from the `backend-fastapi-test` directory:

```powershell
.\.venv\Scripts\python.exe -m pytest -q --basetemp .pytest-tmp
```

## Project Member

See `MEMBERS.md`.

## Notes

- Keep environment files, passwords, tokens, and database backups private.
- Start the Docker backend before using frontend features that depend on the API.
- Use the separate test database when testing the development backend.

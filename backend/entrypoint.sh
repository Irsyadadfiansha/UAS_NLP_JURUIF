#!/bin/sh
set -e

echo "Running Alembic migrations..."
alembic upgrade head

echo "Ensuring initial admin user exists..."
python -m scripts.seed --admin-only || true

echo "Starting JuruIF FastAPI server..."
exec uvicorn app.main:app --host 0.0.0.0 --port 8000

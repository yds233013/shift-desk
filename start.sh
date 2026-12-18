#!/bin/sh
# Hosted start: migrate, keep the next shifts built from the weekly pattern, serve.
set -e
python manage.py migrate --noinput
python manage.py ensure_shifts
exec gunicorn shiftdesk.wsgi --bind "0.0.0.0:${PORT:-8000}" --workers 2 --timeout 60

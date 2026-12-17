#!/bin/sh
# Hosted start: migrate, build the sample lab once into an empty database, keep the roster filled, serve.
set -e
python manage.py migrate --noinput
if ! python manage.py shell -c "from desk.models import Shift; import sys; sys.exit(0 if Shift.objects.exists() else 1)"; then
  python manage.py seed_demo
fi
python manage.py ensure_shifts
exec gunicorn shiftdesk.wsgi --bind "0.0.0.0:${PORT:-8000}" --workers 2 --timeout 60

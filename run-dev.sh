#!/usr/bin/env bash
# Start the SOP module on this computer for development. Fictional test people only. Stop with Control-C.
cd "$(dirname "$0")" || exit 1
source .venv/bin/activate
export DJANGO_DEBUG=true
python manage.py migrate -v0
python manage.py seed_demo
echo
echo "Open http://localhost:8000/ and choose Alex Adminson (the test administrator)."
python manage.py runserver 8000

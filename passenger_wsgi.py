"""
passenger_wsgi.py — entry point for cPanel "Setup Python App" (Passenger).

cPanel's Python App runner imports `application` from this file.
We simply delegate to Django's WSGI application defined in core/wsgi.py.

Environment variables are loaded by core/settings.py via python-dotenv,
so make sure a `.env` file exists at the project root on the server
(or set the variables in the cPanel "Setup Python App" UI).
"""
import os
import sys

PROJECT_ROOT = os.path.dirname(os.path.abspath(__file__))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "core.settings")

from core.wsgi import application  # noqa: E402  (must come after sys.path tweak)

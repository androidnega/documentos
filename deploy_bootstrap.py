"""
deploy_bootstrap.py — one-shot setup helper for cPanel deployments without SSH.

Run this from cPanel "Setup Python App" → "Execute Python Script" by entering:

    deploy_bootstrap.py

It will:
  1. Run database migrations
  2. Collect static files
  3. (Optionally) create a superuser if env vars DJANGO_SUPERUSER_USERNAME / EMAIL / PASSWORD are set

Safe to re-run; migrate and collectstatic are idempotent.
After the first successful run you can delete this file from File Manager.
"""
import os
import sys
import django

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "core.settings")
django.setup()

from django.core.management import call_command  # noqa: E402

print(">>> Running migrate ...")
call_command("migrate", interactive=False, verbosity=2)

print("\n>>> Running collectstatic ...")
call_command("collectstatic", interactive=False, verbosity=1)

su_user = os.environ.get("DJANGO_SUPERUSER_USERNAME")
su_email = os.environ.get("DJANGO_SUPERUSER_EMAIL", "")
su_pass = os.environ.get("DJANGO_SUPERUSER_PASSWORD")

if su_user and su_pass:
    from django.contrib.auth import get_user_model

    User = get_user_model()
    if User.objects.filter(username=su_user).exists():
        print(f"\n>>> Superuser '{su_user}' already exists — skipping.")
    else:
        print(f"\n>>> Creating superuser '{su_user}' ...")
        User.objects.create_superuser(username=su_user, email=su_email, password=su_pass)
        print("    Superuser created.")
else:
    print(
        "\n>>> Skipping superuser creation "
        "(set DJANGO_SUPERUSER_USERNAME and DJANGO_SUPERUSER_PASSWORD env vars to enable)."
    )

print("\n>>> Bootstrap complete. Restart the app in Setup Python App.")

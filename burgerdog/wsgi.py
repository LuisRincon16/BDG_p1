"""WSGI config for Burger Dog Grill."""

import os

from django.core.wsgi import get_wsgi_application

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "burgerdog.settings")

application = get_wsgi_application()

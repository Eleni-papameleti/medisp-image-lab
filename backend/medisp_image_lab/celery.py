"""Celery application configuration for MedISP Image Lab."""

import os

from celery import Celery

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "medisp_image_lab.settings")

app = Celery("medisp_image_lab")
app.config_from_object("django.conf:settings", namespace="CELERY")
app.autodiscover_tasks()

"""Tests for the Celery integration."""

from django.conf import settings
from django.test import SimpleTestCase

from medisp_image_lab.celery import app
from ml.tasks import celery_health_check


class CeleryConfigurationTests(SimpleTestCase):
    def test_celery_uses_the_configured_broker(self):
        self.assertEqual(app.conf.broker_url, settings.CELERY_BROKER_URL)

    def test_health_check_task_can_be_executed(self):
        result = celery_health_check.apply().get()

        self.assertEqual(result, "celery worker ready")

"""Small Celery tasks used to verify the worker during Day 6."""

from celery import shared_task


@shared_task(name="ml.celery_health_check")
def celery_health_check():
    """Return a simple result to confirm that a worker can execute tasks."""
    return "celery worker ready"

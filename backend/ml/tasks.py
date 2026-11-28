"""Small Celery tasks used to verify the worker during Day 6."""

import logging
from io import BytesIO

from celery import shared_task
from django.core.files.base import ContentFile
from django.db import transaction
from django.utils import timezone

from .models import TrainedModel, TrainingJob
from .training_options import TrainingValidationError

logger = logging.getLogger(__name__)


def _delete_artifact(model, artifact_name):
    """Best-effort cleanup if storage succeeded but database persistence failed."""
    if model is None or not artifact_name:
        return
    try:
        model.model_file.storage.delete(artifact_name)
    except Exception:
        logger.exception("Could not remove orphaned model artifact %s", artifact_name)


@shared_task(name="ml.celery_health_check")
def celery_health_check():
    """Return a simple result to confirm that a worker can execute tasks."""
    return "celery worker ready"


@shared_task(name="ml.train_classification_job")
def train_classification_job(job_id):
    """Train and persist the fitted pipeline for one existing TrainingJob."""
    job = TrainingJob.objects.select_related("dataset").get(pk=job_id)
    if job.status == TrainingJob.Status.COMPLETED:
        return {"job_id": job.pk, "status": job.status}

    job.status = TrainingJob.Status.RUNNING
    job.started_at = timezone.now()
    job.completed_at = None
    job.error_message = ""
    job.save(update_fields=("status", "started_at", "completed_at", "error_message"))

    trained_model = None
    artifact_name = None
    try:
        import joblib

        from .training import fit_random_forest

        pipeline, metrics, params, metadata = fit_random_forest(
            job.dataset, job.hyperparameters
        )
        buffer = BytesIO()
        joblib.dump(pipeline, buffer, compress=3)
        artifact_bytes = buffer.getvalue()
        trained_model = TrainedModel(
            job=job,
            name=f"Random Forest — {job.dataset.name}"[:255],
            metadata=metadata,
        )
        trained_model.model_file.save(
            f"training-{job.pk}.joblib",
            ContentFile(artifact_bytes),
            save=False,
        )
        artifact_name = trained_model.model_file.name

        with transaction.atomic():
            trained_model.save()
            job.hyperparameters = params
            job.metrics = metrics
            job.status = TrainingJob.Status.COMPLETED
            job.error_message = ""
            job.completed_at = timezone.now()
            job.save(
                update_fields=(
                    "hyperparameters",
                    "metrics",
                    "status",
                    "error_message",
                    "completed_at",
                )
            )
    except TrainingValidationError as error:
        _delete_artifact(trained_model, artifact_name)
        job.status = TrainingJob.Status.FAILED
        job.metrics = {}
        job.error_message = str(error)
        job.completed_at = timezone.now()
        job.save(update_fields=("status", "metrics", "error_message", "completed_at"))
        return {"job_id": job.pk, "status": job.status}
    except Exception:
        logger.exception("Training job %s failed", job.pk)
        _delete_artifact(trained_model, artifact_name)
        job.status = TrainingJob.Status.FAILED
        job.metrics = {}
        job.error_message = (
            "Training failed unexpectedly. Please retry or contact the instructor."
        )
        job.completed_at = timezone.now()
        job.save(update_fields=("status", "metrics", "error_message", "completed_at"))
        return {"job_id": job.pk, "status": job.status}

    return {"job_id": job.pk, "status": job.status}

"""Authenticated REST views for asynchronous model training."""

import logging
from pathlib import PurePosixPath

from django.http import FileResponse, HttpResponse
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import status
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from .models import Dataset, TrainedModel, TrainingJob
from .reports import render_training_report
from .tasks import train_classification_job
from .training_options import TrainingValidationError, normalize_hyperparameters

logger = logging.getLogger(__name__)
DEFAULT_PAGE_SIZE = 25
MAX_PAGE_SIZE = 100


def _job_payload(job):
    trained_model = getattr(job, "trained_model", None)
    model_payload = None
    if trained_model is not None:
        model_payload = {
            "id": trained_model.pk,
            "name": trained_model.name,
            "created_at": trained_model.created_at.isoformat(),
            "download_url": f"/api/ml/training-jobs/{job.pk}/download/",
        }
    return {
        "id": job.pk,
        "dataset_id": job.dataset_id,
        "dataset_name": job.dataset.name,
        "algorithm": job.algorithm,
        "hyperparameters": job.hyperparameters,
        "status": job.status,
        "celery_task_id": job.celery_task_id,
        "created_at": job.created_at.isoformat(),
        "started_at": job.started_at.isoformat() if job.started_at else None,
        "completed_at": job.completed_at.isoformat() if job.completed_at else None,
        "metrics": job.metrics,
        "error_message": job.error_message,
        "trained_model": model_payload,
    }


def _owner_jobs(user):
    return TrainingJob.objects.filter(dataset__owner=user).select_related("dataset")


@api_view(["GET", "POST"])
@permission_classes([IsAuthenticated])
def training_job_list_create_view(request):
    """List the current user's jobs or enqueue a new Random Forest training job."""
    if request.method == "GET":
        try:
            page = int(request.query_params.get("page", 1))
            page_size = int(request.query_params.get("page_size", DEFAULT_PAGE_SIZE))
        except (TypeError, ValueError):
            return Response(
                {"error": "Page and page_size must be positive whole numbers."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if page < 1 or page_size < 1:
            return Response(
                {"error": "Page and page_size must be positive whole numbers."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        page_size = min(page_size, MAX_PAGE_SIZE)
        jobs = _owner_jobs(request.user)
        count = jobs.count()
        page_count = max(1, (count + page_size - 1) // page_size)
        page = min(page, page_count)
        start = (page - 1) * page_size
        return Response(
            {
                "count": count,
                "page": page,
                "page_size": page_size,
                "pages": page_count,
                "results": [
                    _job_payload(job) for job in jobs[start : start + page_size]
                ],
            }
        )

    dataset_id = request.data.get("dataset_id")
    try:
        dataset_id = int(dataset_id)
    except (TypeError, ValueError):
        return Response(
            {"error": "dataset_id must identify one of your datasets."},
            status=status.HTTP_400_BAD_REQUEST,
        )
    dataset = get_object_or_404(Dataset, pk=dataset_id, owner=request.user)
    algorithm = request.data.get("algorithm", "random_forest")
    if algorithm != "random_forest":
        return Response(
            {"error": "Day 6 currently supports Random Forest only."},
            status=status.HTTP_400_BAD_REQUEST,
        )

    try:
        hyperparameters = normalize_hyperparameters(
            request.data.get("hyperparameters", {})
        )
    except TrainingValidationError as error:
        return Response({"error": str(error)}, status=status.HTTP_400_BAD_REQUEST)

    job = TrainingJob.objects.create(
        dataset=dataset,
        algorithm=algorithm,
        hyperparameters=hyperparameters,
    )
    try:
        async_result = train_classification_job.delay(job.pk)
    except Exception:
        logger.exception("Could not enqueue training job %s", job.pk)
        job.status = TrainingJob.Status.FAILED
        job.error_message = (
            "Training could not be queued because the worker service is unavailable. "
            "Please retry shortly."
        )
        job.completed_at = timezone.now()
        job.save(update_fields=("status", "error_message", "completed_at"))
        return Response(
            {
                "job": _job_payload(job),
                "error": job.error_message,
            },
            status=status.HTTP_503_SERVICE_UNAVAILABLE,
        )

    if async_result.id:
        TrainingJob.objects.filter(pk=job.pk).update(
            celery_task_id=str(async_result.id)
        )
    job.refresh_from_db()
    return Response(_job_payload(job), status=status.HTTP_202_ACCEPTED)


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def training_job_detail_view(request, job_id):
    """Return status and result data only for jobs owned by the current user."""
    job = get_object_or_404(_owner_jobs(request.user), pk=job_id)
    return Response(_job_payload(job))


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def training_job_report_view(request, job_id):
    """Download a printable HTML report for one of the user's completed jobs."""
    job = get_object_or_404(_owner_jobs(request.user), pk=job_id)
    if job.status != TrainingJob.Status.COMPLETED:
        return Response(
            {"error": "A report is available after training has completed."},
            status=status.HTTP_409_CONFLICT,
        )

    response = HttpResponse(
        render_training_report(job), content_type="text/html; charset=utf-8"
    )
    response["Content-Disposition"] = (
        f'attachment; filename="training-report-{job.pk}.html"'
    )
    response["Cache-Control"] = "private, no-store"
    response["X-Content-Type-Options"] = "nosniff"
    return response


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def training_job_download_view(request, job_id):
    """Stream the stored artifact only to the owner of the source dataset."""
    job = get_object_or_404(_owner_jobs(request.user), pk=job_id)
    try:
        trained_model = job.trained_model
    except TrainedModel.DoesNotExist:
        return Response(
            {"error": "This training job does not have a saved model yet."},
            status=status.HTTP_404_NOT_FOUND,
        )

    try:
        artifact = trained_model.model_file.open("rb")
    except (FileNotFoundError, OSError, ValueError):
        return Response(
            {"error": "The saved model artifact is unavailable."},
            status=status.HTTP_404_NOT_FOUND,
        )
    safe_filename = PurePosixPath(trained_model.model_file.name).name
    if not safe_filename.endswith(".joblib"):
        safe_filename = f"trained-model-{job.pk}.joblib"
    return FileResponse(artifact, as_attachment=True, filename=safe_filename)

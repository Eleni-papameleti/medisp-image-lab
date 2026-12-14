"""URL patterns for the Machine Learning API."""

from django.urls import path

from .training_views import (
    training_job_detail_view,
    training_job_download_view,
    training_job_list_create_view,
    training_job_report_view,
)
from .views import (
    csv_import_view,
    csv_preview_view,
    dataset_detail_view,
    dataset_list_view,
)

urlpatterns = [
    path("csv/preview/", csv_preview_view, name="csv_preview"),
    path("csv/import/", csv_import_view, name="csv_import"),
    path("datasets/", dataset_list_view, name="dataset_list"),
    path("datasets/<int:dataset_id>/", dataset_detail_view, name="dataset_detail"),
    path("training-jobs/", training_job_list_create_view, name="training_job_list"),
    path(
        "training-jobs/<int:job_id>/",
        training_job_detail_view,
        name="training_job_detail",
    ),
    path(
        "training-jobs/<int:job_id>/download/",
        training_job_download_view,
        name="training_job_download",
    ),
    path(
        "training-jobs/<int:job_id>/report/",
        training_job_report_view,
        name="training_job_report",
    ),
]

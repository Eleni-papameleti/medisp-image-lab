"""URL patterns for the Machine Learning API."""

from django.urls import path

from .views import csv_import_view, csv_preview_view

urlpatterns = [
    path("csv/preview/", csv_preview_view, name="csv_preview"),
    path("csv/import/", csv_import_view, name="csv_import"),
]

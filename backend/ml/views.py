"""Authenticated API views for the Machine Learning module."""

from pathlib import Path

from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.db.models import Count
from django.shortcuts import get_object_or_404
from rest_framework import status
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from .csv_import import CSVValidationError, prepare_csv_dataset
from .models import Dataset, DatasetClass, DatasetFeature, DatasetSample, Feature

DATASET_PAGE_SIZE = 25
MAX_DATASET_PAGE_SIZE = 100


def _csv_payload(request):
    uploaded_file = request.FILES.get("file")
    return prepare_csv_dataset(
        uploaded_file,
        target_column=request.data.get("target_column"),
        identifier_column=request.data.get("identifier_column"),
    )


@api_view(["POST"])
@permission_classes([IsAuthenticated])
def csv_preview_view(request):
    """Validate a CSV and return a bounded preview without saving data."""
    try:
        dataset = _csv_payload(request)
    except CSVValidationError as error:
        return Response({"error": str(error)}, status=status.HTTP_400_BAD_REQUEST)

    return Response(
        {
            "filename": dataset["filename"],
            "file_size_bytes": dataset["file_size_bytes"],
            "sample_count": dataset["sample_count"],
            "feature_count": dataset["feature_count"],
            "feature_names": dataset["feature_names"],
            "target_column_name": dataset["target_column_name"],
            "sample_identifier_column": dataset["sample_identifier_column"],
            "classes": dataset["classes"],
            "preview_rows": dataset["preview_rows"],
            "headers": dataset["headers"],
        },
        status=status.HTTP_200_OK,
    )


@api_view(["POST"])
@permission_classes([IsAuthenticated])
def csv_import_view(request):
    """Persist a validated dataset only after explicit user confirmation."""
    if str(request.data.get("confirm_import", "")).lower() not in {
        "true",
        "1",
        "yes",
    }:
        return Response(
            {"error": "Confirm the dataset import before saving it."},
            status=status.HTTP_400_BAD_REQUEST,
        )

    try:
        dataset_data = _csv_payload(request)
    except CSVValidationError as error:
        return Response({"error": str(error)}, status=status.HTTP_400_BAD_REQUEST)

    dataset_name = str(request.data.get("dataset_name", "")).strip()
    if not dataset_name:
        dataset_name = Path(dataset_data["filename"]).stem.strip()
    if not dataset_name:
        dataset_name = "Imported dataset"
    dataset_name = dataset_name[:255]

    metadata = {
        Dataset.TARGET_COLUMN_METADATA_KEY: dataset_data["target_column_name"],
        "sample_identifier_column": dataset_data["sample_identifier_column"],
        "source_filename": dataset_data["filename"],
        "source_file_size_bytes": dataset_data["file_size_bytes"],
    }

    try:
        with transaction.atomic():
            dataset = Dataset.objects.create(
                owner=request.user,
                name=dataset_name,
                metadata=metadata,
            )

            for feature_name in dataset_data["feature_names"]:
                feature = Feature.objects.create(name=feature_name)
                DatasetFeature.objects.create(dataset=dataset, feature=feature)

            classes = {
                name: DatasetClass.objects.get_or_create(dataset=dataset, name=name)[0]
                for name in dataset_data["classes"]
            }
            for index, feature_values in enumerate(dataset_data["feature_rows"]):
                class_name = dataset_data["class_labels"][index]
                DatasetSample.objects.create(
                    dataset=dataset,
                    class_label=classes.get(class_name),
                    sample_identifier=dataset_data["sample_identifiers"][index],
                    feature_values=feature_values,
                )
    except (IntegrityError, ValidationError) as error:
        return Response(
            {
                "error": (
                    "The dataset could not be imported; no records were saved. "
                    f"{error}"
                )
            },
            status=status.HTTP_400_BAD_REQUEST,
        )

    return Response(
        {
            "detail": "Dataset imported successfully.",
            "dataset": {
                "id": dataset.pk,
                "name": dataset.name,
                "sample_count": dataset_data["sample_count"],
                "feature_count": dataset_data["feature_count"],
                "classes": dataset_data["classes"],
                "target_column_name": dataset_data["target_column_name"],
                "sample_identifier_column": dataset_data["sample_identifier_column"],
            },
        },
        status=status.HTTP_201_CREATED,
    )


def _pagination(request):
    """Read safe positive page values, keeping responses small by default."""
    try:
        page = int(request.query_params.get("page", 1))
        page_size = int(request.query_params.get("page_size", DATASET_PAGE_SIZE))
    except (TypeError, ValueError):
        return None, Response(
            {"error": "Page and page_size must be positive whole numbers."},
            status=status.HTTP_400_BAD_REQUEST,
        )

    if page < 1 or page_size < 1:
        return None, Response(
            {"error": "Page and page_size must be positive whole numbers."},
            status=status.HTTP_400_BAD_REQUEST,
        )
    return (page, min(page_size, MAX_DATASET_PAGE_SIZE)), None


def _page_slice(queryset, page, page_size):
    """Return a bounded slice and page information, including empty datasets."""
    count = queryset.count()
    page_count = max(1, (count + page_size - 1) // page_size)
    current_page = min(page, page_count)
    start = (current_page - 1) * page_size
    return queryset[start : start + page_size], {
        "count": count,
        "page": current_page,
        "page_size": page_size,
        "pages": page_count,
        "previous": current_page - 1 if current_page > 1 else None,
        "next": current_page + 1 if current_page < page_count else None,
    }


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def dataset_list_view(request):
    """List only the signed-in user's datasets and their summary metadata."""
    pagination, error_response = _pagination(request)
    if error_response:
        return error_response
    page, page_size = pagination

    datasets = (
        Dataset.objects.filter(owner=request.user)
        .annotate(
            sample_count=Count("samples", distinct=True),
            feature_count=Count("dataset_features", distinct=True),
        )
        .order_by("name", "id")
    )
    page_rows, page_info = _page_slice(datasets, page, page_size)
    return Response(
        {
            **page_info,
            "results": [
                {
                    "id": dataset.pk,
                    "name": dataset.name,
                    "description": dataset.description,
                    "created_at": dataset.created_at.isoformat(),
                    "sample_count": dataset.sample_count,
                    "feature_count": dataset.feature_count,
                    "target_column_name": dataset.target_column_name,
                }
                for dataset in page_rows
            ],
        }
    )


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def dataset_detail_view(request, dataset_id):
    """Return owner-scoped dataset metadata and position-aligned sample pages."""
    pagination, error_response = _pagination(request)
    if error_response:
        return error_response
    page, page_size = pagination

    dataset = get_object_or_404(Dataset, pk=dataset_id, owner=request.user)
    features = list(
        DatasetFeature.objects.filter(dataset=dataset)
        .select_related("feature")
        .order_by("position")
    )
    samples = DatasetSample.objects.filter(dataset=dataset).select_related(
        "class_label"
    )
    page_rows, page_info = _page_slice(samples, page, page_size)
    feature_count = len(features)

    return Response(
        {
            "id": dataset.pk,
            "name": dataset.name,
            "description": dataset.description,
            "created_at": dataset.created_at.isoformat(),
            "target_column_name": dataset.target_column_name,
            "metadata": dataset.metadata,
            "features": [
                {"name": item.feature.name, "position": item.position}
                for item in features
            ],
            "classes": list(
                dataset.classes.order_by("name").values_list("name", flat=True)
            ),
            **page_info,
            "results": [
                {
                    "id": sample.pk,
                    "sample_identifier": sample.sample_identifier,
                    "feature_values": sample.feature_values
                    + [None] * max(0, feature_count - len(sample.feature_values)),
                    "class_label": (
                        sample.class_label.name if sample.class_label_id else None
                    ),
                }
                for sample in page_rows
            ],
        }
    )

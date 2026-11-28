"""API tests for CSV preview and confirmed dataset import."""

import csv
from io import StringIO
from pathlib import Path
from unittest.mock import patch

from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import IntegrityError
from rest_framework import status
from rest_framework.test import APIClient, APITestCase

from .models import Dataset, DatasetClass, DatasetFeature, DatasetSample, Feature

CSV_CONTENT = (
    "sample_id,diagnosis,radius,texture\n" "S-1,Benign,13.1,\n" "S-2,Malignant,14,2.2\n"
)
SYNTHETIC_HISTOLOGY_CSV = (
    Path(__file__).resolve().parents[2] / "sample_data" / "histology_features.csv"
)


def upload_csv(content=CSV_CONTENT, filename="tumor-data.csv"):
    if isinstance(content, str):
        content = content.encode("utf-8")
    return SimpleUploadedFile(filename, content, content_type="text/csv")


class CSVPreviewAndImportTests(APITestCase):
    def setUp(self):
        self.owner = User.objects.create_user(
            username="csv-owner",
            password="test-password",
        )
        self.client = APIClient()
        self.client.force_authenticate(user=self.owner)

    def test_valid_preview_returns_metadata_columns_classes_and_bounded_rows(self):
        response = self.client.post(
            "/api/ml/csv/preview/",
            {"file": upload_csv()},
            format="multipart",
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["filename"], "tumor-data.csv")
        self.assertEqual(response.data["file_size_bytes"], len(CSV_CONTENT.encode()))
        self.assertEqual(response.data["sample_count"], 2)
        self.assertEqual(response.data["feature_count"], 2)
        self.assertEqual(response.data["feature_names"], ["radius", "texture"])
        self.assertEqual(response.data["target_column_name"], "diagnosis")
        self.assertEqual(response.data["sample_identifier_column"], "sample_id")
        self.assertEqual(response.data["classes"], ["Benign", "Malignant"])
        self.assertEqual(
            response.data["preview_rows"],
            [
                {
                    "sample_identifier": "S-1",
                    "feature_values": [13.1, None],
                    "class_label": "Benign",
                },
                {
                    "sample_identifier": "S-2",
                    "feature_values": [14.0, 2.2],
                    "class_label": "Malignant",
                },
            ],
        )
        self.assertFalse(Dataset.objects.exists())
        self.assertFalse(Feature.objects.exists())
        self.assertFalse(DatasetFeature.objects.exists())
        self.assertFalse(DatasetClass.objects.exists())
        self.assertFalse(DatasetSample.objects.exists())

    def test_preview_honors_selected_target_and_identifier_columns(self):
        content = "record,measure,outcome\nA,2.5,positive\nB,3.5,negative\n"

        response = self.client.post(
            "/api/ml/csv/preview/",
            {
                "file": upload_csv(content),
                "target_column": "outcome",
                "identifier_column": "record",
            },
            format="multipart",
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["target_column_name"], "outcome")
        self.assertEqual(response.data["sample_identifier_column"], "record")
        self.assertEqual(response.data["feature_names"], ["measure"])

    def test_preview_requires_authentication(self):
        unauthenticated_client = APIClient()

        response = unauthenticated_client.post(
            "/api/ml/csv/preview/",
            {"file": upload_csv()},
            format="multipart",
        )

        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_invalid_csv_files_return_clear_errors_without_saving_records(self):
        invalid_uploads = [
            (None, "Choose a CSV file"),
            (upload_csv(b"", "empty.csv"), "empty"),
            (upload_csv(b"\xff\xfe", "encoding.csv"), "UTF-8"),
            (
                upload_csv("id,target,value\n1,Benign\n", "width.csv"),
                "expected 3",
            ),
            (
                upload_csv("id,ID,target\n1,2,Benign\n", "duplicate.csv"),
                "unique",
            ),
            (
                upload_csv("id,value,target\n1,2,\n2,3,\n", "no-classes.csv"),
                "target class label",
            ),
            (
                upload_csv("id,value\n1,2\n", "missing-feature.csv"),
                "input feature",
            ),
            (upload_csv("id,target,value\n1,Benign,2\n", "data.txt"), ".csv"),
        ]

        for uploaded_file, expected_message in invalid_uploads:
            with self.subTest(filename=getattr(uploaded_file, "name", None)):
                response = self.client.post(
                    "/api/ml/csv/preview/",
                    {"file": uploaded_file} if uploaded_file else {},
                    format="multipart",
                )
                self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
                self.assertIn(expected_message, response.data["error"])

        self.assertFalse(Dataset.objects.exists())
        self.assertFalse(Feature.objects.exists())
        self.assertFalse(DatasetSample.objects.exists())

    def test_preview_limits_displayed_rows_without_changing_sample_count(self):
        rows = [f"S-{index},Benign,{index}" for index in range(12)]
        content = "sample_id,target,value\n" + "\n".join(rows) + "\n"

        response = self.client.post(
            "/api/ml/csv/preview/",
            {"file": upload_csv(content)},
            format="multipart",
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["sample_count"], 12)
        self.assertEqual(len(response.data["preview_rows"]), 10)

    def test_import_requires_explicit_confirmation(self):
        response = self.client.post(
            "/api/ml/csv/import/",
            {"file": upload_csv()},
            format="multipart",
        )

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("Confirm", response.data["error"])
        self.assertFalse(Dataset.objects.exists())

    def test_import_requires_authentication(self):
        unauthenticated_client = APIClient()

        response = unauthenticated_client.post(
            "/api/ml/csv/import/",
            {"file": upload_csv(), "confirm_import": "true"},
            format="multipart",
        )

        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)
        self.assertFalse(Dataset.objects.exists())

    def test_invalid_confirmed_import_returns_error_without_creating_records(self):
        response = self.client.post(
            "/api/ml/csv/import/",
            {
                "file": upload_csv("id,target\nS-1,\n", "bad.csv"),
                "confirm_import": "true",
            },
            format="multipart",
        )

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertFalse(Dataset.objects.exists())

    def test_confirmed_import_creates_x_y_and_identifier_records_for_owner(self):
        response = self.client.post(
            "/api/ml/csv/import/",
            {
                "file": upload_csv(),
                "confirm_import": "true",
                "dataset_name": "Tumor measurements",
            },
            format="multipart",
        )

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        dataset = Dataset.objects.get(pk=response.data["dataset"]["id"])
        self.assertEqual(dataset.name, "Tumor measurements")
        self.assertEqual(dataset.owner, self.owner)
        self.assertEqual(dataset.target_column_name, "diagnosis")
        self.assertEqual(dataset.metadata["sample_identifier_column"], "sample_id")
        self.assertEqual(
            list(
                dataset.dataset_features.order_by("position").values_list(
                    "feature__name", "position"
                )
            ),
            [("radius", 0), ("texture", 1)],
        )
        self.assertEqual(
            list(dataset.classes.values_list("name", flat=True)),
            [
                "Benign",
                "Malignant",
            ],
        )
        samples = list(dataset.samples.order_by("id"))
        self.assertEqual(
            [(sample.sample_identifier, sample.feature_values) for sample in samples],
            [("S-1", [13.1, None]), ("S-2", [14.0, 2.2])],
        )
        self.assertEqual(
            [sample.class_label.name for sample in samples],
            ["Benign", "Malignant"],
        )
        self.assertEqual(response.data["dataset"]["feature_count"], 2)

    def test_failed_import_rolls_back_all_dataset_records(self):
        with patch.object(
            DatasetSample.objects,
            "create",
            side_effect=IntegrityError("Simulated sample write failure"),
        ):
            response = self.client.post(
                "/api/ml/csv/import/",
                {"file": upload_csv(), "confirm_import": "true"},
                format="multipart",
            )

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("no records were saved", response.data["error"])
        self.assertFalse(Dataset.objects.exists())
        self.assertFalse(Feature.objects.exists())
        self.assertFalse(DatasetFeature.objects.exists())
        self.assertFalse(DatasetClass.objects.exists())
        self.assertFalse(DatasetSample.objects.exists())

    def test_synthetic_histology_file_previews_imports_and_explores(self):
        csv_bytes = SYNTHETIC_HISTOLOGY_CSV.read_bytes()
        csv_text = csv_bytes.decode("utf-8")
        source_rows = list(csv.DictReader(StringIO(csv_text)))
        feature_names = list(source_rows[0])[1:-1]

        preview_response = self.client.post(
            "/api/ml/csv/preview/",
            {
                "file": upload_csv(csv_bytes, "histology_features.csv"),
            },
            format="multipart",
        )

        self.assertEqual(preview_response.status_code, status.HTTP_200_OK)
        self.assertEqual(preview_response.data["sample_count"], 300)
        self.assertEqual(preview_response.data["feature_count"], 12)
        self.assertEqual(preview_response.data["feature_names"], feature_names)
        self.assertEqual(preview_response.data["target_column_name"], "label")
        self.assertEqual(preview_response.data["sample_identifier_column"], "image_id")
        self.assertEqual(set(preview_response.data["classes"]), {"Benign", "Malignant"})
        self.assertEqual(len(preview_response.data["classes"]), 2)
        self.assertFalse(Dataset.objects.exists())

        import_response = self.client.post(
            "/api/ml/csv/import/",
            {
                "file": upload_csv(csv_bytes, "histology_features.csv"),
                "confirm_import": "true",
                "dataset_name": "Synthetic histology features (educational only)",
            },
            format="multipart",
        )

        self.assertEqual(import_response.status_code, status.HTTP_201_CREATED)
        dataset = Dataset.objects.get(pk=import_response.data["dataset"]["id"])
        self.assertEqual(dataset.owner, self.owner)
        self.assertEqual(dataset.target_column_name, "label")
        self.assertEqual(dataset.metadata["sample_identifier_column"], "image_id")
        self.assertEqual(dataset.samples.count(), 300)
        self.assertEqual(dataset.classes.count(), 2)
        self.assertEqual(
            set(dataset.classes.values_list("name", flat=True)),
            {"Benign", "Malignant"},
        )
        self.assertEqual(
            list(
                dataset.dataset_features.order_by("position").values_list(
                    "feature__name", "position"
                )
            ),
            [(name, index) for index, name in enumerate(feature_names)],
        )
        samples = list(dataset.samples.select_related("class_label").order_by("id"))
        self.assertEqual(len({sample.sample_identifier for sample in samples}), 300)
        self.assertEqual(
            sum(value is None for sample in samples for value in sample.feature_values),
            72,
        )
        self.assertTrue(
            all(
                len(sample.feature_values) == 12
                and sample.class_label.name in {"Benign", "Malignant"}
                for sample in samples
            )
        )

        list_response = self.client.get("/api/ml/datasets/")
        detail_response = self.client.get(
            f"/api/ml/datasets/{dataset.pk}/?page=1&page_size=100"
        )
        self.assertEqual(list_response.status_code, status.HTTP_200_OK)
        self.assertEqual(list_response.data["results"][0]["sample_count"], 300)
        self.assertEqual(list_response.data["results"][0]["feature_count"], 12)
        self.assertEqual(detail_response.status_code, status.HTTP_200_OK)
        self.assertEqual(
            [feature["name"] for feature in detail_response.data["features"]],
            feature_names,
        )
        self.assertEqual(detail_response.data["count"], 300)
        self.assertEqual(len(detail_response.data["results"]), 100)
        self.assertEqual(
            detail_response.data["results"][0]["feature_values"],
            samples[0].feature_values,
        )
        self.assertEqual(
            detail_response.data["results"][0]["class_label"],
            samples[0].class_label.name,
        )

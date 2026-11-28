"""API tests for the owner-scoped Dataset Explorer."""

from django.contrib.auth import get_user_model
from rest_framework import status
from rest_framework.test import APIClient, APITestCase

from .models import Dataset, DatasetClass, DatasetFeature, DatasetSample, Feature

User = get_user_model()


class DatasetExplorerTests(APITestCase):
    def setUp(self):
        self.owner = User.objects.create_user(username="explorer-owner")
        self.other_owner = User.objects.create_user(username="explorer-other")
        self.client = APIClient()
        self.client.force_authenticate(user=self.owner)

    def make_dataset(self, owner, name, sample_count=0):
        dataset = Dataset.objects.create(
            owner=owner,
            name=name,
            metadata={"target_column_name": "diagnosis"},
        )
        first_feature = Feature.objects.create(name="texture")
        second_feature = Feature.objects.create(name="radius")
        DatasetFeature.objects.create(dataset=dataset, feature=first_feature)
        DatasetFeature.objects.create(dataset=dataset, feature=second_feature)
        benign = DatasetClass.objects.create(dataset=dataset, name="Benign")
        malignant = DatasetClass.objects.create(dataset=dataset, name="Malignant")
        for index in range(sample_count):
            DatasetSample.objects.create(
                dataset=dataset,
                sample_identifier=f"S-{index + 1}",
                class_label=benign if index % 2 == 0 else malignant,
                feature_values=[None if index == 0 else 2.5, 13.1 + index],
            )
        return dataset

    def test_list_contains_only_owner_datasets_with_metadata(self):
        owned = self.make_dataset(self.owner, "My dataset", sample_count=2)
        self.make_dataset(self.other_owner, "Private dataset", sample_count=1)

        response = self.client.get("/api/ml/datasets/")

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["count"], 1)
        self.assertEqual(len(response.data["results"]), 1)
        self.assertEqual(
            response.data["results"][0],
            {
                "id": owned.pk,
                "name": "My dataset",
                "description": "",
                "created_at": owned.created_at.isoformat(),
                "sample_count": 2,
                "feature_count": 2,
                "target_column_name": "diagnosis",
            },
        )

    def test_detail_returns_features_by_position_and_paginated_samples(self):
        dataset = self.make_dataset(self.owner, "Measurements", sample_count=3)

        response = self.client.get(f"/api/ml/datasets/{dataset.pk}/?page=2&page_size=1")

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(
            response.data["features"],
            [
                {"name": "texture", "position": 0},
                {"name": "radius", "position": 1},
            ],
        )
        self.assertEqual(response.data["count"], 3)
        self.assertEqual(response.data["page"], 2)
        self.assertEqual(response.data["pages"], 3)
        self.assertEqual(response.data["previous"], 1)
        self.assertEqual(response.data["next"], 3)
        self.assertEqual(
            response.data["results"],
            [
                {
                    "id": DatasetSample.objects.filter(dataset=dataset)
                    .order_by("id")[1]
                    .pk,
                    "sample_identifier": "S-2",
                    "feature_values": [2.5, 14.1],
                    "class_label": "Malignant",
                }
            ],
        )

    def test_detail_keeps_missing_values_and_class_labels_separate(self):
        dataset = self.make_dataset(self.owner, "Missing values", sample_count=1)

        response = self.client.get(f"/api/ml/datasets/{dataset.pk}/")

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["results"][0]["feature_values"], [None, 13.1])
        self.assertEqual(response.data["results"][0]["class_label"], "Benign")
        self.assertNotIn("class_label", response.data["features"][0])

    def test_empty_dataset_has_usable_empty_page(self):
        dataset = self.make_dataset(self.owner, "Empty dataset")

        response = self.client.get(f"/api/ml/datasets/{dataset.pk}/")

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["count"], 0)
        self.assertEqual(response.data["pages"], 1)
        self.assertEqual(response.data["results"], [])

    def test_other_owner_dataset_detail_is_not_disclosed(self):
        private_dataset = self.make_dataset(self.other_owner, "Private data", 1)

        response = self.client.get(f"/api/ml/datasets/{private_dataset.pk}/")

        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)
        self.assertNotIn("Private data", str(response.data))

    def test_explorer_endpoints_require_authentication(self):
        dataset = self.make_dataset(self.owner, "Private data", 1)
        anonymous_client = APIClient()

        list_response = anonymous_client.get("/api/ml/datasets/")
        detail_response = anonymous_client.get(f"/api/ml/datasets/{dataset.pk}/")

        self.assertEqual(list_response.status_code, status.HTTP_401_UNAUTHORIZED)
        self.assertEqual(detail_response.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_invalid_pagination_is_rejected(self):
        response = self.client.get("/api/ml/datasets/?page=zero")

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("positive whole numbers", response.data["error"])

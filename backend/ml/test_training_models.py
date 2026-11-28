"""Tests for persistent training jobs and trained model artifacts."""

import tempfile

from django.contrib.auth import get_user_model
from django.core.files.base import ContentFile
from django.db import IntegrityError, transaction
from django.test import TestCase, override_settings

from .models import Dataset, TrainingJob, TrainedModel

User = get_user_model()


class TrainingModelTests(TestCase):
    def setUp(self):
        self.owner = User.objects.create_user(username="training-owner")
        self.other_owner = User.objects.create_user(username="other-training-owner")
        self.dataset = Dataset.objects.create(owner=self.owner, name="Histology data")

    def test_training_job_defaults_and_owner_scope_follow_dataset(self):
        job = TrainingJob.objects.create(dataset=self.dataset)

        self.assertEqual(job.algorithm, "random_forest")
        self.assertEqual(job.status, TrainingJob.Status.PENDING)
        self.assertEqual(job.hyperparameters, {})
        self.assertEqual(job.metrics, {})
        self.assertEqual(job.owner, self.owner)
        self.assertNotEqual(job.owner, self.other_owner)
        self.assertIsNone(job.started_at)
        self.assertIsNone(job.completed_at)

    def test_status_choices_are_explicit(self):
        self.assertEqual(
            {value for value, _label in TrainingJob.Status.choices},
            {"PENDING", "RUNNING", "COMPLETED", "FAILED"},
        )

    def test_trained_model_is_one_to_one_with_job(self):
        job = TrainingJob.objects.create(dataset=self.dataset)
        TrainedModel.objects.create(job=job, name="Random Forest v1")

        with self.assertRaises(IntegrityError), transaction.atomic():
            TrainedModel.objects.create(job=job, name="Duplicate")

    def test_filefield_uses_storage_and_metadata_keeps_ordered_schema(self):
        with tempfile.TemporaryDirectory() as media_root:
            with override_settings(MEDIA_ROOT=media_root):
                job = TrainingJob.objects.create(
                    dataset=self.dataset,
                    status=TrainingJob.Status.COMPLETED,
                    metrics={"accuracy": 0.9},
                )
                model = TrainedModel.objects.create(
                    job=job,
                    name="Random Forest baseline",
                    metadata={
                        "feature_schema": [
                            {"name": "area", "position": 0},
                            {"name": "texture", "position": 1},
                        ],
                        "classes": ["Benign", "Malignant"],
                    },
                )
                model.model_file.save(
                    "classifier.joblib",
                    ContentFile(b"educational model bytes"),
                )
                model.refresh_from_db()

                self.assertTrue(model.model_file.storage.exists(model.model_file.name))
                with model.model_file.open("rb") as artifact:
                    self.assertEqual(artifact.read(), b"educational model bytes")
                self.assertTrue(model.model_file.name.endswith(".joblib"))
                self.assertEqual(
                    [item["name"] for item in model.metadata["feature_schema"]],
                    ["area", "texture"],
                )
                self.assertEqual(model.owner, self.owner)

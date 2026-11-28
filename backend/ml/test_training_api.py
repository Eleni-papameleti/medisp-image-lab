"""API and task tests for asynchronous classification training."""

import sys
import tempfile
from io import BytesIO
from types import ModuleType, SimpleNamespace
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.files.base import ContentFile
from django.test import TestCase, override_settings
from rest_framework import status
from rest_framework.test import APIClient

from .models import (
    Dataset,
    DatasetClass,
    DatasetFeature,
    DatasetSample,
    Feature,
    TrainedModel,
    TrainingJob,
)
from .training_options import TrainingValidationError

User = get_user_model()


class TrainingApiTests(TestCase):
    def setUp(self):
        self.owner = User.objects.create_user(username="training-api-owner")
        self.other_owner = User.objects.create_user(username="training-api-other")
        self.dataset = Dataset.objects.create(owner=self.owner, name="Owner dataset")
        self.other_dataset = Dataset.objects.create(
            owner=self.other_owner, name="Private dataset"
        )
        self.client = APIClient()
        self.client.force_authenticate(user=self.owner)

    @patch("ml.training_views.train_classification_job.delay")
    def test_create_returns_job_id_without_waiting_for_training(self, delay):
        delay.return_value = SimpleNamespace(id="celery-task-123")

        response = self.client.post(
            "/api/ml/training-jobs/",
            {"dataset_id": self.dataset.pk, "algorithm": "random_forest"},
            format="json",
        )

        job = TrainingJob.objects.get(dataset=self.dataset)
        self.assertEqual(response.status_code, status.HTTP_202_ACCEPTED)
        self.assertEqual(response.data["id"], job.pk)
        self.assertEqual(response.data["status"], TrainingJob.Status.PENDING)
        self.assertEqual(job.celery_task_id, "celery-task-123")
        self.assertEqual(job.hyperparameters["n_estimators"], 100)
        delay.assert_called_once_with(job.pk)

    def test_create_rejects_another_users_dataset(self):
        response = self.client.post(
            "/api/ml/training-jobs/",
            {"dataset_id": self.other_dataset.pk},
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)
        self.assertFalse(TrainingJob.objects.exists())

    def test_create_rejects_unsupported_algorithm_and_parameters(self):
        unsupported_algorithm = self.client.post(
            "/api/ml/training-jobs/",
            {"dataset_id": self.dataset.pk, "algorithm": "svm"},
            format="json",
        )
        unsupported_parameter = self.client.post(
            "/api/ml/training-jobs/",
            {
                "dataset_id": self.dataset.pk,
                "hyperparameters": {"random_state": 17},
            },
            format="json",
        )

        self.assertEqual(unsupported_algorithm.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(unsupported_parameter.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertFalse(TrainingJob.objects.exists())

    @patch("ml.training_views.train_classification_job.delay")
    def test_broker_failure_marks_the_job_failed(self, delay):
        delay.side_effect = ConnectionError("redis unavailable")

        response = self.client.post(
            "/api/ml/training-jobs/",
            {"dataset_id": self.dataset.pk},
            format="json",
        )

        job = TrainingJob.objects.get(dataset=self.dataset)
        self.assertEqual(response.status_code, status.HTTP_503_SERVICE_UNAVAILABLE)
        self.assertEqual(job.status, TrainingJob.Status.FAILED)
        self.assertIn("worker service is unavailable", job.error_message)
        self.assertIsNotNone(job.completed_at)

    def test_job_list_and_detail_are_owner_scoped(self):
        own_job = TrainingJob.objects.create(dataset=self.dataset)
        private_job = TrainingJob.objects.create(dataset=self.other_dataset)

        response = self.client.get("/api/ml/training-jobs/")
        private_detail = self.client.get(f"/api/ml/training-jobs/{private_job.pk}/")

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["count"], 1)
        self.assertEqual(response.data["results"][0]["id"], own_job.pk)
        self.assertEqual(private_detail.status_code, status.HTTP_404_NOT_FOUND)
        self.assertNotIn("Private dataset", str(private_detail.data))

    def test_status_returns_metrics_and_model_metadata(self):
        job = TrainingJob.objects.create(
            dataset=self.dataset,
            status=TrainingJob.Status.COMPLETED,
            metrics={"accuracy": 0.75, "f1_score": 0.7},
        )
        model = TrainedModel.objects.create(
            job=job,
            name="Owner model",
            metadata={"feature_schema": [{"name": "area", "position": 0}]},
        )

        response = self.client.get(f"/api/ml/training-jobs/{job.pk}/")

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["metrics"]["accuracy"], 0.75)
        self.assertEqual(response.data["trained_model"]["id"], model.pk)
        self.assertEqual(
            response.data["trained_model"]["download_url"],
            f"/api/ml/training-jobs/{job.pk}/download/",
        )

    def test_endpoints_require_authentication(self):
        job = TrainingJob.objects.create(dataset=self.dataset)
        anonymous = APIClient()

        create_response = anonymous.post(
            "/api/ml/training-jobs/", {"dataset_id": self.dataset.pk}, format="json"
        )
        list_response = anonymous.get("/api/ml/training-jobs/")
        detail_response = anonymous.get(f"/api/ml/training-jobs/{job.pk}/")
        download_response = anonymous.get(f"/api/ml/training-jobs/{job.pk}/download/")

        self.assertEqual(create_response.status_code, status.HTTP_401_UNAUTHORIZED)
        self.assertEqual(list_response.status_code, status.HTTP_401_UNAUTHORIZED)
        self.assertEqual(detail_response.status_code, status.HTTP_401_UNAUTHORIZED)
        self.assertEqual(download_response.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_missing_job_artifact_returns_not_found(self):
        job = TrainingJob.objects.create(dataset=self.dataset)

        response = self.client.get(f"/api/ml/training-jobs/{job.pk}/download/")

        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)

    def test_cross_owner_download_returns_not_found(self):
        job = TrainingJob.objects.create(dataset=self.other_dataset)

        response = self.client.get(f"/api/ml/training-jobs/{job.pk}/download/")

        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)

    def test_download_streams_only_the_owned_storage_artifact(self):
        with tempfile.TemporaryDirectory() as media_root:
            with override_settings(MEDIA_ROOT=media_root):
                job = TrainingJob.objects.create(
                    dataset=self.dataset,
                    status=TrainingJob.Status.COMPLETED,
                )
                model = TrainedModel.objects.create(job=job, name="Stored model")
                model.model_file.save(
                    "stored-model.joblib", ContentFile(b"serialized bytes")
                )

                response = self.client.get(f"/api/ml/training-jobs/{job.pk}/download/")

                self.assertEqual(response.status_code, status.HTTP_200_OK)
                self.assertEqual(
                    b"".join(response.streaming_content), b"serialized bytes"
                )
                self.assertIn("attachment", response["Content-Disposition"])


class TrainingTaskTests(TestCase):
    def setUp(self):
        self.owner = User.objects.create_user(username="training-task-owner")
        self.dataset = Dataset.objects.create(owner=self.owner, name="Task dataset")
        DatasetFeature.objects.create(
            dataset=self.dataset,
            feature=Feature.objects.create(name="area"),
        )
        self.label = DatasetClass.objects.create(dataset=self.dataset, name="Positive")
        self.job = TrainingJob.objects.create(dataset=self.dataset)

    def fake_training_module(self, outcome):
        module = ModuleType("ml.training")
        if isinstance(outcome, Exception):

            def fit_random_forest(*_args, **_kwargs):
                raise outcome

        else:

            def fit_random_forest(*_args, **_kwargs):
                return (
                    object(),
                    {"accuracy": 0.8, "f1_score": 0.75},
                    {"n_estimators": 25},
                    {
                        "feature_schema": [
                            {"name": "area", "position": 0, "type": "numeric"}
                        ],
                        "class_names": ["Positive"],
                    },
                )

        module.fit_random_forest = fit_random_forest
        return module

    def fake_joblib_module(self, fail=False):
        module = ModuleType("joblib")
        if fail:
            module.dump = lambda *_args, **_kwargs: (_ for _ in ()).throw(
                OSError("storage serialization failed")
            )
        else:
            module.dump = lambda _pipeline, buffer, compress=0: buffer.write(
                b"fitted pipeline"
            )
        return module

    def test_worker_task_saves_pipeline_and_completes_job(self):
        with tempfile.TemporaryDirectory() as media_root:
            with override_settings(MEDIA_ROOT=media_root):
                fake_modules = {
                    "ml.training": self.fake_training_module(None),
                    "joblib": self.fake_joblib_module(),
                }
                with patch.dict(sys.modules, fake_modules):
                    from .tasks import train_classification_job

                    result = train_classification_job(self.job.pk)

                self.job.refresh_from_db()
                model = self.job.trained_model
                self.assertEqual(result["status"], TrainingJob.Status.COMPLETED)
                self.assertEqual(self.job.status, TrainingJob.Status.COMPLETED)
                self.assertEqual(self.job.hyperparameters["n_estimators"], 25)
                self.assertEqual(self.job.metrics["accuracy"], 0.8)
                self.assertTrue(model.model_file.storage.exists(model.model_file.name))
                with model.model_file.open("rb") as artifact:
                    self.assertEqual(artifact.read(), b"fitted pipeline")

    def test_worker_validation_failure_is_persisted(self):
        fake_modules = {
            "ml.training": self.fake_training_module(
                TrainingValidationError("dataset is not trainable")
            ),
            "joblib": self.fake_joblib_module(),
        }
        with patch.dict(sys.modules, fake_modules):
            from .tasks import train_classification_job

            result = train_classification_job(self.job.pk)

        self.job.refresh_from_db()
        self.assertEqual(result["status"], TrainingJob.Status.FAILED)
        self.assertEqual(self.job.status, TrainingJob.Status.FAILED)
        self.assertEqual(self.job.error_message, "dataset is not trainable")
        self.assertEqual(self.job.metrics, {})

    def test_worker_serialization_failure_does_not_report_success(self):
        fake_modules = {
            "ml.training": self.fake_training_module(None),
            "joblib": self.fake_joblib_module(fail=True),
        }
        with patch.dict(sys.modules, fake_modules):
            from .tasks import train_classification_job

            result = train_classification_job(self.job.pk)

        self.job.refresh_from_db()
        self.assertEqual(result["status"], TrainingJob.Status.FAILED)
        self.assertEqual(self.job.status, TrainingJob.Status.FAILED)
        self.assertIn("failed unexpectedly", self.job.error_message)

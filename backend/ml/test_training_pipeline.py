"""Tests for dataset reconstruction and the scikit-learn training pipeline."""

from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import TestCase

from .models import Dataset, DatasetClass, DatasetFeature, DatasetSample, Feature
from .training import (
    TrainingValidationError,
    fit_random_forest,
    normalize_hyperparameters,
)

User = get_user_model()


class TrainingPipelineTests(TestCase):
    def setUp(self):
        self.owner = User.objects.create_user(username="pipeline-owner")
        self.dataset = Dataset.objects.create(owner=self.owner, name="Pipeline data")
        for name in ("area", "texture"):
            DatasetFeature.objects.create(
                dataset=self.dataset,
                feature=Feature.objects.create(name=name),
            )
        self.benign = DatasetClass.objects.create(dataset=self.dataset, name="Benign")
        self.malignant = DatasetClass.objects.create(
            dataset=self.dataset, name="Malignant"
        )

    def add_samples(self, values, labels):
        classes = {"Benign": self.benign, "Malignant": self.malignant}
        for row, label in zip(values, labels, strict=True):
            DatasetSample.objects.create(
                dataset=self.dataset,
                class_label=classes.get(label),
                feature_values=row,
            )

    def test_missing_values_are_imputed_from_training_partition_only(self):
        values = [
            [1.0, 5.0],
            [3.0, 6.0],
            [None, 7.0],
            [5.0, 8.0],
            [1000.0, 9.0],
            [2000.0, 10.0],
            [3000.0, 11.0],
            [4000.0, 12.0],
        ]
        labels = [
            "Benign",
            "Malignant",
            "Benign",
            "Malignant",
            "Benign",
            "Malignant",
            "Benign",
            "Malignant",
        ]
        self.add_samples(values, labels)

        def training_only_split(matrix, targets, **kwargs):
            self.assertEqual(kwargs["random_state"], 42)
            self.assertEqual(kwargs["stratify"], labels)
            return matrix[:4], matrix[4:], targets[:4], targets[4:]

        with patch("ml.training.train_test_split", side_effect=training_only_split):
            pipeline, metrics, _params, metadata = fit_random_forest(self.dataset)

        self.assertEqual(pipeline.named_steps["imputer"].statistics_[0], 3.0)
        self.assertEqual(metrics["averaging"], "binary")
        self.assertEqual(metrics["positive_class"], "Malignant")
        self.assertEqual(metrics["training_sample_count"], 4)
        self.assertEqual(metrics["test_sample_count"], 4)
        self.assertEqual(
            [item["name"] for item in metadata["feature_schema"]],
            ["area", "texture"],
        )

    def test_unlabeled_samples_are_excluded_from_supervised_training(self):
        values = [[float(index), float(index * 2)] for index in range(12)]
        labels = [
            "Benign",
            "Malignant",
            "Benign",
            "Malignant",
            "Benign",
            "Malignant",
            "Benign",
            "Malignant",
            "Benign",
            "Malignant",
            "Benign",
            "Malignant",
        ]
        self.add_samples(values, labels)
        DatasetSample.objects.create(dataset=self.dataset, feature_values=[20, 40])

        _pipeline, metrics, _params, _metadata = fit_random_forest(self.dataset)

        self.assertEqual(
            sum(metrics["class_counts"].values()),
            metrics["training_sample_count"] + metrics["test_sample_count"],
        )
        self.assertEqual(metrics["class_counts"], {"Benign": 6, "Malignant": 6})

    def test_dataset_feature_order_is_preserved_in_schema(self):
        values = [[float(i), float(i + 1)] for i in range(12)]
        labels = ["Benign", "Malignant"] * 6
        self.add_samples(values, labels)

        _pipeline, _metrics, _params, metadata = fit_random_forest(self.dataset)

        self.assertEqual(
            metadata["feature_schema"],
            [
                {"name": "area", "position": 0, "type": "numeric"},
                {"name": "texture", "position": 1, "type": "numeric"},
            ],
        )

    def test_categorical_values_return_a_clear_validation_error(self):
        self.add_samples(
            [["small", 1.0], ["large", 2.0]],
            ["Benign", "Malignant"],
        )

        with self.assertRaisesMessage(
            TrainingValidationError, "Day 6 supports numeric input features only"
        ):
            fit_random_forest(self.dataset)

    def test_too_few_samples_for_stratified_evaluation_are_rejected(self):
        self.add_samples(
            [[1.0, 1.0], [2.0, 2.0], [3.0, 3.0], [4.0, 4.0]],
            ["Benign", "Malignant", "Benign", "Malignant"],
        )

        with self.assertRaisesMessage(
            TrainingValidationError, "meaningful stratified train/test evaluation"
        ):
            fit_random_forest(self.dataset)

    def test_random_forest_hyperparameters_are_allowlisted_and_bounded(self):
        self.assertEqual(
            normalize_hyperparameters({"n_estimators": 25})["n_estimators"],
            25,
        )
        with self.assertRaisesMessage(TrainingValidationError, "Unsupported"):
            normalize_hyperparameters({"random_state": 5})
        with self.assertRaisesMessage(TrainingValidationError, "between 10 and 500"):
            normalize_hyperparameters({"n_estimators": 501})

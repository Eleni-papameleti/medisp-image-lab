"""Reproducible Random Forest training for imported numeric datasets."""

import math
from collections import Counter
from numbers import Real

from sklearn.ensemble import RandomForestClassifier
from sklearn.impute import SimpleImputer
from sklearn.metrics import (
    accuracy_score,
    confusion_matrix,
    precision_recall_fscore_support,
)
from sklearn.model_selection import train_test_split
from sklearn.pipeline import Pipeline

from .models import DatasetFeature, DatasetSample
from .training_options import TrainingValidationError, normalize_hyperparameters

RANDOM_STATE = 42
TEST_SIZE = 0.25


def _dataset_matrix(dataset):
    """Reconstruct ordered numeric X and labeled y, excluding unlabeled rows."""
    features = list(
        DatasetFeature.objects.filter(dataset=dataset)
        .select_related("feature")
        .order_by("position")
    )
    if not features:
        raise TrainingValidationError("This dataset has no input features to train on.")
    if [feature.position for feature in features] != list(range(len(features))):
        raise TrainingValidationError("The dataset feature positions are incomplete.")

    samples = (
        DatasetSample.objects.filter(dataset=dataset)
        .select_related("class_label")
        .order_by("id")
    )
    matrix = []
    labels = []
    for sample in samples:
        if sample.class_label_id is None:
            continue
        values = sample.feature_values
        if not isinstance(values, list) or len(values) > len(features):
            raise TrainingValidationError(
                "A sample's input values do not match the dataset feature schema."
            )
        values = values + [None] * (len(features) - len(values))
        row = []
        for feature, value in zip(features, values, strict=True):
            if value is None:
                row.append(float("nan"))
            elif isinstance(value, bool) or not isinstance(value, Real):
                raise TrainingValidationError(
                    f"Feature '{feature.feature.name}' contains a non-numeric value. "
                    "Day 6 supports numeric input features only."
                )
            elif not math.isfinite(value):
                raise TrainingValidationError(
                    f"Feature '{feature.feature.name}' contains a non-finite value."
                )
            else:
                row.append(float(value))
        matrix.append(row)
        labels.append(sample.class_label.name)

    if not matrix:
        raise TrainingValidationError(
            "This dataset has no labeled samples to train on."
        )

    feature_schema = [
        {"name": item.feature.name, "position": item.position, "type": "numeric"}
        for item in features
    ]
    return matrix, labels, feature_schema


def fit_random_forest(dataset, hyperparameters=None):
    """Fit and evaluate one reproducible Random Forest pipeline.

    Returns the fitted estimator, metrics, effective hyperparameters, and artifact
    metadata. Invalid datasets raise ``TrainingValidationError`` with a safe message.
    """
    params = normalize_hyperparameters(
        hyperparameters if hyperparameters is not None else {}
    )
    matrix, labels, feature_schema = _dataset_matrix(dataset)
    class_counts = Counter(labels)
    classes = sorted(class_counts)
    if len(classes) < 2:
        raise TrainingValidationError(
            "Classification training needs at least two labeled classes."
        )

    test_count = math.ceil(len(labels) * TEST_SIZE)
    train_count = len(labels) - test_count
    if (
        min(class_counts.values()) < 2
        or test_count < len(classes)
        or train_count < len(classes)
    ):
        raise TrainingValidationError(
            "There are too few labeled samples per class for a meaningful "
            "stratified train/test evaluation. Add samples to each class and retry."
        )

    try:
        x_train, x_test, y_train, y_test = train_test_split(
            matrix,
            labels,
            test_size=TEST_SIZE,
            random_state=RANDOM_STATE,
            stratify=labels,
        )
    except ValueError as error:
        raise TrainingValidationError(
            "This dataset cannot be split into stratified training and test samples."
        ) from error

    pipeline = Pipeline(
        steps=[
            ("imputer", SimpleImputer(strategy="median", keep_empty_features=True)),
            (
                "classifier",
                RandomForestClassifier(
                    **params,
                    random_state=RANDOM_STATE,
                    n_jobs=1,
                ),
            ),
        ]
    )
    pipeline.fit(x_train, y_train)
    predictions = pipeline.predict(x_test)

    binary = len(classes) == 2
    positive_class = classes[-1] if binary else None
    precision, recall, f1_score, _support = precision_recall_fscore_support(
        y_test,
        predictions,
        labels=classes,
        average="binary" if binary else "macro",
        pos_label=positive_class if binary else 1,
        zero_division=0,
    )
    metrics = {
        "accuracy": float(accuracy_score(y_test, predictions)),
        "precision": float(precision),
        "recall": float(recall),
        "f1_score": float(f1_score),
        "averaging": "binary" if binary else "macro",
        "positive_class": positive_class,
        "confusion_matrix": confusion_matrix(
            y_test, predictions, labels=classes
        ).tolist(),
        "class_names": classes,
        "class_counts": dict(sorted(class_counts.items())),
        "training_sample_count": len(y_train),
        "test_sample_count": len(y_test),
    }
    metadata = {
        "feature_schema": feature_schema,
        "class_names": classes,
        "positive_class": positive_class,
        "random_state": RANDOM_STATE,
        "test_size": TEST_SIZE,
        "metric_averaging": metrics["averaging"],
    }
    return pipeline, metrics, params, metadata

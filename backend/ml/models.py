"""Models for the Machine Learning module."""

import json
import uuid

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models, transaction
from django.db.models import Max


class CompactJSONEncoder(json.JSONEncoder):
    """Encode sample arrays without whitespace in their stored JSON form."""

    def __init__(self, *args, **kwargs):
        kwargs["separators"] = (",", ":")
        super().__init__(*args, **kwargs)


class Dataset(models.Model):
    """A user's dataset and optional metadata for future lessons."""

    TARGET_COLUMN_METADATA_KEY = "target_column_name"

    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="datasets",
    )
    name = models.CharField(max_length=255)
    description = models.TextField(blank=True)
    metadata = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("name", "id")

    @property
    def target_column_name(self):
        if isinstance(self.metadata, dict):
            return self.metadata.get(self.TARGET_COLUMN_METADATA_KEY)
        return None

    def save(self, *args, **kwargs):
        if self.pk and self.target_column_name:
            target_is_input = DatasetFeature.objects.filter(
                dataset_id=self.pk,
                feature__name=self.target_column_name,
            ).exists()
            if target_is_input:
                raise ValidationError(
                    {
                        "metadata": (
                            "The target column cannot be one of the input features."
                        )
                    }
                )
        super().save(*args, **kwargs)

    def __str__(self):
        return self.name


class DatasetClass(models.Model):
    """A classification label whose name is scoped to one dataset."""

    dataset = models.ForeignKey(
        Dataset,
        on_delete=models.CASCADE,
        related_name="classes",
    )
    name = models.CharField(max_length=255)

    class Meta:
        ordering = ("name", "id")
        constraints = [
            models.UniqueConstraint(
                fields=("dataset", "name"), name="ml_dsclass_name_uniq"
            )
        ]

    def __str__(self):
        return f"{self.dataset}: {self.name}"


class Feature(models.Model):
    """A reusable feature definition; ordering belongs to each dataset."""

    name = models.CharField(max_length=255)
    description = models.TextField(blank=True)
    metadata = models.JSONField(default=dict, blank=True)

    class Meta:
        ordering = ("name", "id")

    def __str__(self):
        return self.name


class DatasetFeature(models.Model):
    """Assign a feature to a dataset at an append-only position."""

    dataset = models.ForeignKey(
        Dataset,
        on_delete=models.CASCADE,
        related_name="dataset_features",
    )
    feature = models.ForeignKey(
        Feature,
        on_delete=models.PROTECT,
        related_name="dataset_assignments",
    )
    position = models.PositiveIntegerField()
    metadata = models.JSONField(default=dict, blank=True)

    class Meta:
        ordering = ("position",)
        constraints = [
            models.UniqueConstraint(
                fields=("dataset", "position"), name="ml_dsfeat_pos_uniq"
            ),
            models.UniqueConstraint(
                fields=("dataset", "feature"), name="ml_dsfeat_feature_uniq"
            ),
        ]

    def save(self, *args, **kwargs):
        is_new = self._state.adding
        if is_new:
            target_column_name = self.dataset.target_column_name
            feature_name = (
                Feature.objects.filter(pk=self.feature_id)
                .values_list("name", flat=True)
                .first()
            )
            if target_column_name and feature_name == target_column_name:
                raise ValidationError(
                    {
                        "feature": (
                            "The dataset target column cannot be added "
                            "as an input feature."
                        )
                    }
                )

            last_position = DatasetFeature.objects.filter(
                dataset_id=self.dataset_id
            ).aggregate(value=Max("position"))["value"]
            next_position = 0 if last_position is None else last_position + 1
            if self.position is None:
                self.position = next_position
            elif self.position != next_position:
                raise ValidationError(
                    {"position": "Features must be appended to the dataset order."}
                )
        else:
            existing = DatasetFeature.objects.only(
                "position", "dataset_id", "feature_id"
            ).get(pk=self.pk)
            if self.position != existing.position:
                raise ValidationError(
                    {"position": "A dataset feature position cannot be changed."}
                )
            if (
                self.dataset_id != existing.dataset_id
                or self.feature_id != existing.feature_id
            ):
                raise ValidationError(
                    "A dataset feature assignment cannot be moved or replaced."
                )

        with transaction.atomic():
            super().save(*args, **kwargs)
            if is_new:
                # A newly appended feature is missing from older samples. Add an
                # explicit JSON null so their arrays stay aligned with positions.
                for sample in DatasetSample.objects.filter(dataset_id=self.dataset_id):
                    sample.feature_values.append(None)
                    sample.save(update_fields=("feature_values",))

    def __str__(self):
        return f"{self.dataset}: {self.feature} ({self.position})"


class DatasetSample(models.Model):
    """One dataset row stored as a compact, position-aligned JSON array."""

    dataset = models.ForeignKey(
        Dataset,
        on_delete=models.CASCADE,
        related_name="samples",
    )
    class_label = models.ForeignKey(
        DatasetClass,
        on_delete=models.PROTECT,
        related_name="samples",
        null=True,
        blank=True,
    )
    sample_identifier = models.CharField(max_length=255, blank=True)
    feature_values = models.JSONField(default=list, encoder=CompactJSONEncoder)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("id",)

    def save(self, *args, **kwargs):
        if self.class_label_id is not None:
            class_dataset_id = (
                DatasetClass.objects.filter(pk=self.class_label_id)
                .values_list("dataset_id", flat=True)
                .first()
            )
            if class_dataset_id != self.dataset_id:
                raise ValidationError(
                    {"class_label": "The class must belong to the sample's dataset."}
                )

        if not isinstance(self.feature_values, list):
            raise ValidationError(
                {"feature_values": "Sample values must be a JSON array."}
            )

        feature_count = DatasetFeature.objects.filter(
            dataset_id=self.dataset_id
        ).count()
        if len(self.feature_values) > feature_count:
            raise ValidationError(
                {
                    "feature_values": (
                        "A sample cannot contain more values than "
                        "its dataset has features."
                    )
                }
            )
        if len(self.feature_values) < feature_count:
            self.feature_values.extend(
                [None] * (feature_count - len(self.feature_values))
            )

        super().save(*args, **kwargs)

    def __str__(self):
        return f"Sample {self.pk} from {self.dataset}"


def trained_model_upload_path(instance, filename):
    """Return a unique storage path without including user-controlled names."""
    return (
        f"trained_models/dataset_{instance.job.dataset_id}/"
        f"job_{instance.job_id}/{uuid.uuid4().hex}.joblib"
    )


class TrainingJob(models.Model):
    """A persisted request to train a classifier for a dataset."""

    class Status(models.TextChoices):
        PENDING = "PENDING", "Pending"
        RUNNING = "RUNNING", "Running"
        COMPLETED = "COMPLETED", "Completed"
        FAILED = "FAILED", "Failed"

    dataset = models.ForeignKey(
        Dataset,
        on_delete=models.CASCADE,
        related_name="training_jobs",
    )
    algorithm = models.CharField(max_length=64, default="random_forest")
    hyperparameters = models.JSONField(default=dict, blank=True)
    status = models.CharField(
        max_length=16,
        choices=Status.choices,
        default=Status.PENDING,
        db_index=True,
    )
    celery_task_id = models.CharField(max_length=255, blank=True)
    metrics = models.JSONField(default=dict, blank=True)
    error_message = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    started_at = models.DateTimeField(null=True, blank=True)
    completed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ("-created_at", "-id")
        indexes = [
            models.Index(fields=("dataset", "status"), name="ml_train_ds_status_idx"),
        ]

    @property
    def owner(self):
        """Resolve ownership from the associated dataset, the source of truth."""
        return self.dataset.owner

    def __str__(self):
        return f"{self.algorithm} training for {self.dataset} ({self.status})"


class TrainedModel(models.Model):
    """A fitted model artifact stored through Django's configured storage."""

    job = models.OneToOneField(
        TrainingJob,
        on_delete=models.CASCADE,
        related_name="trained_model",
    )
    name = models.CharField(max_length=255)
    model_file = models.FileField(upload_to=trained_model_upload_path)
    metadata = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("-created_at", "-id")

    @property
    def owner(self):
        """Resolve artifact ownership through its training job's dataset."""
        return self.job.dataset.owner

    def __str__(self):
        return self.name

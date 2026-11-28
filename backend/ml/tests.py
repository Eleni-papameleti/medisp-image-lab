"""Tests for the Machine Learning module."""

import json

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.db import IntegrityError, connection, transaction
from django.db.migrations.executor import MigrationExecutor
from django.db.migrations.loader import MigrationLoader
from django.test import TestCase, TransactionTestCase

from .models import Dataset, DatasetClass, DatasetFeature, DatasetSample, Feature

User = get_user_model()


class DatasetModelTests(TestCase):
    def setUp(self):
        self.owner = User.objects.create_user(username="dataset-owner")
        self.other_owner = User.objects.create_user(username="other-owner")
        self.dataset = Dataset.objects.create(owner=self.owner, name="Training data")

    def add_feature(self, name, dataset=None, **kwargs):
        feature = Feature.objects.create(name=name)
        return DatasetFeature.objects.create(
            dataset=dataset or self.dataset,
            feature=feature,
            **kwargs,
        )

    def test_dataset_is_related_to_its_owner(self):
        self.assertEqual(self.dataset.owner, self.owner)
        self.assertIn(self.dataset, self.owner.datasets.all())
        self.assertNotIn(self.dataset, self.other_owner.datasets.all())

    def test_dataset_class_belongs_to_the_dataset_and_owner(self):
        class_label = DatasetClass.objects.create(
            dataset=self.dataset,
            name="Benign",
        )

        self.assertEqual(class_label.dataset, self.dataset)
        self.assertEqual(class_label.dataset.owner, self.owner)
        self.assertIn(class_label, self.dataset.classes.all())

    def test_class_names_are_unique_per_dataset_only(self):
        DatasetClass.objects.create(dataset=self.dataset, name="Benign")
        other_dataset = Dataset.objects.create(
            owner=self.other_owner,
            name="Other data",
        )

        with self.assertRaises(IntegrityError), transaction.atomic():
            DatasetClass.objects.create(dataset=self.dataset, name="Benign")

        independent_class = DatasetClass.objects.create(
            dataset=other_dataset,
            name="Benign",
        )
        self.assertEqual(independent_class.name, "Benign")

    def test_feature_positions_are_dataset_specific_and_appended(self):
        shared_feature = Feature.objects.create(name="pixel intensity")
        first = DatasetFeature.objects.create(
            dataset=self.dataset,
            feature=shared_feature,
        )
        second = self.add_feature("edge strength")
        other_dataset = Dataset.objects.create(
            owner=self.owner,
            name="Validation data",
        )
        same_feature_elsewhere = DatasetFeature.objects.create(
            dataset=other_dataset,
            feature=shared_feature,
        )

        self.assertEqual(first.position, 0)
        self.assertEqual(second.position, 1)
        self.assertEqual(same_feature_elsewhere.position, 0)
        self.assertEqual(
            list(self.dataset.dataset_features.values_list("position", flat=True)),
            [0, 1],
        )

    def test_feature_positions_cannot_be_changed_after_assignment(self):
        assignment = self.add_feature("area")
        assignment.position = 4

        with self.assertRaises(ValidationError):
            assignment.save()

    def test_database_rejects_position_changes_and_non_append_inserts(self):
        assignment = self.add_feature("area")
        another_feature = Feature.objects.create(name="perimeter")

        with self.assertRaises(IntegrityError), transaction.atomic():
            DatasetFeature.objects.filter(pk=assignment.pk).update(position=3)

        with self.assertRaises(IntegrityError), transaction.atomic():
            DatasetFeature.objects.bulk_create(
                [
                    DatasetFeature(
                        dataset=self.dataset,
                        feature=another_feature,
                        position=3,
                    )
                ]
            )

    def test_database_constraint_rejects_duplicate_feature_assignments(self):
        assignment = self.add_feature("area")
        with self.assertRaises(IntegrityError), transaction.atomic():
            DatasetFeature.objects.create(
                dataset=self.dataset,
                feature=assignment.feature,
            )

    def test_target_column_is_metadata_and_not_an_input_feature(self):
        self.dataset.metadata = {"target_column_name": "diagnosis"}
        self.dataset.save(update_fields=("metadata",))
        input_feature = self.add_feature("radius")
        target_feature = Feature.objects.create(name="diagnosis")

        self.assertEqual(self.dataset.target_column_name, "diagnosis")
        self.assertEqual(input_feature.position, 0)
        with self.assertRaises(IntegrityError), transaction.atomic():
            DatasetFeature.objects.bulk_create(
                [
                    DatasetFeature(
                        dataset=self.dataset,
                        feature=target_feature,
                        position=1,
                    )
                ]
            )

        with self.assertRaises(ValidationError):
            DatasetFeature.objects.create(
                dataset=self.dataset,
                feature=target_feature,
            )

        other_dataset = Dataset.objects.create(
            owner=self.owner,
            name="Before target metadata",
        )
        DatasetFeature.objects.create(dataset=other_dataset, feature=target_feature)
        other_dataset.metadata = {"target_column_name": "diagnosis"}
        with self.assertRaises(ValidationError):
            other_dataset.save(update_fields=("metadata",))
        with self.assertRaises(IntegrityError), transaction.atomic():
            Dataset.objects.filter(pk=other_dataset.pk).update(
                metadata={"target_column_name": "diagnosis"}
            )

    def test_sample_stores_x_values_separately_from_its_y_class(self):
        self.add_feature("radius")
        self.add_feature("texture")
        class_label = DatasetClass.objects.create(
            dataset=self.dataset,
            name="Malignant",
        )

        sample = DatasetSample.objects.create(
            dataset=self.dataset,
            class_label=class_label,
            feature_values=[13.1, None],
        )

        self.assertEqual(sample.feature_values, [13.1, None])
        self.assertEqual(sample.class_label, class_label)
        self.assertEqual(sample.class_label.name, "Malignant")

    def test_sample_cannot_reference_a_class_from_another_dataset(self):
        other_dataset = Dataset.objects.create(
            owner=self.other_owner,
            name="Other data",
        )
        foreign_class = DatasetClass.objects.create(
            dataset=other_dataset,
            name="Benign",
        )

        with self.assertRaises(ValidationError):
            DatasetSample.objects.create(
                dataset=self.dataset,
                class_label=foreign_class,
                feature_values=[],
            )

        sample = DatasetSample.objects.create(
            dataset=self.dataset,
            feature_values=[],
        )
        with self.assertRaises(IntegrityError), transaction.atomic():
            DatasetSample.objects.filter(pk=sample.pk).update(class_label=foreign_class)

    def test_samples_store_compact_json_arrays_with_explicit_missing_values(self):
        self.add_feature("width")
        self.add_feature("height")

        sample = DatasetSample.objects.create(
            dataset=self.dataset,
            feature_values=[12.5, None],
        )
        sample.refresh_from_db()
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT feature_values FROM ml_datasetsample WHERE id = %s",
                [sample.pk],
            )
            stored_values = cursor.fetchone()[0]

        self.assertEqual(sample.feature_values, [12.5, None])
        self.assertEqual(stored_values, "[12.5,null]")
        self.assertEqual(json.loads(stored_values), [12.5, None])

    def test_sample_values_are_padded_for_missing_and_future_features(self):
        self.add_feature("width")
        sample = DatasetSample.objects.create(
            dataset=self.dataset,
            feature_values=[],
        )
        self.assertEqual(sample.feature_values, [None])

        self.add_feature("height")
        sample.refresh_from_db()
        self.assertEqual(sample.feature_values, [None, None])

    def test_samples_reject_values_that_do_not_fit_the_dataset(self):
        self.add_feature("width")

        with self.assertRaises(ValidationError):
            DatasetSample.objects.create(
                dataset=self.dataset,
                feature_values=[1, 2],
            )

        with self.assertRaises(ValidationError):
            DatasetSample.objects.create(
                dataset=self.dataset,
                feature_values={"width": 1},
            )

    def test_database_rejects_non_array_or_misaligned_sample_values(self):
        self.add_feature("width")
        sample = DatasetSample.objects.create(
            dataset=self.dataset,
            feature_values=[1],
        )

        with self.assertRaises(IntegrityError), transaction.atomic():
            with connection.cursor() as cursor:
                cursor.execute(
                    "UPDATE ml_datasetsample SET feature_values = %s WHERE id = %s",
                    ['{"width":1}', sample.pk],
                )

        with self.assertRaises(IntegrityError), transaction.atomic():
            with connection.cursor() as cursor:
                cursor.execute(
                    "UPDATE ml_datasetsample SET feature_values = %s WHERE id = %s",
                    ["[]", sample.pk],
                )


class DatasetMigrationTests(TestCase):
    def test_ml_migration_is_applied_with_existing_application_tables(self):
        loader = MigrationLoader(connection)
        self.assertIn(("ml", "0001_initial"), loader.applied_migrations)
        self.assertIn(
            ("ml", "0002_dataset_integrity_triggers"), loader.applied_migrations
        )
        self.assertIn(("ml", "0003_classification_targets"), loader.applied_migrations)
        self.assertIn(
            ("ml", "0004_datasetsample_sample_identifier"),
            loader.applied_migrations,
        )

        tables = set(connection.introspection.table_names())
        self.assertIn("auth_user", tables)
        self.assertIn("image_api_userprofile", tables)
        self.assertIn(Dataset._meta.db_table, tables)
        self.assertIn(DatasetClass._meta.db_table, tables)
        self.assertIn(Feature._meta.db_table, tables)
        self.assertIn(DatasetFeature._meta.db_table, tables)
        self.assertIn(DatasetSample._meta.db_table, tables)

        with connection.cursor() as cursor:
            cursor.execute("SELECT name FROM sqlite_master WHERE type = 'trigger'")
            triggers = {row[0] for row in cursor.fetchall()}
        self.assertIn("ml_datasetfeature_position_immutable", triggers)
        self.assertIn("ml_datasetsample_values_insert_valid", triggers)
        self.assertIn("ml_datasetsample_class_dataset_valid", triggers)


class LegacyTargetMigrationTests(TransactionTestCase):
    def test_legacy_class_feature_becomes_dataset_class_and_is_removed_from_x(self):
        migrate_from = [("ml", "0002_dataset_integrity_triggers")]
        migrate_to = [("ml", "0003_classification_targets")]

        executor = MigrationExecutor(connection)
        executor.migrate(migrate_from)
        try:
            old_apps = executor.loader.project_state(migrate_from).apps

            UserModel = old_apps.get_model("auth", "User")
            DatasetModel = old_apps.get_model("ml", "Dataset")
            DatasetFeatureModel = old_apps.get_model("ml", "DatasetFeature")
            DatasetSampleModel = old_apps.get_model("ml", "DatasetSample")
            FeatureModel = old_apps.get_model("ml", "Feature")

            owner = UserModel.objects.create(username="legacy-target-user")
            dataset = DatasetModel.objects.create(owner=owner, name="Legacy data")
            radius = FeatureModel.objects.create(name="radius")
            target = FeatureModel.objects.create(name="diagnosis")
            texture = FeatureModel.objects.create(name="texture")
            DatasetFeatureModel.objects.create(
                dataset=dataset,
                feature=radius,
                position=0,
            )
            DatasetFeatureModel.objects.create(
                dataset=dataset,
                feature=target,
                position=1,
                is_class_label=True,
            )
            DatasetFeatureModel.objects.create(
                dataset=dataset,
                feature=texture,
                position=2,
            )
            DatasetSampleModel.objects.create(
                dataset=dataset,
                feature_values=[1.2, "Benign", None],
            )

            executor = MigrationExecutor(connection)
            executor.migrate(migrate_to)
            new_apps = executor.loader.project_state(migrate_to).apps
            NewDataset = new_apps.get_model("ml", "Dataset")
            NewDatasetFeature = new_apps.get_model("ml", "DatasetFeature")
            NewDatasetSample = new_apps.get_model("ml", "DatasetSample")

            migrated_dataset = NewDataset.objects.get(pk=dataset.pk)
            migrated_sample = NewDatasetSample.objects.get(dataset_id=dataset.pk)
            migrated_features = list(
                NewDatasetFeature.objects.filter(dataset_id=dataset.pk)
                .order_by("position")
                .values_list("feature__name", "position")
            )

            self.assertEqual(
                migrated_dataset.metadata["target_column_name"], "diagnosis"
            )
            self.assertEqual(migrated_sample.feature_values, [1.2, None])
            self.assertEqual(migrated_sample.class_label.name, "Benign")
            self.assertEqual(migrated_features, [("radius", 0), ("texture", 1)])
        finally:
            executor = MigrationExecutor(connection)
            executor.migrate(executor.loader.graph.leaf_nodes())

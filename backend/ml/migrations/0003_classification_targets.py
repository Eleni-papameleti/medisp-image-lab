import django.db.models.deletion
from django.db import migrations, models


def move_legacy_targets(apps, schema_editor):
    """Move previously marked target values out of X and into class rows."""
    alias = schema_editor.connection.alias
    Dataset = apps.get_model("ml", "Dataset")
    DatasetClass = apps.get_model("ml", "DatasetClass")
    DatasetFeature = apps.get_model("ml", "DatasetFeature")
    DatasetSample = apps.get_model("ml", "DatasetSample")

    targets = (
        DatasetFeature.objects.using(alias)
        .filter(is_class_label=True)
        .select_related("dataset", "feature")
        .order_by("dataset_id", "position")
    )
    for target in targets.iterator():
        dataset = Dataset.objects.using(alias).get(pk=target.dataset_id)
        metadata = dataset.metadata if isinstance(dataset.metadata, dict) else {}
        metadata.setdefault("target_column_name", target.feature.name)
        dataset.metadata = metadata
        dataset.save(update_fields=("metadata",))

        for sample in DatasetSample.objects.using(alias).filter(
            dataset_id=target.dataset_id
        ):
            values = list(sample.feature_values)
            target_value = (
                values.pop(target.position) if target.position < len(values) else None
            )
            if target_value is None:
                sample.class_label_id = None
            else:
                class_label, _ = DatasetClass.objects.using(alias).get_or_create(
                    dataset_id=target.dataset_id,
                    name=str(target_value),
                )
                sample.class_label_id = class_label.pk
            sample.feature_values = values
            sample.save(update_fields=("feature_values", "class_label"))

        old_position = target.position
        DatasetFeature.objects.using(alias).filter(pk=target.pk).delete()
        later_features = (
            DatasetFeature.objects.using(alias)
            .filter(
                dataset_id=target.dataset_id,
                position__gt=old_position,
            )
            .order_by("position")
        )
        for feature_assignment in later_features:
            feature_assignment.position -= 1
            feature_assignment.save(update_fields=("position",))


def restore_legacy_targets(apps, schema_editor):
    """Restore a compatible legacy target feature when reversing this migration."""
    alias = schema_editor.connection.alias
    Dataset = apps.get_model("ml", "Dataset")
    DatasetClass = apps.get_model("ml", "DatasetClass")
    DatasetFeature = apps.get_model("ml", "DatasetFeature")
    DatasetSample = apps.get_model("ml", "DatasetSample")
    Feature = apps.get_model("ml", "Feature")

    for dataset in Dataset.objects.using(alias).all().iterator():
        metadata = dataset.metadata if isinstance(dataset.metadata, dict) else {}
        target_name = metadata.get("target_column_name")
        if not target_name:
            continue

        target_feature, _ = Feature.objects.using(alias).get_or_create(name=target_name)
        for sample in DatasetSample.objects.using(alias).filter(dataset_id=dataset.pk):
            target_value = None
            if sample.class_label_id is not None:
                target_value = (
                    DatasetClass.objects.using(alias).get(pk=sample.class_label_id).name
                )
            sample.feature_values = list(sample.feature_values) + [target_value]
            sample.save(update_fields=("feature_values",))

        position = (
            DatasetFeature.objects.using(alias).filter(dataset_id=dataset.pk).count()
        )
        DatasetFeature.objects.using(alias).create(
            dataset_id=dataset.pk,
            feature_id=target_feature.pk,
            position=position,
            is_class_label=True,
        )


DROP_OLD_TRIGGERS = [
    "DROP TRIGGER IF EXISTS ml_datasetsample_values_update_valid;",
    "DROP TRIGGER IF EXISTS ml_datasetsample_values_insert_valid;",
    "DROP TRIGGER IF EXISTS ml_datasetfeature_assignment_immutable;",
    "DROP TRIGGER IF EXISTS ml_datasetfeature_position_immutable;",
    "DROP TRIGGER IF EXISTS ml_datasetfeature_position_append_only;",
]

CREATE_OLD_TRIGGERS = [
    """
    CREATE TRIGGER ml_datasetfeature_position_append_only
    BEFORE INSERT ON ml_datasetfeature
    FOR EACH ROW
    WHEN NEW.position != COALESCE(
        (SELECT MAX(position) + 1 FROM ml_datasetfeature
         WHERE dataset_id = NEW.dataset_id),
        0
    )
    BEGIN
        SELECT RAISE(ABORT, 'Dataset feature positions must be appended');
    END;
    """,
    """
    CREATE TRIGGER ml_datasetfeature_position_immutable
    BEFORE UPDATE OF position ON ml_datasetfeature
    FOR EACH ROW
    WHEN NEW.position != OLD.position
    BEGIN
        SELECT RAISE(ABORT, 'Dataset feature position is immutable');
    END;
    """,
    """
    CREATE TRIGGER ml_datasetfeature_assignment_immutable
    BEFORE UPDATE OF dataset_id, feature_id ON ml_datasetfeature
    FOR EACH ROW
    WHEN NEW.dataset_id != OLD.dataset_id OR NEW.feature_id != OLD.feature_id
    BEGIN
        SELECT RAISE(ABORT, 'Dataset feature assignment is immutable');
    END;
    """,
    """
    CREATE TRIGGER ml_datasetsample_values_insert_valid
    BEFORE INSERT ON ml_datasetsample
    FOR EACH ROW
    WHEN json_type(NEW.feature_values) != 'array'
        OR json_array_length(NEW.feature_values) != (
            SELECT COUNT(*) FROM ml_datasetfeature
            WHERE dataset_id = NEW.dataset_id
        )
    BEGIN
        SELECT RAISE(ABORT, 'Sample values must align with dataset features');
    END;
    """,
    """
    CREATE TRIGGER ml_datasetsample_values_update_valid
    BEFORE UPDATE OF dataset_id, feature_values ON ml_datasetsample
    FOR EACH ROW
    WHEN json_type(NEW.feature_values) != 'array'
        OR json_array_length(NEW.feature_values) != (
            SELECT COUNT(*) FROM ml_datasetfeature
            WHERE dataset_id = NEW.dataset_id
        )
    BEGIN
        SELECT RAISE(ABORT, 'Sample values must align with dataset features');
    END;
    """,
]

DROP_NEW_TRIGGERS = [
    "DROP TRIGGER IF EXISTS ml_datasetsample_class_dataset_update_valid;",
    "DROP TRIGGER IF EXISTS ml_datasetsample_class_dataset_valid;",
    "DROP TRIGGER IF EXISTS ml_datasetsample_values_update_valid;",
    "DROP TRIGGER IF EXISTS ml_datasetsample_values_insert_valid;",
    "DROP TRIGGER IF EXISTS ml_dataset_target_column_update_valid;",
    "DROP TRIGGER IF EXISTS ml_datasetfeature_target_excluded;",
    "DROP TRIGGER IF EXISTS ml_datasetfeature_assignment_immutable;",
    "DROP TRIGGER IF EXISTS ml_datasetfeature_position_immutable;",
    "DROP TRIGGER IF EXISTS ml_datasetfeature_position_append_only;",
]

CREATE_NEW_TRIGGERS = [
    """
    CREATE TRIGGER ml_datasetfeature_position_append_only
    BEFORE INSERT ON ml_datasetfeature
    FOR EACH ROW
    WHEN NEW.position != COALESCE(
        (SELECT MAX(position) + 1 FROM ml_datasetfeature
         WHERE dataset_id = NEW.dataset_id),
        0
    )
    BEGIN
        SELECT RAISE(ABORT, 'Dataset feature positions must be appended');
    END;
    """,
    """
    CREATE TRIGGER ml_datasetfeature_position_immutable
    BEFORE UPDATE OF position ON ml_datasetfeature
    FOR EACH ROW
    WHEN NEW.position != OLD.position
    BEGIN
        SELECT RAISE(ABORT, 'Dataset feature position is immutable');
    END;
    """,
    """
    CREATE TRIGGER ml_datasetfeature_assignment_immutable
    BEFORE UPDATE OF dataset_id, feature_id ON ml_datasetfeature
    FOR EACH ROW
    WHEN NEW.dataset_id != OLD.dataset_id OR NEW.feature_id != OLD.feature_id
    BEGIN
        SELECT RAISE(ABORT, 'Dataset feature assignment is immutable');
    END;
    """,
    """
    CREATE TRIGGER ml_datasetfeature_target_excluded
    BEFORE INSERT ON ml_datasetfeature
    FOR EACH ROW
    WHEN EXISTS (
        SELECT 1
        FROM ml_dataset AS dataset
        JOIN ml_feature AS feature ON feature.id = NEW.feature_id
        WHERE dataset.id = NEW.dataset_id
            AND json_extract(dataset.metadata, '$.target_column_name') = feature.name
    )
    BEGIN
        SELECT RAISE(ABORT, 'The target column cannot be an input feature');
    END;
    """,
    """
    CREATE TRIGGER ml_dataset_target_column_update_valid
    BEFORE UPDATE OF metadata ON ml_dataset
    FOR EACH ROW
    WHEN EXISTS (
        SELECT 1
        FROM ml_datasetfeature AS assignment
        JOIN ml_feature AS feature ON feature.id = assignment.feature_id
        WHERE assignment.dataset_id = NEW.id
            AND feature.name = json_extract(NEW.metadata, '$.target_column_name')
    )
    BEGIN
        SELECT RAISE(ABORT, 'The target column cannot be an input feature');
    END;
    """,
    """
    CREATE TRIGGER ml_datasetsample_values_insert_valid
    BEFORE INSERT ON ml_datasetsample
    FOR EACH ROW
    WHEN json_type(NEW.feature_values) != 'array'
        OR json_array_length(NEW.feature_values) != (
            SELECT COUNT(*) FROM ml_datasetfeature
            WHERE dataset_id = NEW.dataset_id
        )
    BEGIN
        SELECT RAISE(ABORT, 'Sample values must align with dataset features');
    END;
    """,
    """
    CREATE TRIGGER ml_datasetsample_values_update_valid
    BEFORE UPDATE OF dataset_id, feature_values ON ml_datasetsample
    FOR EACH ROW
    WHEN json_type(NEW.feature_values) != 'array'
        OR json_array_length(NEW.feature_values) != (
            SELECT COUNT(*) FROM ml_datasetfeature
            WHERE dataset_id = NEW.dataset_id
        )
    BEGIN
        SELECT RAISE(ABORT, 'Sample values must align with dataset features');
    END;
    """,
    """
    CREATE TRIGGER ml_datasetsample_class_dataset_valid
    BEFORE INSERT ON ml_datasetsample
    FOR EACH ROW
    WHEN NEW.class_label_id IS NOT NULL
        AND COALESCE(
            (SELECT dataset_id FROM ml_datasetclass WHERE id = NEW.class_label_id),
            -1
        ) != NEW.dataset_id
    BEGIN
        SELECT RAISE(ABORT, 'Sample class must belong to its dataset');
    END;
    """,
    """
    CREATE TRIGGER ml_datasetsample_class_dataset_update_valid
    BEFORE UPDATE OF dataset_id, class_label_id ON ml_datasetsample
    FOR EACH ROW
    WHEN NEW.class_label_id IS NOT NULL
        AND COALESCE(
            (SELECT dataset_id FROM ml_datasetclass WHERE id = NEW.class_label_id),
            -1
        ) != NEW.dataset_id
    BEGIN
        SELECT RAISE(ABORT, 'Sample class must belong to its dataset');
    END;
    """,
]


class Migration(migrations.Migration):
    dependencies = [("ml", "0002_dataset_integrity_triggers")]

    operations = [
        migrations.RunSQL(
            sql=DROP_OLD_TRIGGERS,
            reverse_sql=CREATE_OLD_TRIGGERS,
        ),
        migrations.CreateModel(
            name="DatasetClass",
            fields=[
                (
                    "id",
                    models.BigAutoField(
                        auto_created=True,
                        primary_key=True,
                        serialize=False,
                        verbose_name="ID",
                    ),
                ),
                ("name", models.CharField(max_length=255)),
                (
                    "dataset",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="classes",
                        to="ml.dataset",
                    ),
                ),
            ],
            options={"ordering": ("name", "id")},
        ),
        migrations.RemoveConstraint(
            model_name="datasetfeature",
            name="ml_dsfeat_class_label_uniq",
        ),
        migrations.AddField(
            model_name="datasetsample",
            name="class_label",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.PROTECT,
                related_name="samples",
                to="ml.datasetclass",
            ),
        ),
        migrations.AddConstraint(
            model_name="datasetclass",
            constraint=models.UniqueConstraint(
                fields=("dataset", "name"), name="ml_dsclass_name_uniq"
            ),
        ),
        migrations.RunPython(move_legacy_targets, restore_legacy_targets),
        migrations.RemoveField(
            model_name="datasetfeature",
            name="is_class_label",
        ),
        migrations.RunSQL(
            sql=CREATE_NEW_TRIGGERS,
            reverse_sql=DROP_NEW_TRIGGERS,
        ),
    ]

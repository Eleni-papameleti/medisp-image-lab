from django.db import migrations


class Migration(migrations.Migration):
    dependencies = [("ml", "0001_initial")]

    operations = [
        migrations.RunSQL(
            sql=[
                """
                CREATE TRIGGER ml_datasetfeature_position_append_only
                BEFORE INSERT ON ml_datasetfeature
                FOR EACH ROW
                WHEN NEW.position != COALESCE(
                    (
                        SELECT MAX(position) + 1
                        FROM ml_datasetfeature
                        WHERE dataset_id = NEW.dataset_id
                    ),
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
                WHEN (
                    NEW.dataset_id != OLD.dataset_id
                    OR NEW.feature_id != OLD.feature_id
                )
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
                        SELECT COUNT(*)
                        FROM ml_datasetfeature
                        WHERE dataset_id = NEW.dataset_id
                    )
                BEGIN
                    SELECT RAISE(
                        ABORT,
                        'Sample values must align with dataset features'
                    );
                END;
                """,
                """
                CREATE TRIGGER ml_datasetsample_values_update_valid
                BEFORE UPDATE OF dataset_id, feature_values ON ml_datasetsample
                FOR EACH ROW
                WHEN json_type(NEW.feature_values) != 'array'
                    OR json_array_length(NEW.feature_values) != (
                        SELECT COUNT(*)
                        FROM ml_datasetfeature
                        WHERE dataset_id = NEW.dataset_id
                    )
                BEGIN
                    SELECT RAISE(
                        ABORT,
                        'Sample values must align with dataset features'
                    );
                END;
                """,
            ],
            reverse_sql=[
                "DROP TRIGGER IF EXISTS ml_datasetsample_values_update_valid;",
                "DROP TRIGGER IF EXISTS ml_datasetsample_values_insert_valid;",
                "DROP TRIGGER IF EXISTS ml_datasetfeature_assignment_immutable;",
                "DROP TRIGGER IF EXISTS ml_datasetfeature_position_immutable;",
                "DROP TRIGGER IF EXISTS ml_datasetfeature_position_append_only;",
            ],
        ),
    ]

"""Standard-library tests for the reproducible histology CSV fixture."""

import csv
import math
import tempfile
import unittest
from collections import Counter
from pathlib import Path

from sample_data.generate_dataset import FEATURE_NAMES, generate_rows, write_dataset

REPOSITORY_ROOT = Path(__file__).resolve().parents[1]
COMMITTED_CSV = REPOSITORY_ROOT / "sample_data" / "histology_features.csv"


def _pearson(rows, left, right):
    pairs = [
        (row["features"][left], row["features"][right])
        for row in rows
        if row["features"][left] is not None and row["features"][right] is not None
    ]
    left_mean = sum(pair[0] for pair in pairs) / len(pairs)
    right_mean = sum(pair[1] for pair in pairs) / len(pairs)
    covariance = sum(
        (left_value - left_mean) * (right_value - right_mean)
        for left_value, right_value in pairs
    )
    left_square_sum = sum((pair[0] - left_mean) ** 2 for pair in pairs)
    right_square_sum = sum((pair[1] - right_mean) ** 2 for pair in pairs)
    return covariance / math.sqrt(left_square_sum * right_square_sum)


class SyntheticHistologyDatasetTests(unittest.TestCase):
    def test_rows_are_balanced_unique_and_have_exactly_two_percent_missing(self):
        rows = generate_rows()

        self.assertEqual(len(rows), 300)
        self.assertEqual(
            Counter(row["label"] for row in rows), {"Benign": 150, "Malignant": 150}
        )
        identifiers = [row["image_id"] for row in rows]
        self.assertEqual(len(identifiers), len(set(identifiers)))
        self.assertTrue(
            all(identifier.startswith("SYNTHETIC-IMG-") for identifier in identifiers)
        )
        self.assertEqual(
            sum(value is None for row in rows for value in row["features"]), 72
        )
        self.assertTrue(all(len(row["features"]) == len(FEATURE_NAMES) for row in rows))

    def test_feature_ranges_overlap_and_related_features_are_correlated(self):
        rows = generate_rows()
        for feature_index in range(len(FEATURE_NAMES)):
            values = {
                label: [
                    row["features"][feature_index]
                    for row in rows
                    if row["label"] == label
                    and row["features"][feature_index] is not None
                ]
                for label in ("Benign", "Malignant")
            }
            overlap_lower = max(min(class_values) for class_values in values.values())
            overlap_upper = min(max(class_values) for class_values in values.values())
            self.assertLess(overlap_lower, overlap_upper, FEATURE_NAMES[feature_index])

        benign_density = [
            row["features"][7]
            for row in rows
            if row["label"] == "Benign" and row["features"][7] is not None
        ]
        malignant_density = [
            row["features"][7]
            for row in rows
            if row["label"] == "Malignant" and row["features"][7] is not None
        ]
        benign_mean = sum(benign_density) / len(benign_density)
        malignant_mean = sum(malignant_density) / len(malignant_density)
        self.assertNotEqual(benign_mean, malignant_mean)
        combined_standard_deviation = math.sqrt(
            (
                sum((value - benign_mean) ** 2 for value in benign_density)
                + sum((value - malignant_mean) ** 2 for value in malignant_density)
            )
            / (len(benign_density) + len(malignant_density) - 2)
        )
        self.assertLess(abs(benign_mean - malignant_mean), combined_standard_deviation)
        self.assertLess(_pearson(rows, 4, 5), -0.3)
        self.assertGreater(_pearson(rows, 8, 11), 0.5)

    def test_generator_reproduces_the_committed_csv_byte_for_byte(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            generated_copy = write_dataset(
                Path(temporary_directory) / "histology_features.csv"
            )

            self.assertEqual(generated_copy.read_bytes(), COMMITTED_CSV.read_bytes())

        with COMMITTED_CSV.open(newline="", encoding="utf-8") as committed_file:
            records = list(csv.DictReader(committed_file))
        self.assertEqual(list(records[0]), ["image_id", *FEATURE_NAMES, "label"])


if __name__ == "__main__":
    unittest.main()

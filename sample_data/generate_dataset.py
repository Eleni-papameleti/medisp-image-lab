#!/usr/bin/env python3
"""Generate the reproducible synthetic histology workshop CSV."""

import argparse
import csv
import random
from pathlib import Path

SEED = 42
SAMPLES_PER_CLASS = 150
MISSING_RATE = 0.02

FEATURE_NAMES = [
    "mean_intensity",
    "intensity_std",
    "intensity_skewness",
    "texture_entropy",
    "texture_contrast",
    "texture_homogeneity",
    "texture_energy",
    "nuclei_density",
    "mean_nuclei_area",
    "nuclei_size_variation",
    "nuclei_eccentricity",
    "mean_nuclei_perimeter",
]

FIELDNAMES = ["image_id", *FEATURE_NAMES, "label"]


def _bounded(value, minimum, maximum):
    return min(max(value, minimum), maximum)


def _make_features(rng, malignancy):
    """Create correlated, overlapping measurements from shared latent traits."""
    aggressiveness = rng.gauss(0.32 if malignancy == "Benign" else 0.62, 0.28)
    texture_irregularity = aggressiveness * 0.72 + rng.gauss(0, 0.28)
    nuclear_irregularity = aggressiveness * 0.68 + rng.gauss(0, 0.30)
    stain_variation = rng.gauss(0, 1)

    mean_intensity = _bounded(
        147 - 14 * aggressiveness + 7 * stain_variation + rng.gauss(0, 9),
        55,
        230,
    )
    intensity_std = _bounded(
        23 + 7 * texture_irregularity + 0.06 * (150 - mean_intensity) + rng.gauss(0, 4),
        5,
        80,
    )
    texture_contrast = _bounded(
        0.19
        + 0.105 * texture_irregularity
        + 0.0012 * intensity_std
        + rng.gauss(0, 0.045),
        0.01,
        0.9,
    )
    texture_homogeneity = _bounded(
        0.83
        - 0.15 * texture_irregularity
        - 0.12 * texture_contrast
        + rng.gauss(0, 0.055),
        0.2,
        1,
    )
    mean_nuclei_area = _bounded(
        62 + 25 * nuclear_irregularity + rng.gauss(0, 16), 15, 160
    )
    nuclei_density = _bounded(
        370 + 245 * nuclear_irregularity + rng.gauss(0, 105), 80, 1300
    )

    return [
        mean_intensity,
        intensity_std,
        _bounded(0.05 + 0.72 * texture_irregularity + rng.gauss(0, 0.42), -1.8, 2.2),
        _bounded(3.45 + 1.05 * texture_irregularity + rng.gauss(0, 0.48), 1, 7),
        texture_contrast,
        texture_homogeneity,
        _bounded(0.22 - 0.065 * texture_irregularity + rng.gauss(0, 0.025), 0.02, 0.8),
        nuclei_density,
        mean_nuclei_area,
        _bounded(0.18 + 0.16 * nuclear_irregularity + rng.gauss(0, 0.07), 0.03, 0.9),
        _bounded(0.56 + 0.14 * nuclear_irregularity + rng.gauss(0, 0.085), 0.08, 0.98),
        _bounded(
            27
            + 10 * nuclear_irregularity
            + 0.24 * (mean_nuclei_area - 70)
            + rng.gauss(0, 4.5),
            10,
            110,
        ),
    ]


def generate_rows():
    """Return the same shuffled 300-row dataset on every run."""
    rng = random.Random(SEED)
    rows = []
    for label in ("Benign", "Malignant"):
        for _ in range(SAMPLES_PER_CLASS):
            rows.append(
                {
                    "image_id": f"SYNTHETIC-IMG-{len(rows) + 1:03d}",
                    "features": _make_features(rng, label),
                    "label": label,
                }
            )
    rng.shuffle(rows)

    feature_cell_count = len(rows) * len(FEATURE_NAMES)
    missing_count = round(feature_cell_count * MISSING_RATE)
    missing_cells = set(rng.sample(range(feature_cell_count), missing_count))

    for row_index, row in enumerate(rows):
        row["features"] = [
            (
                None
                if row_index * len(FEATURE_NAMES) + feature_index in missing_cells
                else value
            )
            for feature_index, value in enumerate(row["features"])
        ]
    return rows


def write_dataset(output_path):
    """Write the synthetic data in a stable CSV representation."""
    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    rows = generate_rows()

    with output_path.open("w", encoding="utf-8", newline="") as output_file:
        writer = csv.DictWriter(output_file, fieldnames=FIELDNAMES, lineterminator="\n")
        writer.writeheader()
        for row in rows:
            csv_row = {"image_id": row["image_id"], "label": row["label"]}
            csv_row.update(
                {
                    name: "" if value is None else f"{value:.6f}"
                    for name, value in zip(FEATURE_NAMES, row["features"])
                }
            )
            writer.writerow(csv_row)
    return output_path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--output",
        type=Path,
        default=Path(__file__).with_name("histology_features.csv"),
        help="CSV output path (defaults to histology_features.csv beside this script)",
    )
    args = parser.parse_args()
    output_path = write_dataset(args.output)
    print(
        f"Wrote {SAMPLES_PER_CLASS * 2} synthetic samples with "
        f"{len(FEATURE_NAMES)} input features to {output_path}"
    )


if __name__ == "__main__":
    main()

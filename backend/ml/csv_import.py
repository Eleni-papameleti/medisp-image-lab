"""CSV parsing and validation helpers for the Machine Learning module."""

import csv
import math
from io import StringIO

MAX_CSV_SIZE_BYTES = 5 * 1024 * 1024
PREVIEW_ROW_LIMIT = 10
TARGET_HEADER_CANDIDATES = ("target", "label", "class", "diagnosis", "outcome", "y")
IDENTIFIER_HEADER_CANDIDATES = (
    "id",
    "sampleid",
    "sampleidentifier",
    "patientid",
    "imageid",
    "recordid",
)


class CSVValidationError(ValueError):
    """Raised when an uploaded file cannot be imported as a dataset."""


def parse_csv_upload(uploaded_file):
    """Read a bounded UTF-8 CSV file and validate its tabular shape."""
    if uploaded_file is None:
        raise CSVValidationError("Choose a CSV file to continue.")

    filename = getattr(uploaded_file, "name", "")
    if not filename.lower().endswith(".csv"):
        raise CSVValidationError("The uploaded file must have a .csv extension.")

    file_size = getattr(uploaded_file, "size", None)
    if file_size is not None and file_size > MAX_CSV_SIZE_BYTES:
        raise CSVValidationError("CSV files must be 5 MB or smaller.")

    raw_content = uploaded_file.read()
    if not raw_content:
        raise CSVValidationError("The CSV file is empty.")
    if len(raw_content) > MAX_CSV_SIZE_BYTES:
        raise CSVValidationError("CSV files must be 5 MB or smaller.")

    try:
        text = raw_content.decode("utf-8-sig")
    except UnicodeDecodeError as error:
        raise CSVValidationError(
            "The CSV file must use UTF-8 text encoding."
        ) from error

    reader = csv.reader(StringIO(text, newline=""), strict=True)
    try:
        header_row = next(reader, None)
        if header_row is None:
            raise CSVValidationError("The CSV file must include a header row.")

        headers = [header.strip() for header in header_row]
        if len(headers) < 2:
            raise CSVValidationError(
                "The CSV file must contain a target column and "
                "at least one other column."
            )
        if any(not header for header in headers):
            raise CSVValidationError("Every CSV column must have a header name.")
        if len({header.casefold() for header in headers}) != len(headers):
            raise CSVValidationError("CSV column names must be unique.")

        rows = []
        for row in reader:
            line_number = reader.line_num
            if not row or all(not cell.strip() for cell in row):
                continue
            if len(row) != len(headers):
                raise CSVValidationError(
                    f"Row {line_number} has {len(row)} values; expected {len(headers)}."
                )
            rows.append(row)
    except csv.Error as error:
        raise CSVValidationError(
            "The CSV file could not be read. Check its quoting."
        ) from error

    if not rows:
        raise CSVValidationError("The CSV file must contain at least one sample row.")

    return {
        "filename": filename,
        "file_size_bytes": len(raw_content),
        "headers": headers,
        "rows": rows,
    }


def _normalize_header(header):
    return "".join(character for character in header.casefold() if character.isalnum())


def _suggest_target_column(headers):
    by_normalized_name = {_normalize_header(header): header for header in headers}
    for candidate in TARGET_HEADER_CANDIDATES:
        if candidate in by_normalized_name:
            return by_normalized_name[candidate]
    return headers[-1]


def _suggest_identifier_column(headers, target_column):
    for header in headers:
        if (
            header != target_column
            and _normalize_header(header) in IDENTIFIER_HEADER_CANDIDATES
        ):
            return header
    return None


def _convert_feature_columns(rows, feature_indexes):
    converted_columns = {}
    for column_index in feature_indexes:
        column = [row[column_index].strip() for row in rows]
        numeric_values = []
        all_numeric = True
        for value in column:
            if not value:
                numeric_values.append(None)
                continue
            try:
                number = float(value)
            except ValueError:
                all_numeric = False
                break
            if not math.isfinite(number):
                all_numeric = False
                break
            numeric_values.append(number)

        if all_numeric:
            converted_columns[column_index] = numeric_values
        else:
            converted_columns[column_index] = [value or None for value in column]

    return converted_columns


def prepare_csv_dataset(uploaded_file, target_column=None, identifier_column=None):
    """Return validated X/y columns plus bounded preview and file metadata."""
    table = parse_csv_upload(uploaded_file)
    headers = table["headers"]
    rows = table["rows"]

    if not target_column:
        target_column = _suggest_target_column(headers)
    if target_column not in headers:
        raise CSVValidationError("Choose a target column from the CSV headers.")

    if identifier_column is None:
        identifier_column = _suggest_identifier_column(headers, target_column)
    elif str(identifier_column).strip().lower() in {"", "none", "null"}:
        identifier_column = None
    elif identifier_column not in headers:
        raise CSVValidationError("Choose a sample identifier from the CSV headers.")

    if identifier_column == target_column:
        raise CSVValidationError(
            "The target and sample identifier must be different columns."
        )

    feature_names = [
        header for header in headers if header not in {target_column, identifier_column}
    ]
    if not feature_names:
        raise CSVValidationError("Select at least one input feature column.")

    target_index = headers.index(target_column)
    identifier_index = (
        headers.index(identifier_column) if identifier_column is not None else None
    )
    feature_indexes = [headers.index(name) for name in feature_names]
    converted_columns = _convert_feature_columns(rows, feature_indexes)

    feature_rows = [
        [converted_columns[index][row_index] for index in feature_indexes]
        for row_index in range(len(rows))
    ]
    class_labels = [row[target_index].strip() or None for row in rows]
    if not any(class_labels):
        raise CSVValidationError("At least one sample must have a target class label.")
    if any(label and len(label) > 255 for label in class_labels):
        raise CSVValidationError("Class names must be 255 characters or fewer.")

    sample_identifiers = [
        row[identifier_index].strip() if identifier_index is not None else ""
        for row in rows
    ]
    if any(len(identifier) > 255 for identifier in sample_identifiers):
        raise CSVValidationError("Sample identifiers must be 255 characters or fewer.")

    classes = list(dict.fromkeys(label for label in class_labels if label is not None))
    preview_rows = [
        {
            "sample_identifier": sample_identifiers[index] or None,
            "feature_values": feature_rows[index],
            "class_label": class_labels[index],
        }
        for index in range(min(len(rows), PREVIEW_ROW_LIMIT))
    ]

    return {
        **table,
        "target_column_name": target_column,
        "sample_identifier_column": identifier_column,
        "feature_names": feature_names,
        "feature_rows": feature_rows,
        "sample_identifiers": sample_identifiers,
        "class_labels": class_labels,
        "classes": classes,
        "sample_count": len(rows),
        "feature_count": len(feature_names),
        "preview_rows": preview_rows,
    }

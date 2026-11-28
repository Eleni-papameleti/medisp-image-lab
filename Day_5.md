# Day 5 - Introduce the Machine Learning Module

## Learning goals

By the end of this milestone, students should be able to:

- explain how a Django project can be organized into feature modules
- add and register a Django app named `ml`
- present a module choice after a user signs in
- preserve existing application behavior while adding a new module
- represent a classification dataset as input features `X` and target labels `y`
- use frontend and backend regression tests to protect existing features

## Day 5 scope

Day 5 starts a Machine Learning area in MedISP Image Lab while keeping the existing Image Processing application working.

This checkpoint covers Jira tasks [MIL-36](https://george-xenogiannopoulos.atlassian.net/browse/MIL-36), [MIL-37](https://george-xenogiannopoulos.atlassian.net/browse/MIL-37), [MIL-38](https://george-xenogiannopoulos.atlassian.net/browse/MIL-38), [MIL-39](https://george-xenogiannopoulos.atlassian.net/browse/MIL-39), and [MIL-40](https://george-xenogiannopoulos.atlassian.net/browse/MIL-40): authenticated module navigation, classification dataset models, confirmed CSV import, the Dataset Explorer, and dataset visualizations.

## Reproducing Day 5 from Day 4

Start from the Day 4 checkpoint and create the seminar branch:

```bash
git switch -c day-5 day-4
```

Work through the Jira sections below in order. Each section records the intended architecture, student implementation steps, an example Codex prompt, and the checks for that stage. Keep the existing SQLite database and apply Django migrations; do not replace the database file.

## Django app foundation

The backend now contains an `ml` Django app registered in `INSTALLED_APPS`.

The app now contains the initial dataset models. SQLite remains the project's database, and the additive migration keeps the existing authentication and Image Processing tables in place.

## Dataset model layer

The `ml` app defines five related models:

- **Dataset** belongs to its owner and can hold optional metadata for later lessons.
- **DatasetClass** belongs to one dataset and stores one class name, such as `Benign` or `Malignant`. Names are unique within that dataset, while another dataset can define the same name independently.
- **Feature** describes a reusable feature without imposing a fixed dataset schema.
- **DatasetFeature** assigns an input feature a position within one dataset. Positions start at zero, are appended in order, and cannot be changed after assignment. The target column is not assigned a feature position.
- **DatasetSample** stores `X` in a compact JSON array aligned with the input feature positions. Missing input values are JSON `null`. Its `class_label` foreign key represents `y`; it must point to a class from the same dataset. A missing class is allowed for an unlabeled sample.

### Why `X` and `y` are separate

Classification uses input measurements `X` to predict a target `y`. Storing the target as another feature would let it enter the model's input array by mistake and make the feature positions depend on whether the CSV target column is present. Instead, `Dataset.metadata["target_column_name"]` records the original CSV header, `DatasetFeature` describes only `X`, and `DatasetSample.class_label` points to a `DatasetClass` row for `y`.

`DatasetClass` is a separate model because many samples share a small set of categorical outcomes. A foreign key keeps each sample's label tied to a defined class, while the dataset relationship allows different datasets to use their own class sets and names. During CSV import, the importer can skip the target header when assigning input positions, create or reuse a class row for each target value, and store the remaining row values in `feature_values`. Training code can then build `X` from those arrays and `y` from the related class names or identifiers.

Database constraints protect dataset-specific positions, class-name uniqueness, class ownership, and input-array alignment. Tests cover ownership, class uniqueness, X/y separation, missing values, immutable positions, migration behavior, and database-level integrity.

### Implementation and verification

The classification model layer was added in these steps:

1. Add `DatasetClass` with a per-dataset unique class name.
2. Add `DatasetSample.class_label` and validate that it belongs to the sample's dataset.
3. Keep only input columns in `DatasetFeature`; save the target CSV header in dataset metadata.
4. Add SQLite triggers for cross-dataset class references and target/input separation.
5. Migrate any earlier class-marked feature and its sample values into the new class relationship, removing that column from `X`.

For a small example, first set `dataset.metadata["target_column_name"]` to the CSV target header. Add only input columns as `DatasetFeature` rows; the model assigns their zero-based positions in insertion order. Create each distinct target outcome once as a `DatasetClass`. A sample with values `[13.1, null]` and class `Malignant` then represents `X = [13.1, null]` and `y = Malignant`.

Example Codex prompt:

> Refine MIL-37 for classification: add dataset-scoped classes, keep target labels in a sample foreign key, store the original target header in dataset metadata, and keep the sample JSON array limited to ordered input values. Add SQLite integrity checks, a migration for existing data, tests, and update Day_5.md.

From `backend/`, verify the migration and backend tests:

```bash
python manage.py migrate
python manage.py makemigrations --check
python manage.py test
```

From the project root, run the configured formatting and lint checks:

```bash
pre-commit run --all-files
```

## MIL-38 — CSV preview and confirmed import

Jira: [MIL-38 — Backend: Add CSV preview and confirmed import](https://george-xenogiannopoulos.atlassian.net/browse/MIL-38).

### Learning objectives

- parse a CSV upload and report useful validation errors before database writes
- separate a sample identifier, input columns `X`, and classification target `y`
- preview a dataset and its classes before confirming an import
- use an atomic transaction to avoid partially saved datasets

### Architecture

The authenticated `POST /api/ml/csv/preview/` endpoint uses the standard-library CSV reader and returns the filename, byte size, sample and feature counts, classes, and up to ten preview rows. It does not create database records. The target is suggested from common header names (or defaults to the last column); the sample identifier is suggested from common ID headers. Students can change either selection in the UI and refresh the preview.

The Machine Learning screen displays file metadata, the chosen target and identifier, classes, and a table with input values and labels in separate columns. The user must click **Confirm Import** to call `POST /api/ml/csv/import/`. That endpoint validates the file again and requires `confirm_import=true`. It stores the target header and optional identifier header in `Dataset.metadata`, keeps identifiers on `DatasetSample.sample_identifier`, and writes only input values to the sample JSON array. Empty input cells become JSON `null`; numeric input columns are converted to numbers while categorical columns remain text.

Dataset creation, feature positions, classes, and samples are written in one SQLite transaction. A failure rolls back all of them. Both endpoints require the current user's token, and imported datasets are owned by that user. CSV files are limited to 5 MB and UTF-8 text; malformed headers, duplicate columns, inconsistent row widths, and files without samples or any target class labels are rejected.

### Implementation steps

1. Add a CSV parser that checks the extension, size, encoding, header names, and row widths.
2. Resolve the selected target and optional sample ID; define input columns as all remaining headers in CSV order.
3. Return a bounded preview and class list without calling any model's create method.
4. Add the authenticated confirmation endpoint and store the target header in dataset metadata.
5. Create the dataset, classes, input features, identifiers, and X/y samples in one transaction.
6. Add backend API tests and a React test for preview followed by explicit confirmation.

Example Codex prompt:

> Implement MIL-38 as an authenticated CSV preview and confirmed import flow. Validate UTF-8 CSV headers and row widths, identify the target and sample ID, return file and dataset statistics with a bounded X/y preview, and persist nothing before confirmation. Make confirmed imports atomic, add API and UI tests, and update Day_5.md.

From `backend/`, verify migrations and backend tests:

```bash
python manage.py migrate
python manage.py makemigrations --check
python manage.py test
```

From `frontend/`, verify the CSV flow and production bundle:

```bash
npm test -- --watchAll=false --runInBand
npm run build
```

### Synthetic histology example

The repository includes [`sample_data/histology_features.csv`](sample_data/histology_features.csv), a synthetic-only 300-row dataset with 12 numeric inputs, `image_id`, `label`, and 2% missing input cells. It is generated reproducibly with `python sample_data/generate_dataset.py`. Read [`sample_data/README.md`](sample_data/README.md) before using it; its values are not clinical measurements. For classroom screenshots, keep “Synthetic” or “educational only” in the dataset name when importing.

## MIL-39 — Owner-only Dataset Explorer

Jira: [MIL-39 — Build owner-only Dataset Explorer](https://george-xenogiannopoulos.atlassian.net/browse/MIL-39).

### Learning objectives

- query only the signed-in user's datasets and return useful summary counts
- paginate sample rows without loading an entire dataset into the browser
- rebuild table headers and values from each dataset's ordered feature positions
- show missing feature values clearly and display the class label as a separate `y` column

### Architecture

The authenticated `GET /api/ml/datasets/` endpoint filters by the token's user and returns dataset name, creation date, target header, sample count, and input feature count. `GET /api/ml/datasets/<id>/` also scopes its lookup to the current owner, so an ID belonging to another account returns `404` without revealing the dataset. Both endpoints accept `page` and `page_size`; pages default to 25 rows and page size is capped at 100.

The detail response returns feature names with their zero-based `DatasetFeature.position`. Each sample's compact JSON array contains `X` values in that same order, and its `class_label` is returned separately as `y`. The React table uses the position to pair each header and value. JSON `null` and empty display values render as an em dash. Empty datasets return a normal first page with no rows and a clear message.

### Implementation steps

1. Add authenticated list and detail endpoints; filter both queries by `request.user`.
2. Count samples and assigned input features for the list without exposing other owners' rows.
3. Order detail feature names by position and fetch only one bounded sample page.
4. Return each sample's identifier, X array, and class label as separate fields.
5. Add the dataset list, details table, and page controls to the Machine Learning screen.
6. Test owner isolation, page navigation, feature/value alignment, missing values, and empty datasets.

Example Codex prompt:

> Implement MIL-39's owner-only Dataset Explorer. Add authenticated dataset list and detail APIs with bounded pagination, align sample X arrays with DatasetFeature positions, and return class labels separately. Add a simple React list and details table, clearly display missing values, cover owner isolation and pagination in tests, and update Day_5.md.

From `backend/`, verify the Explorer API and all backend behavior:

```bash
python manage.py test ml.test_explorer
python manage.py test
```

From `frontend/`, verify the Explorer UI and bundle:

```bash
npm test -- --watchAll=false --runInBand
npm run build
```

## MIL-40 — Dataset visualizations

Jira: [MIL-40 — Frontend: Add dataset visualizations](https://george-xenogiannopoulos.atlassian.net/browse/MIL-40).

### Learning objectives

- explore a numeric feature distribution with a histogram
- compare two input features with an X/Y scatter plot
- interpret class labels using a consistent legend and point colors
- handle missing, invalid, or empty values without breaking the page

### Architecture

The Dataset Explorer already protects ownership and paginates sample rows. When a user opens a dataset, the frontend loads the detail pages in small batches to prepare chart data while leaving the sample table paginated. The charts use only input features (`X`); classification labels (`y`) provide the scatter point color and legend.

The chart helpers identify numeric features across the loaded dataset. Missing values are allowed, and rows with non-numeric values are skipped in the chart that needs them. The histogram uses up to ten bins and counts all valid values. The scatter plot lets the user select X and Y independently and colors each class with a stable palette; datasets without class labels use a single “Samples” group. Empty datasets and datasets without numeric input values show a short explanation. To keep SVG rendering responsive for larger workshop datasets, scatter plots show up to 2,000 evenly spaced valid points; histogram counts still include every valid value.

The charts are drawn with accessible SVG elements, so this lesson does not add a charting dependency. Pure data-mapping helpers are tested separately from the React controls and rendering.

### Implementation steps

1. Derive numeric input features from feature positions and sample arrays.
2. Build histogram bins while ignoring missing and non-finite values.
3. Map valid X/Y pairs to points and assign each class a stable color.
4. Add feature selectors, chart axes, class legend, and empty-state messages.
5. Load chart rows across the existing paginated, owner-only detail API.
6. Test feature mapping, selector changes, class colors, unlabeled datasets, empty values, and the rendered charts.

Example Codex prompt:

> Implement MIL-40 dataset visualizations in the existing React Machine Learning workspace. Add a selectable numeric-feature histogram and a scatter plot with independent X and Y selectors. Color points consistently by classification label, handle missing and non-numeric values, and keep empty or unlabeled datasets usable. Add focused data-mapping and UI tests, update Day_5.md, and preserve the Dataset Explorer and Image Processing flows.

From `frontend/`, verify chart mapping, controls, and the production bundle:

```bash
npm test -- --watchAll=false --runInBand
npm run build
```

From `backend/`, verify the owner-scoped detail API that supplies chart data:

```bash
python manage.py test ml.test_explorer
```

## Choosing a module after login

After a successful login, the user sees two module choices:

- **Image Processing** opens the existing image upload and grayscale workflow.
- **Machine Learning** opens the CSV preview and confirmed dataset import workspace.

The **Choose Module** button returns the user to the selector. User Settings, theme and font-size controls, and Logout remain available in the authenticated application shell.

The module selector does not bypass authentication. Logging out returns the user to the login screen.

## Existing functionality

The following existing behavior remains available:

- username/password login and token-based authentication
- logout and authenticated profile requests
- viewing and editing user profile information
- saving theme and font-size preferences
- uploading an image and displaying the original and grayscale result

## Run locally

The Day 5 foundation uses the existing local development commands.

Start the backend from `backend/`:

```bash
python manage.py runserver
```

Start the frontend from `frontend/`:

```bash
npm start
```

## Tests and checks

Run the backend tests from `backend/`:

```bash
python manage.py test
```

The suite covers authentication, profile behavior, the health endpoint, grayscale image processing, ML dataset migrations, and CSV preview/import behavior.

Run the frontend tests and production build from `frontend/`:

```bash
npm test -- --watchAll=false --runInBand
npm run build
```

Run the repository formatting and lint checks from the project root:

```bash
pre-commit run --all-files
```

## Optional homework — Import multiple CSV files into one dataset

### Challenge: Import multiple CSV files into one dataset

Extend the CSV import flow so students can upload `benign.csv` and `malignant.csv` together. Each file contains one class of samples and the same input feature columns, but no target column. Infer each sample's class from the filename and save both files as one owner-owned `Dataset`.

This is an optional student exercise; its solution is not implemented in the Day 5 application.

### Learning objectives

- combine multiple source files while preserving a consistent feature order
- derive class labels from validated filenames
- reuse `DatasetClass`, `DatasetFeature`, and `DatasetSample` for one combined classification dataset
- validate all inputs before saving and use a transaction for atomic import

### Functional requirements

- Accept both CSV files in one preview/import flow: `benign.csv` and `malignant.csv`.
- Infer the class label from each filename, case-insensitively. Accept the exact basenames `benign.csv` and `malignant.csv`.
- Require both files to have the same input feature headers in the same order. Neither file contains a target column.
- Support an optional `image_id` column as the sample identifier; do not store it as an input feature.
- Preserve the existing numeric conversion and missing-value behavior for input features.
- Preview the combined sample count, feature count, source filenames, class counts, and a bounded sample of rows before confirmation.
- On explicit confirmation, create one dataset, one ordered set of `DatasetFeature` rows, the `Benign` and `Malignant` `DatasetClass` rows, and all samples with their filename-derived class labels.
- Keep authentication, owner assignment, and atomic rollback behavior.

### Acceptance criteria

- A valid pair previews as one dataset with two classes and the combined row count; preview creates no database records.
- Every sample from `benign.csv` receives the `Benign` class and every sample from `malignant.csv` receives the `Malignant` class.
- The stored input features match the shared headers and order; identifiers, missing values, and class labels remain separate from `X`.
- A single confirmed import creates one dataset with both classes and all samples. A failed import leaves no partial records.
- Missing files, unexpected filenames, mismatched headers, and malformed rows produce a clear validation message before persistence.
- Tests cover preview without writes, filename-to-class mapping, header mismatch, missing values, authentication, owner assignment, atomic rollback, and a successful combined import.

### Suggested implementation steps

1. Change the upload form to accept a pair of files while keeping the current single-file flow available.
2. Validate that both filenames map unambiguously to the supported classes.
3. Parse and validate each CSV independently, then compare the ordered input headers.
4. Convert rows into a common internal representation containing identifier, input values, and filename-derived class name.
5. Build a combined preview and class-count summary without creating model records.
6. On confirmation, create one dataset and its features, classes, and samples inside one transaction.
7. Add focused API and React tests for valid and invalid pairs, then verify the Explorer and charts using the imported dataset.

### Verification instructions

1. Prepare small `benign.csv` and `malignant.csv` files with matching `image_id` and numeric feature headers, no target column, and at least one missing feature value.
2. Preview both files and confirm the combined counts, two inferred classes, feature order, and missing-value display. Check that no dataset appears before confirmation.
3. Confirm import and inspect the single dataset in the Dataset Explorer. Verify class labels, input columns, sample IDs, pagination, histogram, and class-colored scatter plot.
4. Try an unexpected filename and a second file with reordered or missing columns. Confirm both are rejected before any records are saved.
5. Run `python manage.py test` from `backend/` and `npm test -- --watchAll=false --runInBand` from `frontend/`.

Example Codex prompt:

> Extend the Day 5 CSV importer for the optional multi-file homework: preview and import `benign.csv` and `malignant.csv` together as one authenticated dataset. Infer `DatasetClass` from each filename, require matching ordered feature headers, keep identifiers and missing values separate from X, and persist only after confirmation in one transaction. Add tests for valid pairs, invalid names and headers, owner isolation, and rollback. Do not change the existing single-file import behavior, update Day_5.md, and do not start Day 6.

## Later Day 5 work

Day 5 implementation is complete through [MIL-40](https://george-xenogiannopoulos.atlassian.net/browse/MIL-40).

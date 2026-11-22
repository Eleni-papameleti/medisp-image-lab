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

This checkpoint covers Jira tasks [MIL-36](https://george-xenogiannopoulos.atlassian.net/browse/MIL-36) and [MIL-37](https://george-xenogiannopoulos.atlassian.net/browse/MIL-37): the Django app foundation, authenticated module navigation, and initial dataset model layer.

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

## Choosing a module after login

After a successful login, the user sees two module choices:

- **Image Processing** opens the existing image upload and grayscale workflow.
- **Machine Learning** opens a simple placeholder screen for the new module.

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

The suite covers authentication, profile behavior, the health endpoint, grayscale image processing, and the ML dataset models and migration.

Run the frontend tests and production build from `frontend/`:

```bash
npm test -- --watchAll=false --runInBand
npm run build
```

Run the repository formatting and lint checks from the project root:

```bash
pre-commit run --all-files
```

## Later Day 5 work

CSV preview and import, the Dataset Explorer, and dataset visualizations are planned as separate tasks. They are not part of the MIL-37 model layer.

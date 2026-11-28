# Day 6 — Asynchronous Machine Learning Training with Celery

## Learning goals

By the end of this lesson, students should be able to:

- explain why a long-running task should not keep an HTTP request open
- distinguish Redis, which brokers messages, from a Celery worker, which executes tasks
- configure a Django project to discover and dispatch Celery tasks
- extend the existing application while keeping its SQLite database and services intact
- build and persist an owner-scoped classification training job and model artifact

## Starting point and scope

Day 6 continues from the Day 5 checkpoint and the Machine Learning module, dataset models, CSV import, Dataset Explorer, and visualizations already in that branch.

Create the implementation branch from the Day 5 checkpoint:

```bash
git switch day-5
git switch -c day-6
```

This lesson is organized around [MIL-41 — Day 6](https://george-xenogiannopoulos.atlassian.net/browse/MIL-41) and its five subtasks. Each checkpoint is committed separately with its Jira key, and this document is expanded as the corresponding feature is implemented.

The workshop focuses on one scikit-learn Random Forest classifier. Status is read through REST polling. WebSockets, Channels, live percentage progress, inference, deep learning, other algorithms, and hyperparameter optimization are out of scope.

## MIL-42 — Celery and Redis foundation

Jira: [MIL-42 — Backend: Configure Celery and Redis](https://george-xenogiannopoulos.atlassian.net/browse/MIL-42).

### Learning objectives

- explain the difference between a message broker and a worker
- load Celery configuration from Django settings
- run and inspect a worker alongside Django and React with Docker Compose

### Architecture

An HTTP request should create a small database record and enqueue a message, then return. Redis holds the queued message until a Celery worker receives it. The worker executes the Python task independently of the request process.

The Django backend and worker use the same backend image, source mount, SQLite database file, and (for model artifacts) Django storage directory. The worker runs with concurrency one so two training tasks do not write to SQLite at the same time. Redis is reachable only on the internal Compose network; no host port is published.

Celery is initialized in `backend/medisp_image_lab/celery.py`, imported by the project package, and configured from Django settings with the `CELERY_` prefix. Tasks are discovered from installed Django apps. The `ml.celery_health_check` task is a small task used to verify the queue before model training exists.

### Implementation steps

1. Add Celery with its Redis transport to `backend/requirements.txt`.
2. Create the Celery application, load Django settings, and enable task autodiscovery.
3. Read the broker URL from `CELERY_BROKER_URL`; keep a local Redis default for non-Compose development.
4. Add an internal Redis service and a single-concurrency Celery worker to `docker-compose.yml`.
5. Share the `backend/` mount between the web and worker services so they use the same SQLite and media files.
6. Add a small health-check task and configuration/task tests.
7. Document the service start-up, worker logs, ping check, and a queued task round trip.

### Local development

Start Redis locally, then run Django and the Celery worker in separate terminals from `backend/`:

```bash
export CELERY_BROKER_URL=redis://127.0.0.1:6379/0
python manage.py runserver
```

```bash
cd backend
export CELERY_BROKER_URL=redis://127.0.0.1:6379/0
celery -A medisp_image_lab worker --loglevel=INFO --concurrency=1
```

### Docker Compose verification

From the repository root:

```bash
docker compose config
docker compose up --build -d
docker compose logs --tail=50 worker
docker compose exec worker celery -A medisp_image_lab inspect ping
```

Submit the sample task from the backend container and wait for its result:

```bash
docker compose exec backend python manage.py shell -c "from ml.tasks import celery_health_check; result = celery_health_check.delay(); print(result.id, result.get(timeout=10))"
```

Expected task result: `celery worker ready`. A healthy worker log includes `ready`, and `inspect ping` should report a `pong` response.

### Testing

From `backend/`:

```bash
python manage.py test ml.test_celery
python manage.py test
```

The unit test executes the health-check task directly to verify task registration and return behavior. The Compose round trip above verifies that the message actually passes through Redis and a running worker.

## MIL-43 — TrainingJob and TrainedModel

Jira: [MIL-43 — Backend: Add TrainingJob and TrainedModel models](https://george-xenogiannopoulos.atlassian.net/browse/MIL-43).

### Learning objectives

- represent background work as a durable database record
- separate the SQLite model row from the serialized model file
- retain the dataset's input feature schema so a model can later validate new samples

### Architecture

`TrainingJob` records the request and its lifecycle. Its owner is derived from `job.dataset.owner`, so the dataset remains the single source of truth for ownership. The four states are `PENDING`, `RUNNING`, `COMPLETED`, and `FAILED`; metrics and validated error text are stored as JSON and text fields.

`TrainedModel` has a one-to-one relationship to a job. Its `FileField` stores a path handled by Django's configured storage, while SQLite stores only the file name/path and metadata. A unique generated artifact path prevents one training run from overwriting another. The metadata keeps the ordered feature schema and class information for later use.

### Implementation steps

1. Add `TrainingJob` and `TrainedModel` to `backend/ml/models.py` without changing the Day 5 dataset models.
2. Add a `FileField` upload path that uses dataset/job IDs and a generated unique filename, never a user-provided path.
3. Configure `MEDIA_ROOT` and `MEDIA_URL`; use Django storage APIs to save and open artifacts.
4. Create the additive migration and retain the current SQLite file.
5. Test status defaults, dataset ownership, one-to-one constraints, schema metadata, and storage-backed file reads.

### Verification

From `backend/`:

```bash
python manage.py makemigrations --check
python manage.py migrate
python manage.py test ml.test_training_models
```

The file storage test uses a temporary media directory and verifies that the artifact can be opened from storage while the model row retains only its storage name and JSON metadata.

## MIL-44 — Classification training pipeline

Jira: [MIL-44 — Backend: Implement classification training pipeline](https://george-xenogiannopoulos.atlassian.net/browse/MIL-44).

### Learning objectives

- reconstruct `X` and `y` from the normalized Day 5 models
- understand why imputers and estimators belong in one scikit-learn `Pipeline`
- prevent data leakage by fitting preprocessing only on the training partition
- evaluate a classifier using held-out rows and class-aware metrics

### Architecture

`ml/training.py` reads input features in `DatasetFeature.position` order, takes target labels from `DatasetSample.class_label`, and excludes unlabeled rows. Day 6 accepts numeric input features; unsupported text, malformed arrays, and non-finite values produce explicit validation errors.

A seeded 75/25 split uses `random_state=42` and stratifies by label. If each class cannot be represented in both partitions, the pipeline stops with an explanation that more examples are needed for meaningful evaluation. A scikit-learn `Pipeline` fits a median `SimpleImputer` and then a `RandomForestClassifier`; the imputer sees only training rows. Binary metrics use the lexicographically last class name as the positive class and record that choice. Multiclass metrics use macro averaging. The response also records the confusion matrix, class names/counts, and partition sample counts.

The Celery task serializes the complete fitted pipeline with joblib and saves it using `TrainedModel.model_file`. It marks a job complete only after both the database record and artifact have been saved. If saving fails, it removes a newly written artifact where possible and marks the job failed.

### Implementation steps

1. Add pinned scikit-learn and joblib dependencies.
2. Rebuild `X` from ordered numeric feature values and `y` from the related class; skip unlabeled samples.
3. Validate the schema, numeric values, class count, and sample counts before splitting.
4. Split reproducibly and stratify only when each class can appear in both partitions.
5. Put median imputation and the Random Forest in a single pipeline and fit it only on the training set.
6. Calculate accuracy, precision, recall, F1, confusion matrix, per-class counts, and split sizes.
7. Save the fitted pipeline through Django storage and record the ordered schema and class details.
8. Test missing values, split reproducibility, feature order, validation errors, metrics, and artifact persistence.

### Verification

From `backend/`:

```bash
python manage.py test ml.test_training_pipeline
python manage.py test ml.test_training_models
```

The synthetic `sample_data/histology_features.csv` dataset has enough examples per class and includes missing numeric cells, making it useful for the complete classroom run. Do not use its synthetic values as clinical data.

## MIL-45 — Asynchronous training REST API

Jira: [MIL-45 — Backend: Add asynchronous training API](https://george-xenogiannopoulos.atlassian.net/browse/MIL-45).

### Learning objectives

- compare a synchronous HTTP request with queued background work
- follow a job through `PENDING`, `RUNNING`, and a terminal state
- scope job status and model files to the dataset owner
- understand why a response should not claim success until both metrics and the artifact are saved

### Architecture and endpoints

The training request validates ownership, algorithm, and the small hyperparameter allowlist; creates a `PENDING` row; and dispatches `train_classification_job.delay(job_id)`. It returns HTTP `202` and the job record while the Celery worker fits the model. A broker failure marks the record `FAILED` and returns a clear `503` response.

| Method and path | Purpose |
| --- | --- |
| `POST /api/ml/training-jobs/` | Queue training for an owned dataset; accepts `dataset_id`, `algorithm`, and optional `hyperparameters`. |
| `GET /api/ml/training-jobs/` | List the authenticated user's jobs, newest first, with bounded pagination. |
| `GET /api/ml/training-jobs/<id>/` | Poll one owned job and read its state, metrics, error, and model metadata. |
| `GET /api/ml/training-jobs/<id>/download/` | Stream the owner's saved `.joblib` artifact. |

All four endpoints use the application's existing DRF token authentication. The API filters jobs by `dataset__owner`; a job ID or artifact belonging to another account is treated as not found. Downloads read through the model's Django storage field and never return a local filesystem path.

The worker marks the job `RUNNING`, performs validation and training, then saves the artifact and metrics before setting `COMPLETED`. Validation errors are returned on the job; unexpected failures are logged server-side and shown as a safe retry message. No task performs fitting in the request process, and no socket or percentage-progress channel is used.

### Implementation steps

1. Add owner-filtered list, create, and detail views for TrainingJob.
2. Validate that the selected dataset belongs to the signed-in user and that Random Forest parameters are supported and bounded.
3. Create the job and enqueue the Celery task; store the returned task identifier without overwriting state changes made by a fast worker.
4. Handle queue failures as a persisted `FAILED` state rather than leaving a misleading pending job.
5. Poll the job detail resource for status and result data.
6. Stream the model through an authenticated, owner-scoped download endpoint.
7. Test authentication, access isolation, dispatch, worker success/failure, broker failure, and file downloads.

### Verification

From `backend/`:

```bash
python manage.py test ml.test_training_api
python manage.py test ml.test_training_pipeline
```

For an end-to-end run, start Docker Compose and create an account and dataset using the existing UI. Submit a training request, poll its returned ID, confirm the job reaches a terminal state, and download the artifact. Repeat the status and download requests as a different user; they should not reveal the job or file.

## MIL-46 — React asynchronous training UI

Jira: [MIL-46 — Frontend: Add asynchronous training UI](https://george-xenogiannopoulos.atlassian.net/browse/MIL-46).

### Learning objectives

- connect a React form to an authenticated REST API
- represent a background task as a user-visible state machine
- poll a status resource until the task reaches a terminal state
- present held-out evaluation results and retrieve a protected file

### User flow

The Machine Learning module now keeps the CSV preview/import flow and Dataset Explorer, and adds a training panel. A signed-in user selects one of their imported datasets, chooses the only Day 6 classifier (Random Forest), and starts a job. The panel displays `PENDING` and `RUNNING` states while polling the job detail endpoint every two seconds. Polling stops at `COMPLETED` or `FAILED` and when the panel unmounts.

On completion, the panel shows accuracy, precision, recall, F1, sample counts, the binary positive class or macro averaging, and a confusion matrix. It also shows the saved model and downloads it through the authenticated API. Previous jobs are listed so a student can reopen a result. Errors from queue submission, status polling, and model download are shown in the panel. This lesson uses REST polling only; it does not add sockets or percentage progress.

### Implementation steps

1. Add the training panel beside CSV import and the existing Dataset Explorer.
2. Load the owner-scoped job history and submit a Random Forest request with the existing token.
3. Poll the returned job ID and stop polling after success, failure, or unmount.
4. Display metrics, class-aware evaluation details, confusion matrix, and failure information.
5. Download the model with the authenticated endpoint and preserve the existing dataset visualizations.
6. Test submission, polling, evaluation display, authenticated download, and queue errors.

### Verification

From `frontend/`:

```bash
npm test -- --watchAll=false
npm run build
```

From the repository root, run the application with Docker Compose, sign in, import the synthetic feature CSV, select it in the training panel, and start training. Confirm that the job completes, metrics and confusion matrix appear, and the model downloads. Open the same saved job from history to inspect it again.

### Student homework

Add an authenticated inference endpoint that loads a saved `.joblib` pipeline and predicts labels for new feature rows. Use the input feature schema stored in `TrainedModel.metadata` to validate and order incoming values. Add API tests for valid input, invalid schemas, missing models, and owner-scoped access. The Day 6 implementation intentionally stops at saving and downloading trained models; it does not implement inference.

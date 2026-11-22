# Day 5 - Introduce the Machine Learning Module

## Learning goals

By the end of this milestone, students should be able to:

- explain how a Django project can be organized into feature modules
- add and register a Django app named `ml`
- present a module choice after a user signs in
- preserve existing application behavior while adding a new module
- use frontend and backend regression tests to protect existing features

## Day 5 scope

Day 5 starts a Machine Learning area in MedISP Image Lab while keeping the existing Image Processing application working.

This checkpoint covers Jira task [MIL-36](https://george-xenogiannopoulos.atlassian.net/browse/MIL-36): the Django app foundation and authenticated module navigation.

## Django app foundation

The backend now contains an `ml` Django app registered in `INSTALLED_APPS`.

The app is intentionally a scaffold at this stage. It does not yet contain dataset models, import endpoints, or visualization APIs. SQLite remains the project's database.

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

The suite covers authentication, profile behavior, the health endpoint, and grayscale image processing.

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

Dataset models, CSV preview and import, the Dataset Explorer, and dataset visualizations are planned as separate tasks. They are not part of this module foundation checkpoint.

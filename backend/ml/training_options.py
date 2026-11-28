"""Validation for the small, explicit Random Forest option set."""


class TrainingValidationError(ValueError):
    """A dataset or training option cannot produce a valid model."""


DEFAULT_HYPERPARAMETERS = {
    "n_estimators": 100,
    "max_depth": None,
    "min_samples_split": 2,
    "min_samples_leaf": 1,
    "class_weight": None,
}
ALLOWED_HYPERPARAMETERS = frozenset(DEFAULT_HYPERPARAMETERS)


def normalize_hyperparameters(hyperparameters):
    """Validate the small set of Random Forest settings exposed in Day 6."""
    if not isinstance(hyperparameters, dict):
        raise TrainingValidationError("Hyperparameters must be an object.")

    unknown = set(hyperparameters) - ALLOWED_HYPERPARAMETERS
    if unknown:
        names = ", ".join(sorted(unknown))
        raise TrainingValidationError(f"Unsupported Random Forest option(s): {names}.")

    values = {**DEFAULT_HYPERPARAMETERS, **hyperparameters}
    for name, minimum, maximum in (
        ("n_estimators", 10, 500),
        ("min_samples_split", 2, 20),
        ("min_samples_leaf", 1, 20),
    ):
        value = values[name]
        if isinstance(value, bool) or not isinstance(value, int):
            raise TrainingValidationError(f"{name} must be a whole number.")
        if not minimum <= value <= maximum:
            raise TrainingValidationError(
                f"{name} must be between {minimum} and {maximum}."
            )

    max_depth = values["max_depth"]
    if max_depth is not None and (
        isinstance(max_depth, bool)
        or not isinstance(max_depth, int)
        or not 1 <= max_depth <= 50
    ):
        raise TrainingValidationError(
            "max_depth must be null or an integer from 1 to 50."
        )

    if values["class_weight"] not in (None, "balanced"):
        raise TrainingValidationError("class_weight must be null or 'balanced'.")
    return values

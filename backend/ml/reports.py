"""HTML reports for completed machine learning training jobs."""

from html import escape

from django.utils import timezone

from .models import TrainedModel


def _text(value):
    """Return a safe text representation for an HTML report cell."""
    if value is None or value == "":
        return "—"
    return escape(str(value))


def _timestamp(value):
    if value is None:
        return "—"
    return escape(timezone.localtime(value).strftime("%Y-%m-%d %H:%M %Z"))


def _table(headers, rows):
    header_html = "".join(f'<th scope="col">{_text(item)}</th>' for item in headers)
    row_html = "".join(
        "<tr>" + "".join(f"<td>{_text(value)}</td>" for value in row) + "</tr>"
        for row in rows
    )
    if not row_html:
        row_html = f'<tr><td colspan="{len(headers)}">No data available.</td></tr>'
    return (
        f"<table><thead><tr>{header_html}</tr></thead>"
        f"<tbody>{row_html}</tbody></table>"
    )


def render_training_report(job):
    """Render a self-contained, printable report for a completed training job."""
    metrics = job.metrics if isinstance(job.metrics, dict) else {}
    try:
        model = job.trained_model
    except TrainedModel.DoesNotExist:
        model = None
    metadata = model.metadata if model and isinstance(model.metadata, dict) else {}

    metric_rows = []
    for key, label in (
        ("accuracy", "Accuracy"),
        ("precision", "Precision"),
        ("recall", "Recall"),
        ("f1_score", "F1 score"),
    ):
        value = metrics.get(key)
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            metric_rows.append((label, f"{value:.3f} ({value:.1%})"))
        else:
            metric_rows.append((label, "—"))

    classes = metrics.get("class_names")
    matrix = metrics.get("confusion_matrix")
    if not isinstance(classes, list):
        classes = []
    if not isinstance(matrix, list):
        matrix = []
    confusion_rows = []
    for index, class_name in enumerate(classes):
        values = (
            matrix[index]
            if index < len(matrix) and isinstance(matrix[index], list)
            else []
        )
        confusion_rows.append(
            [
                class_name,
                *[
                    values[column] if column < len(values) else "—"
                    for column in range(len(classes))
                ],
            ]
        )

    class_counts = metrics.get("class_counts")
    if isinstance(class_counts, dict):
        class_rows = sorted(class_counts.items(), key=lambda item: str(item[0]))
    else:
        class_rows = []

    feature_schema = metadata.get("feature_schema", [])
    feature_rows = (
        [
            (
                item.get("position", index),
                item.get("name", ""),
                item.get("type", "numeric"),
            )
            for index, item in enumerate(feature_schema)
            if isinstance(item, dict)
        ]
        if isinstance(feature_schema, list)
        else []
    )

    hyperparameters = (
        job.hyperparameters if isinstance(job.hyperparameters, dict) else {}
    )
    hyperparameter_rows = sorted(hyperparameters.items(), key=lambda item: str(item[0]))
    positive_class = metrics.get("positive_class")
    averaging = metrics.get("averaging")
    metric_note = (
        f"Binary metrics; positive class: {_text(positive_class)}"
        if averaging == "binary"
        else f"{_text(averaging or 'Macro')} averaged metrics"
    )

    return f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Training report — Job {job.pk}</title>
  <style>
    :root {{
      color-scheme: light;
      font-family: Arial, sans-serif;
      color: #17212b;
    }}
    body {{ margin: 0; background: #f2f5f7; }}
    main {{ max-width: 900px; margin: 32px auto; padding: 36px; background: #fff; }}
    h1 {{ margin: 0 0 8px; color: #0f4c5c; }}
    h2 {{
      margin: 28px 0 10px;
      padding-bottom: 6px;
      border-bottom: 1px solid #d3dde7;
    }}
    p, td, th {{ line-height: 1.45; }}
    .subtitle, .note {{ color: #596775; }}
    .summary {{
      display: grid;
      grid-template-columns: repeat(2, minmax(0, 1fr));
      gap: 10px 24px;
    }}
    .summary p {{ margin: 4px 0; }}
    table {{ width: 100%; border-collapse: collapse; margin: 10px 0 18px; }}
    th, td {{
      padding: 9px 10px;
      border: 1px solid #d3dde7;
      text-align: left;
      overflow-wrap: anywhere;
    }}
    th {{ background: #eef4f6; }}
    .actions {{ margin-bottom: 20px; }}
    .actions button {{
      padding: 9px 14px;
      border: 1px solid #0f766e;
      border-radius: 7px;
      background: #0f766e;
      color: white;
      cursor: pointer;
    }}
    @media print {{
      body {{ background: white; }}
      main {{ max-width: none; margin: 0; padding: 0; }}
      .actions {{ display: none; }}
      h2 {{ break-after: avoid; }}
      table {{ break-inside: avoid; }}
    }}
    @media (max-width: 600px) {{
      main {{ margin: 0; padding: 20px; }}
      .summary {{ grid-template-columns: 1fr; }}
    }}
  </style>
</head>
<body>
  <main>
    <div class="actions">
      <button type="button" onclick="window.print()">Print / Save as PDF</button>
    </div>
    <h1>Machine learning training report</h1>
    <p class="subtitle">
      {_text(job.dataset.name)} · Job #{job.pk} ·
      {_text(job.algorithm.replace('_', ' ').title())}
    </p>

    <h2>Run details</h2>
    <div class="summary">
      <p><strong>Status:</strong> {_text(job.status)}</p>
      <p><strong>Target column:</strong> {_text(job.dataset.target_column_name)}</p>
      <p><strong>Created:</strong> {_timestamp(job.created_at)}</p>
      <p><strong>Started:</strong> {_timestamp(job.started_at)}</p>
      <p><strong>Completed:</strong> {_timestamp(job.completed_at)}</p>
      <p>
        <strong>Training samples:</strong>
        {_text(metrics.get('training_sample_count'))}
      </p>
      <p><strong>Test samples:</strong> {_text(metrics.get('test_sample_count'))}</p>
    </div>

    <h2>Evaluation metrics</h2>
    {_table(('Metric', 'Result'), metric_rows)}
    <p class="note">{metric_note}</p>

    <h2>Confusion matrix</h2>
    <p class="note">Rows are actual classes; columns are predicted classes.</p>
    {_table(('Actual class / predicted', *classes), confusion_rows)}

    <h2>Class distribution</h2>
    {_table(('Class', 'Labeled samples'), class_rows)}

    <h2>Input features</h2>
    {_table(('Position', 'Feature', 'Type'), feature_rows)}

    <h2>Training parameters</h2>
    {_table(('Parameter', 'Value'), hyperparameter_rows)}
    <p class="note">
      Evaluation split: {_text(metadata.get('test_size'))};
      random state: {_text(metadata.get('random_state'))}.
    </p>
  </main>
</body>
</html>"""

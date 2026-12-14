import { useCallback, useEffect, useMemo, useState } from "react";

const POLL_INTERVAL_MS = 2000;
const TERMINAL_STATUSES = new Set(["COMPLETED", "FAILED"]);

function metricValue(value) {
  return value !== null && value !== undefined && Number.isFinite(Number(value))
    ? Number(value).toFixed(3)
    : "—";
}

function upsertJob(jobs, job) {
  if (!job) {
    return jobs;
  }
  return [job, ...jobs.filter((item) => item.id !== job.id)];
}

function TrainingPanel({ datasets, token }) {
  const [trainingDatasets, setTrainingDatasets] = useState(datasets);
  const [datasetId, setDatasetId] = useState("");
  const [jobs, setJobs] = useState([]);
  const [activeJob, setActiveJob] = useState(null);
  const [isLoadingJobs, setIsLoadingJobs] = useState(false);
  const [isLoadingDatasets, setIsLoadingDatasets] = useState(false);
  const [isStarting, setIsStarting] = useState(false);
  const [isDownloading, setIsDownloading] = useState(false);
  const [isDownloadingReport, setIsDownloadingReport] = useState(false);
  const [error, setError] = useState("");

  const authHeaders = useMemo(
    () => (token ? { Authorization: `Token ${token}` } : {}),
    [token]
  );

  useEffect(() => {
    let cancelled = false;
    const loadAllDatasets = async () => {
      setIsLoadingDatasets(true);
      try {
        const firstResponse = await fetch("/api/ml/datasets/?page=1&page_size=100", {
          headers: authHeaders,
        });
        const firstPage = await firstResponse.json();
        if (!firstResponse.ok) {
          throw new Error(firstPage.error || "Could not load imported datasets.");
        }

        const pageNumbers = Array.from(
          { length: Math.max(0, (firstPage.pages || 1) - 1) },
          (_, index) => index + 2
        );
        const otherResponses = await Promise.all(
          pageNumbers.map((page) => fetch(`/api/ml/datasets/?page=${page}&page_size=100`, {
            headers: authHeaders,
          }))
        );
        const otherPages = await Promise.all(otherResponses.map((response) => response.json()));
        const failedPage = otherPages.find((page, index) => !otherResponses[index].ok);
        if (failedPage) {
          throw new Error(failedPage.error || "Could not load imported datasets.");
        }
        if (!cancelled) {
          setTrainingDatasets([
            ...(firstPage.results || []),
            ...otherPages.flatMap((page) => page.results || []),
          ]);
        }
      } catch (loadError) {
        if (!cancelled) {
          setError(loadError.message || "Could not load imported datasets.");
        }
      } finally {
        if (!cancelled) {
          setIsLoadingDatasets(false);
        }
      }
    };

    if (token) {
      loadAllDatasets();
    }
    return () => {
      cancelled = true;
    };
  }, [authHeaders, datasets, token]);

  useEffect(() => {
    if (!datasetId && trainingDatasets.length > 0) {
      setDatasetId(String(trainingDatasets[0].id));
    }
  }, [datasetId, trainingDatasets]);

  useEffect(() => {
    let cancelled = false;
    const loadJobs = async () => {
      setIsLoadingJobs(true);
      setError("");
      try {
        const response = await fetch("/api/ml/training-jobs/", {
          headers: authHeaders,
        });
        const data = await response.json();
        if (!response.ok) {
          throw new Error(data.error || "Could not load previous training jobs.");
        }
        if (!cancelled) {
          setJobs(data.results || []);
        }
      } catch (loadError) {
        if (!cancelled) {
          setError(loadError.message || "Could not load previous training jobs.");
        }
      } finally {
        if (!cancelled) {
          setIsLoadingJobs(false);
        }
      }
    };

    if (token) {
      loadJobs();
    }
    return () => {
      cancelled = true;
    };
  }, [authHeaders, token]);

  const refreshJob = useCallback(async (jobId) => {
    const response = await fetch(`/api/ml/training-jobs/${jobId}/`, {
      headers: authHeaders,
    });
    const data = await response.json();
    if (!response.ok) {
      throw new Error(data.error || "Could not refresh this training job.");
    }
    return data;
  }, [authHeaders]);

  useEffect(() => {
    if (!activeJob || TERMINAL_STATUSES.has(activeJob.status) || !token) {
      return undefined;
    }

    let cancelled = false;
    const poll = async () => {
      try {
        const updatedJob = await refreshJob(activeJob.id);
        if (!cancelled) {
          setActiveJob(updatedJob);
          setJobs((current) => upsertJob(current, updatedJob));
          setError("");
        }
      } catch (pollError) {
        if (!cancelled) {
          setError(pollError.message || "Could not refresh the training status.");
        }
      }
    };

    const intervalId = setInterval(poll, POLL_INTERVAL_MS);
    poll();
    return () => {
      cancelled = true;
      clearInterval(intervalId);
    };
  }, [activeJob?.id, activeJob?.status, refreshJob, token]);

  const handleStartTraining = async () => {
    if (!datasetId) {
      return;
    }
    setIsStarting(true);
    setError("");
    try {
      const response = await fetch("/api/ml/training-jobs/", {
        method: "POST",
        headers: {
          ...authHeaders,
          "Content-Type": "application/json",
        },
        body: JSON.stringify({
          dataset_id: Number(datasetId),
          algorithm: "random_forest",
        }),
      });
      const data = await response.json();
      if (data.job) {
        setActiveJob(data.job);
        setJobs((current) => upsertJob(current, data.job));
      }
      if (!response.ok) {
        throw new Error(data.error || "Could not start model training.");
      }
      setActiveJob(data);
      setJobs((current) => upsertJob(current, data));
    } catch (startError) {
      setError(startError.message || "Could not start model training.");
    } finally {
      setIsStarting(false);
    }
  };

  const handleOpenJob = async (jobId) => {
    setError("");
    try {
      const job = await refreshJob(jobId);
      setActiveJob(job);
      setJobs((current) => upsertJob(current, job));
    } catch (openError) {
      setError(openError.message || "Could not open this training job.");
    }
  };

  const handleDownload = async () => {
    if (!activeJob?.trained_model?.download_url) {
      return;
    }
    setIsDownloading(true);
    setError("");
    try {
      const response = await fetch(activeJob.trained_model.download_url, {
        headers: authHeaders,
      });
      if (!response.ok) {
        const data = await response.json().catch(() => ({}));
        throw new Error(data.error || "Could not download this model.");
      }
      const blob = await response.blob();
      const objectUrl = URL.createObjectURL(blob);
      const link = document.createElement("a");
      link.href = objectUrl;
      link.download = `trained-model-${activeJob.id}.joblib`;
      document.body.appendChild(link);
      link.click();
      link.remove();
      URL.revokeObjectURL(objectUrl);
    } catch (downloadError) {
      setError(downloadError.message || "Could not download this model.");
    } finally {
      setIsDownloading(false);
    }
  };

  const handleDownloadReport = async () => {
    if (!activeJob?.id || activeJob.status !== "COMPLETED") {
      return;
    }
    setIsDownloadingReport(true);
    setError("");
    try {
      const response = await fetch(
        `/api/ml/training-jobs/${activeJob.id}/report/`,
        { headers: authHeaders }
      );
      if (!response.ok) {
        const data = await response.json().catch(() => ({}));
        throw new Error(data.error || "Could not create this training report.");
      }
      const blob = await response.blob();
      const objectUrl = URL.createObjectURL(blob);
      const link = document.createElement("a");
      link.href = objectUrl;
      link.download = `training-report-${activeJob.id}.html`;
      document.body.appendChild(link);
      link.click();
      link.remove();
      URL.revokeObjectURL(objectUrl);
    } catch (reportError) {
      setError(reportError.message || "Could not create this training report.");
    } finally {
      setIsDownloadingReport(false);
    }
  };

  const metrics = activeJob?.metrics || {};
  const classes = metrics.class_names || [];
  const matrix = metrics.confusion_matrix || [];

  return (
    <section className="training-panel" aria-labelledby="training-panel-title">
      <div className="training-panel-heading">
        <div>
          <h3 id="training-panel-title">Train a classifier</h3>
          <p className="muted-text">
            Training runs in a Celery worker. Missing numeric values are imputed;
            Day 6 supports numeric input features.
          </p>
        </div>
      </div>

      {error && <p className="error-text" role="alert">{error}</p>}

      <div className="training-controls">
        <label className="csv-field">
          Dataset
          <select
            aria-label="Training dataset"
            value={datasetId}
            onChange={(event) => setDatasetId(event.target.value)}
            disabled={trainingDatasets.length === 0 || isLoadingDatasets || isStarting}
          >
            <option value="">Select an imported dataset</option>
            {trainingDatasets.map((dataset) => (
              <option key={dataset.id} value={dataset.id}>{dataset.name}</option>
            ))}
          </select>
        </label>
        <label className="csv-field">
          Classifier
          <select aria-label="Classifier" value="random_forest" disabled>
            <option value="random_forest">Random Forest</option>
          </select>
        </label>
        <button
          type="button"
          onClick={handleStartTraining}
          disabled={!datasetId || trainingDatasets.length === 0 || isStarting}
        >
          {isStarting ? "Starting training..." : "Start training"}
        </button>
      </div>

      {isLoadingDatasets ? (
        <p className="status-text">Loading imported datasets...</p>
      ) : trainingDatasets.length === 0 ? (
        <p className="muted-text">Import a dataset before starting training.</p>
      ) : null}

      {activeJob && (
        <article className="training-result-card" aria-live="polite">
          <div className="training-result-heading">
            <div>
              <h4>Training job #{activeJob.id}</h4>
              <p className="muted-text">
                {activeJob.dataset_name} · {activeJob.algorithm === "random_forest"
                  ? "Random Forest"
                  : activeJob.algorithm}
              </p>
            </div>
            <span className={`training-status training-status-${activeJob.status?.toLowerCase()}`}>
              {activeJob.status}
            </span>
          </div>

          {activeJob.status === "PENDING" && (
            <p className="status-text" role="status">Waiting for a training worker...</p>
          )}
          {activeJob.status === "RUNNING" && (
            <p className="status-text" role="status">Training is running...</p>
          )}
          {activeJob.status === "FAILED" && (
            <p className="error-text" role="alert">
              {activeJob.error_message || "Training failed. Try again with a valid dataset."}
            </p>
          )}

          {activeJob.status === "COMPLETED" && (
            <>
              <div className="training-metric-grid">
                <div><span>Accuracy</span><strong>{metricValue(metrics.accuracy)}</strong></div>
                <div><span>Precision</span><strong>{metricValue(metrics.precision)}</strong></div>
                <div><span>Recall</span><strong>{metricValue(metrics.recall)}</strong></div>
                <div><span>F1 score</span><strong>{metricValue(metrics.f1_score)}</strong></div>
              </div>
              <p className="muted-text">
                {metrics.averaging === "binary"
                  ? `Binary metrics · positive class: ${metrics.positive_class}`
                  : "Macro-averaged metrics"}
                {metrics.training_sample_count !== undefined && (
                  <> · {metrics.training_sample_count} training / {metrics.test_sample_count} test samples</>
                )}
              </p>

              {classes.length > 0 && matrix.length > 0 && (
                <div className="training-confusion-wrap">
                  <h5>Confusion matrix</h5>
                  <table className="training-confusion-table">
                    <thead>
                      <tr>
                        <th>Actual / predicted</th>
                        {classes.map((className) => <th key={className}>{className}</th>)}
                      </tr>
                    </thead>
                    <tbody>
                      {classes.map((className, rowIndex) => (
                        <tr key={className}>
                          <th scope="row">{className}</th>
                          {classes.map((predictedClass, columnIndex) => (
                            <td key={predictedClass}>
                              {matrix[rowIndex]?.[columnIndex] ?? 0}
                            </td>
                          ))}
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}

              <div className="training-report-download">
                <div>
                  <strong>Training results report</strong>
                  <p className="muted-text">
                    Download a printable HTML report with metrics, class counts,
                    input features, and training settings.
                  </p>
                </div>
                <button
                  type="button"
                  onClick={handleDownloadReport}
                  disabled={isDownloadingReport}
                >
                  {isDownloadingReport ? "Preparing report..." : "Download report"}
                </button>
              </div>

              {activeJob.trained_model && (
                <div className="training-model-download">
                  <div>
                    <strong>{activeJob.trained_model.name}</strong>
                    <p className="muted-text">Saved trained model (.joblib)</p>
                  </div>
                  <button type="button" onClick={handleDownload} disabled={isDownloading}>
                    {isDownloading ? "Preparing download..." : "Download model"}
                  </button>
                </div>
              )}
            </>
          )}
        </article>
      )}

      <div className="training-history">
        <h4>Previous training jobs</h4>
        {isLoadingJobs ? (
          <p className="status-text">Loading training history...</p>
        ) : jobs.length === 0 ? (
          <p className="muted-text">No training jobs yet.</p>
        ) : (
          <div className="training-job-list">
            {jobs.map((job) => (
              <article className="training-job-row" key={job.id}>
                <div>
                  <strong>{job.dataset_name}</strong>
                  <span className="muted-text">Job #{job.id} · {job.status}</span>
                </div>
                <button type="button" onClick={() => handleOpenJob(job.id)}>
                  View job
                </button>
              </article>
            ))}
          </div>
        )}
      </div>
    </section>
  );
}

export default TrainingPanel;

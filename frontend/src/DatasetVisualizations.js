import { useMemo, useState } from "react";

import { buildHistogram, buildScatterPlot, getNumericFeatures } from "./visualizations";

const CHART_WIDTH = 640;
const CHART_HEIGHT = 300;
const SCATTER_MARGINS = { top: 20, right: 24, bottom: 48, left: 56 };

function formatTick(value) {
  return Number(value.toPrecision(4)).toString();
}

function Histogram({ data, featureName }) {
  const plot = { x: 52, y: 18, width: 560, height: 220 };
  const binWidth = data.bins.length ? plot.width / data.bins.length : 0;

  return (
    <svg
      className="visualization-chart"
      viewBox={`0 0 ${CHART_WIDTH} ${CHART_HEIGHT}`}
      role="img"
      aria-label={`Histogram of ${featureName}`}
    >
      <line x1={plot.x} y1={plot.y + plot.height} x2={plot.x + plot.width} y2={plot.y + plot.height} />
      <line x1={plot.x} y1={plot.y} x2={plot.x} y2={plot.y + plot.height} />
      {data.bins.map((bin, index) => {
        const barHeight = data.maximumCount
          ? (bin.count / data.maximumCount) * plot.height
          : 0;
        return (
          <g key={index}>
            <rect
              x={plot.x + index * binWidth + 2}
              y={plot.y + plot.height - barHeight}
              width={Math.max(0, binWidth - 4)}
              height={barHeight}
              rx="2"
              className="histogram-bar"
            >
              <title>{`${formatTick(bin.minimum)}–${formatTick(bin.maximum)}: ${bin.count} samples`}</title>
            </rect>
          </g>
        );
      })}
      <text x={plot.x + plot.width / 2} y="282" textAnchor="middle">{featureName} values</text>
      <text x="16" y={plot.y + plot.height / 2} textAnchor="middle" transform={`rotate(-90 16 ${plot.y + plot.height / 2})`}>
        Samples
      </text>
      {data.bins.length > 0 && (
        <>
          <text x={plot.x} y="256" textAnchor="start">{formatTick(data.bins[0].minimum)}</text>
          <text x={plot.x + plot.width} y="256" textAnchor="end">
            {formatTick(data.bins[data.bins.length - 1].maximum)}
          </text>
        </>
      )}
    </svg>
  );
}

function ScatterPlot({ data, xFeature, yFeature }) {
  const plot = {
    x: SCATTER_MARGINS.left,
    y: SCATTER_MARGINS.top,
    width: CHART_WIDTH - SCATTER_MARGINS.left - SCATTER_MARGINS.right,
    height: CHART_HEIGHT - SCATTER_MARGINS.top - SCATTER_MARGINS.bottom,
  };
  const xValues = data.points.map((point) => point.x);
  const yValues = data.points.map((point) => point.y);
  const xMin = xValues.reduce((minimum, value) => Math.min(minimum, value), xValues[0]);
  const xMax = xValues.reduce((maximum, value) => Math.max(maximum, value), xValues[0]);
  const yMin = yValues.reduce((minimum, value) => Math.min(minimum, value), yValues[0]);
  const yMax = yValues.reduce((maximum, value) => Math.max(maximum, value), yValues[0]);
  const xRange = xMax - xMin || 1;
  const yRange = yMax - yMin || 1;
  const xScale = (value) => plot.x + ((value - xMin) / xRange) * plot.width;
  const yScale = (value) => plot.y + plot.height - ((value - yMin) / yRange) * plot.height;

  return (
    <>
      <svg
        className="visualization-chart"
        viewBox={`0 0 ${CHART_WIDTH} ${CHART_HEIGHT}`}
        role="img"
        aria-label={`Scatter plot of ${xFeature.name} by ${yFeature.name}`}
      >
        <line x1={plot.x} y1={plot.y + plot.height} x2={plot.x + plot.width} y2={plot.y + plot.height} />
        <line x1={plot.x} y1={plot.y} x2={plot.x} y2={plot.y + plot.height} />
        {data.points.map((point) => (
          <circle
            key={point.id}
            cx={xScale(point.x)}
            cy={yScale(point.y)}
            r="4"
            fill={point.color}
            aria-label={`${point.label}: ${xFeature.name} ${point.x}, ${yFeature.name} ${point.y}`}
          >
            <title>{`${point.label}: ${xFeature.name} ${point.x}, ${yFeature.name} ${point.y}`}</title>
          </circle>
        ))}
        <text x={plot.x + plot.width / 2} y="282" textAnchor="middle">{xFeature.name}</text>
        <text x="16" y={plot.y + plot.height / 2} textAnchor="middle" transform={`rotate(-90 16 ${plot.y + plot.height / 2})`}>
          {yFeature.name}
        </text>
        {data.points.length > 0 && (
          <>
            <text x={plot.x} y="256" textAnchor="start">{formatTick(xMin)}</text>
            <text x={plot.x + plot.width} y="256" textAnchor="end">{formatTick(xMax)}</text>
            <text x={plot.x - 8} y={plot.y + plot.height} textAnchor="end">{formatTick(yMin)}</text>
            <text x={plot.x - 8} y={plot.y + 7} textAnchor="end">{formatTick(yMax)}</text>
          </>
        )}
      </svg>
      <div className="chart-legend" aria-label="Class label colors">
        {data.legend.map((entry) => (
          <span key={entry.label}>
            <i style={{ backgroundColor: entry.color }} aria-hidden="true" />
            {entry.label}
          </span>
        ))}
      </div>
    </>
  );
}

function DatasetVisualizations({ features, samples, classes, isLoading = false }) {
  const [histogramSelection, setHistogramSelection] = useState("");
  const [xSelection, setXSelection] = useState("");
  const [ySelection, setYSelection] = useState("");
  const numericFeatures = useMemo(
    () => getNumericFeatures(features, samples),
    [features, samples]
  );
  const selectedHistogramFeature =
    numericFeatures.find((feature) => String(feature.position) === histogramSelection) ||
    numericFeatures[0];
  const selectedXFeature =
    numericFeatures.find((feature) => String(feature.position) === xSelection) ||
    numericFeatures[0];
  const selectedYFeature =
    numericFeatures.find((feature) => String(feature.position) === ySelection) ||
    numericFeatures[1] ||
    numericFeatures[0];
  const histogramData = useMemo(
    () => selectedHistogramFeature
      ? buildHistogram(samples, selectedHistogramFeature.position)
      : { values: [], bins: [], maximumCount: 0 },
    [samples, selectedHistogramFeature]
  );
  const scatterData = useMemo(
    () => selectedXFeature && selectedYFeature
      ? buildScatterPlot(samples, selectedXFeature.position, selectedYFeature.position, classes)
      : { points: [], legend: [] },
    [samples, selectedXFeature, selectedYFeature, classes]
  );

  if (isLoading) {
    return <p className="status-text">Preparing visualizations...</p>;
  }

  if (!samples.length) {
    return <p className="muted-text">No sample data is available to visualize yet.</p>;
  }

  if (!numericFeatures.length) {
    return <p className="muted-text">This dataset has no numeric input features to chart.</p>;
  }

  return (
    <section className="visualization-section" aria-labelledby="visualization-title">
      <h4 id="visualization-title">Dataset visualizations</h4>
      <p className="muted-text">
        Choose numeric input features. Missing or non-numeric values are skipped in each chart.
      </p>
      <div className="visualization-grid">
        <article className="visualization-card">
          <label className="csv-field">
            Histogram feature
            <select
              aria-label="Histogram feature"
              value={selectedHistogramFeature ? String(selectedHistogramFeature.position) : ""}
              onChange={(event) => setHistogramSelection(event.target.value)}
            >
              {numericFeatures.map((feature) => (
                <option key={feature.position} value={feature.position}>{feature.name}</option>
              ))}
            </select>
          </label>
          {histogramData.values.length ? (
            <Histogram data={histogramData} featureName={selectedHistogramFeature.name} />
          ) : (
            <p className="muted-text">No numeric values are available for this feature.</p>
          )}
        </article>

        <article className="visualization-card">
          <div className="visualization-selectors">
            <label className="csv-field">
              X feature
              <select
                aria-label="Scatter plot X feature"
                value={selectedXFeature ? String(selectedXFeature.position) : ""}
                onChange={(event) => setXSelection(event.target.value)}
              >
                {numericFeatures.map((feature) => (
                  <option key={feature.position} value={feature.position}>{feature.name}</option>
                ))}
              </select>
            </label>
            <label className="csv-field">
              Y feature
              <select
                aria-label="Scatter plot Y feature"
                value={selectedYFeature ? String(selectedYFeature.position) : ""}
                onChange={(event) => setYSelection(event.target.value)}
              >
                {numericFeatures.map((feature) => (
                  <option key={feature.position} value={feature.position}>{feature.name}</option>
                ))}
              </select>
            </label>
          </div>
          {selectedXFeature && selectedYFeature && scatterData.points.length ? (
            <>
              {scatterData.isSampled && (
                <p className="muted-text">
                  Showing {scatterData.points.length.toLocaleString()} evenly spaced points from {scatterData.totalPointCount.toLocaleString()} samples.
                </p>
              )}
              <ScatterPlot data={scatterData} xFeature={selectedXFeature} yFeature={selectedYFeature} />
            </>
          ) : (
            <p className="muted-text">No samples have numeric values for both selected features.</p>
          )}
        </article>
      </div>
    </section>
  );
}

export default DatasetVisualizations;

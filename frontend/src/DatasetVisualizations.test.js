import React, { act } from "react";
import { createRoot } from "react-dom/client";
import { readFileSync } from "fs";
import path from "path";

import DatasetVisualizations from "./DatasetVisualizations";

globalThis.IS_REACT_ACT_ENVIRONMENT = true;

let container;
let root;

function renderChart(samples, classes = ["Benign", "Malignant"]) {
  act(() => {
    root.render(
      <DatasetVisualizations
        features={[
          { name: "radius", position: 0 },
          { name: "texture", position: 1 },
        ]}
        samples={samples}
        classes={classes}
      />
    );
  });
}

beforeEach(() => {
  container = document.createElement("div");
  document.body.appendChild(container);
  root = createRoot(container);
});

afterEach(() => {
  act(() => root.unmount());
  container.remove();
});

test("offers numeric selectors and updates the scatter feature mapping", () => {
  renderChart([
    { id: 1, feature_values: [1, 10], class_label: "Benign" },
    { id: 2, feature_values: [2, 20], class_label: "Malignant" },
  ]);

  expect(container.querySelector('[aria-label="Histogram feature"]').options).toHaveLength(2);
  expect(container.querySelector('[aria-label="Scatter plot X feature"]').value).toBe("0");
  expect(container.querySelector('[aria-label="Scatter plot Y feature"]').value).toBe("1");
  expect(container.querySelector('svg[aria-label="Scatter plot of radius by texture"]')).not.toBeNull();
  expect(container.querySelector('svg[aria-label="Histogram of radius"]')).not.toBeNull();
  expect(container.textContent).toContain("Benign");
  expect(container.textContent).toContain("Malignant");

  const histogramSelector = container.querySelector('[aria-label="Histogram feature"]');
  act(() => {
    const valueSetter = Object.getOwnPropertyDescriptor(
      window.HTMLSelectElement.prototype,
      "value"
    ).set;
    valueSetter.call(histogramSelector, "1");
    histogramSelector.dispatchEvent(new Event("change", { bubbles: true }));
  });
  expect(container.querySelector('svg[aria-label="Histogram of texture"]')).not.toBeNull();

  const xSelector = container.querySelector('[aria-label="Scatter plot X feature"]');
  act(() => {
    const valueSetter = Object.getOwnPropertyDescriptor(
      window.HTMLSelectElement.prototype,
      "value"
    ).set;
    valueSetter.call(xSelector, "1");
    xSelector.dispatchEvent(new Event("change", { bubbles: true }));
  });

  expect(container.querySelector('svg[aria-label="Scatter plot of texture by texture"]')).not.toBeNull();
});

test("renders unlabelled and empty datasets without crashing", () => {
  renderChart([{ id: 1, feature_values: [3, 7], class_label: null }], []);
  expect(container.querySelector('[aria-label="Class label colors"]').textContent).toContain("Samples");
  expect(container.querySelectorAll("circle")).toHaveLength(1);

  renderChart([], []);
  expect(container.textContent).toContain("No sample data is available to visualize yet.");
  expect(container.querySelectorAll("svg")).toHaveLength(0);

  renderChart([{ id: 2, feature_values: ["unknown", "also unknown"], class_label: null }], []);
  expect(container.textContent).toContain("This dataset has no numeric input features to chart.");
  expect(container.querySelectorAll("svg")).toHaveLength(0);
});

test("renders both charts from the committed synthetic histology data", () => {
  const fixturePath = path.resolve(
    __dirname,
    "../../sample_data/histology_features.csv"
  );
  const [headerLine, ...dataLines] = readFileSync(fixturePath, "utf-8")
    .trim()
    .split(/\r?\n/);
  const headers = headerLine.split(",");
  const features = headers.slice(1, -1).map((name, position) => ({ name, position }));
  const samples = dataLines.map((line, index) => {
    const cells = line.split(",");
    return {
      id: index + 1,
      feature_values: cells.slice(1, -1).map((value) => value === "" ? null : Number(value)),
      class_label: cells[cells.length - 1],
    };
  });
  const classes = [...new Set(samples.map((sample) => sample.class_label))];

  act(() => {
    root.render(
      <DatasetVisualizations features={features} samples={samples} classes={classes} />
    );
  });

  expect(container.querySelector('svg[aria-label="Histogram of mean_intensity"]')).not.toBeNull();
  expect(container.querySelector('svg[aria-label="Scatter plot of mean_intensity by intensity_std"]')).not.toBeNull();
  expect(container.querySelectorAll("circle").length).toBeGreaterThan(250);
  expect(container.querySelector('[aria-label="Class label colors"]').textContent).toContain("Benign");
  expect(container.querySelector('[aria-label="Class label colors"]').textContent).toContain("Malignant");
});

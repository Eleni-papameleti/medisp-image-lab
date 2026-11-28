import { readFileSync } from "fs";
import path from "path";

import {
  buildHistogram,
  buildScatterPlot,
  getNumericFeatures,
} from "./visualizations";

const features = [
  { name: "radius", position: 0 },
  { name: "texture", position: 1 },
  { name: "category", position: 2 },
];

const samples = [
  { id: 1, feature_values: [1, 10, "smooth"], class_label: "Benign" },
  { id: 2, feature_values: [2, null, "rough"], class_label: "Malignant" },
  { id: 3, feature_values: [null, 30, "smooth"], class_label: "Benign" },
  { id: 4, feature_values: ["invalid", 40, "rough"], class_label: null },
];

test("selects numeric features and tolerates missing values", () => {
  expect(getNumericFeatures(features, samples)).toEqual([features[1]]);
  expect(getNumericFeatures(features, [])).toEqual([]);
});

test("maps numeric values into histogram bins and ignores missing values", () => {
  const histogram = buildHistogram(samples, 0, 2);

  expect(histogram.values).toEqual([1, 2]);
  expect(histogram.bins.map((bin) => bin.count)).toEqual([1, 1]);
  expect(histogram.maximumCount).toBe(1);
});

test("uses stable, separate colors for classification labels and drops invalid points", () => {
  const scatter = buildScatterPlot([
    { id: 1, feature_values: [1, 10], class_label: "Benign" },
    { id: 2, feature_values: [2, 20], class_label: "Malignant" },
    { id: 3, feature_values: [3, 30], class_label: "Benign" },
    { id: 4, feature_values: [null, 40], class_label: "Benign" },
    { id: 5, feature_values: [4, null], class_label: null },
  ], 0, 1, ["Benign", "Malignant"]);

  expect(scatter.points).toHaveLength(3);
  expect(scatter.points.map((point) => point.label)).toEqual([
    "Benign",
    "Malignant",
    "Benign",
  ]);
  expect(scatter.points[0].color).not.toBe(scatter.points[1].color);
  expect(scatter.points[0].color).toBe(scatter.points[2].color);
  expect(scatter.legend.map((entry) => entry.label)).toEqual([
    "Benign",
    "Malignant",
    "Unlabeled",
  ]);
});

test("renders samples without a configured class label", () => {
  const scatter = buildScatterPlot(
    [{ id: 1, feature_values: [1, 2], class_label: null }],
    0,
    1,
    []
  );

  expect(scatter.points).toEqual([
    expect.objectContaining({ x: 1, y: 2, label: "Samples" }),
  ]);
  expect(scatter.legend).toEqual([expect.objectContaining({ label: "Samples" })]);
});

test("returns safe empty chart data and handles a constant histogram value", () => {
  expect(buildHistogram([], 0)).toEqual({ values: [], bins: [], maximumCount: 0 });
  expect(buildScatterPlot([], 0, 1, [])).toEqual({
    points: [],
    totalPointCount: 0,
    isSampled: false,
    legend: [{ label: "Samples", color: "#0f766e" }],
  });
  expect(buildHistogram([{ feature_values: [4] }], 0).values).toEqual([4]);
});

test("maps the committed synthetic CSV into chart-ready feature and class data", () => {
  const fixturePath = path.resolve(
    __dirname,
    "../../sample_data/histology_features.csv"
  );
  const [headerLine, ...dataLines] = readFileSync(fixturePath, "utf-8")
    .trim()
    .split(/\r?\n/);
  const headers = headerLine.split(",");
  const featureHeaders = headers.slice(1, -1);
  const featureDefinitions = featureHeaders.map((name, position) => ({ name, position }));
  const chartSamples = dataLines.map((line, rowIndex) => {
    const cells = line.split(",");
    return {
      id: rowIndex + 1,
      feature_values: cells.slice(1, -1).map((value) => value === "" ? null : Number(value)),
      class_label: cells[cells.length - 1],
    };
  });
  const classes = [...new Set(chartSamples.map((sample) => sample.class_label))];
  const numericFeatures = getNumericFeatures(featureDefinitions, chartSamples);
  const histogram = buildHistogram(chartSamples, 0);
  const scatter = buildScatterPlot(chartSamples, 0, 1, classes);

  expect(chartSamples).toHaveLength(300);
  expect(classes.sort()).toEqual(["Benign", "Malignant"]);
  expect(numericFeatures).toHaveLength(12);
  expect(histogram.values.length).toBeLessThan(300);
  expect(histogram.bins.reduce((count, bin) => count + bin.count, 0)).toBe(
    histogram.values.length
  );
  expect(scatter.totalPointCount).toBeGreaterThan(250);
  expect(scatter.points.every((point) => ["Benign", "Malignant"].includes(point.label))).toBe(true);
  expect(scatter.points.find((point) => point.label === "Benign").color).not.toBe(
    scatter.points.find((point) => point.label === "Malignant").color
  );
});

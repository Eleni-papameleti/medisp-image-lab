const CLASS_COLORS = [
  "#0f766e",
  "#b45309",
  "#6d28d9",
  "#be123c",
  "#0369a1",
  "#4d7c0f",
  "#a21caf",
  "#c2410c",
];

export function getNumericFeatures(features, samples) {
  if (!samples.length) {
    return [];
  }

  return features.filter((feature) => {
    let hasNumericValue = false;
    const isNumeric = samples.every((sample) => {
      const value = sample.feature_values?.[feature.position];
      if (value === null || value === undefined || value === "") {
        return true;
      }
      if (typeof value !== "number" || !Number.isFinite(value)) {
        return false;
      }
      hasNumericValue = true;
      return true;
    });
    return isNumeric && hasNumericValue;
  });
}

export function buildHistogram(samples, featurePosition, requestedBins = 10) {
  const values = samples
    .map((sample) => sample.feature_values?.[featurePosition])
    .filter((value) => typeof value === "number" && Number.isFinite(value));

  if (!values.length) {
    return { values, bins: [], maximumCount: 0 };
  }

  let minimum = values[0];
  let maximum = values[0];
  values.forEach((value) => {
    minimum = Math.min(minimum, value);
    maximum = Math.max(maximum, value);
  });
  if (minimum === maximum) {
    minimum -= 0.5;
    maximum += 0.5;
  }

  const binCount = Math.max(1, Math.min(requestedBins, 20));
  const width = (maximum - minimum) / binCount;
  const bins = Array.from({ length: binCount }, (_, index) => ({
    minimum: minimum + index * width,
    maximum: minimum + (index + 1) * width,
    count: 0,
  }));

  values.forEach((value) => {
    const index = Math.min(binCount - 1, Math.floor((value - minimum) / width));
    bins[index].count += 1;
  });

  return {
    values,
    bins,
    maximumCount: Math.max(...bins.map((bin) => bin.count)),
  };
}

export function buildScatterPlot(samples, xPosition, yPosition, classes = []) {
  const classNames = [...classes];
  samples.forEach((sample) => {
    if (sample.class_label && !classNames.includes(sample.class_label)) {
      classNames.push(sample.class_label);
    }
  });
  const hasLabels = classNames.length > 0;
  const legendLabels = hasLabels
    ? [...classNames, ...(samples.some((sample) => !sample.class_label) ? ["Unlabeled"] : [])]
    : ["Samples"];
  const colors = Object.fromEntries(
    legendLabels.map((label, index) => [label, CLASS_COLORS[index % CLASS_COLORS.length]])
  );

  const allPoints = samples.flatMap((sample) => {
    const x = sample.feature_values?.[xPosition];
    const y = sample.feature_values?.[yPosition];
    if (
      typeof x !== "number" ||
      !Number.isFinite(x) ||
      typeof y !== "number" ||
      !Number.isFinite(y)
    ) {
      return [];
    }

    const label = hasLabels ? sample.class_label || "Unlabeled" : "Samples";
    return [{ id: sample.id, x, y, label, color: colors[label] }];
  });

  const maximumDisplayedPoints = 2000;
  const points = allPoints.length <= maximumDisplayedPoints
    ? allPoints
    : Array.from({ length: maximumDisplayedPoints }, (_, index) => (
      allPoints[Math.floor(index * (allPoints.length - 1) / (maximumDisplayedPoints - 1))]
    ));

  return {
    points,
    totalPointCount: allPoints.length,
    isSampled: allPoints.length > maximumDisplayedPoints,
    legend: legendLabels.map((label) => ({ label, color: colors[label] })),
  };
}

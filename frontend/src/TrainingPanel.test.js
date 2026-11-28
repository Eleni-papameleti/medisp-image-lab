import React, { act } from "react";
import { createRoot } from "react-dom/client";

import TrainingPanel from "./TrainingPanel";

globalThis.IS_REACT_ACT_ENVIRONMENT = true;

let container;
let root;
const originalFetch = global.fetch;
const originalCreateObjectURL = URL.createObjectURL;
const originalRevokeObjectURL = URL.revokeObjectURL;
const originalAnchorClick = HTMLAnchorElement.prototype.click;

function jsonResponse(data, ok = true) {
  return {
    ok,
    json: () => Promise.resolve(data),
    blob: () => Promise.resolve(new Blob(["joblib artifact"])),
  };
}

async function renderPanel() {
  await act(async () => {
    root = createRoot(container);
    root.render(
      <TrainingPanel
        token="test-token"
        datasets={[{ id: 8, name: "Tumor measurements" }]}
      />
    );
    await new Promise((resolve) => setTimeout(resolve, 0));
  });
}

async function clickButton(label) {
  const button = Array.from(container.querySelectorAll("button")).find((item) =>
    item.textContent.includes(label)
  );
  if (!button) {
    throw new Error(`Could not find a button containing: ${label}`);
  }
  await act(async () => {
    button.click();
    await new Promise((resolve) => setTimeout(resolve, 0));
  });
}

beforeEach(() => {
  container = document.createElement("div");
  document.body.appendChild(container);
  global.fetch = jest.fn((url, options = {}) => {
    if (url === "/api/ml/datasets/?page=1&page_size=100") {
      return Promise.resolve(jsonResponse({
        count: 2,
        pages: 2,
        results: [{ id: 8, name: "Tumor measurements" }],
      }));
    }
    if (url === "/api/ml/datasets/?page=2&page_size=100") {
      return Promise.resolve(jsonResponse({
        count: 2,
        pages: 2,
        results: [{ id: 9, name: "Second imported dataset" }],
      }));
    }
    if (url === "/api/ml/training-jobs/" && !options.method) {
      return Promise.resolve({
        ...jsonResponse({
          count: 1,
          results: [{
            id: 40,
            dataset_name: "Earlier dataset",
            status: "COMPLETED",
          }],
        }),
      });
    }
    if (url === "/api/ml/training-jobs/" && options.method === "POST") {
      return Promise.resolve(jsonResponse({
        id: 41,
        dataset_id: 8,
        dataset_name: "Tumor measurements",
        algorithm: "random_forest",
        status: "PENDING",
        metrics: {},
      }));
    }
    if (url === "/api/ml/training-jobs/41/") {
      return Promise.resolve(jsonResponse({
        id: 41,
        dataset_id: 8,
        dataset_name: "Tumor measurements",
        algorithm: "random_forest",
        status: "COMPLETED",
        metrics: {
          accuracy: 0.9,
          precision: 0.88,
          recall: 0.92,
          f1_score: 0.9,
          averaging: "binary",
          positive_class: "Tumor",
          class_names: ["Healthy", "Tumor"],
          confusion_matrix: [[4, 1], [0, 7]],
          training_sample_count: 18,
          test_sample_count: 6,
        },
        trained_model: {
          id: 9,
          name: "Random Forest · Tumor measurements",
          download_url: "/api/ml/training-jobs/41/download/",
        },
      }));
    }
    if (url === "/api/ml/training-jobs/41/download/") {
      return Promise.resolve(jsonResponse({}, true));
    }
    throw new Error(`Unexpected API request: ${url}`);
  });
  Object.defineProperty(URL, "createObjectURL", {
    configurable: true,
    value: jest.fn(() => "blob:model-file"),
  });
  Object.defineProperty(URL, "revokeObjectURL", {
    configurable: true,
    value: jest.fn(),
  });
  HTMLAnchorElement.prototype.click = jest.fn();
});

afterEach(async () => {
  if (root) {
    await act(async () => root.unmount());
  }
  container.remove();
  root = null;
  global.fetch = originalFetch;
  Object.defineProperty(URL, "createObjectURL", {
    configurable: true,
    value: originalCreateObjectURL,
  });
  Object.defineProperty(URL, "revokeObjectURL", {
    configurable: true,
    value: originalRevokeObjectURL,
  });
  HTMLAnchorElement.prototype.click = originalAnchorClick;
});

test("starts authenticated training, polls results, and downloads the saved model", async () => {
  await renderPanel();

  expect(container.querySelector('[aria-label="Training dataset"]').value).toBe("8");
  expect(container.textContent).toContain("Second imported dataset");
  expect(container.textContent).toContain("Earlier dataset");
  await clickButton("Start training");

  expect(container.textContent).toContain("COMPLETED");
  expect(container.textContent).toContain("0.900");
  expect(container.textContent).toContain("positive class: Tumor");
  expect(container.textContent).toContain("Confusion matrix");
  expect(container.textContent).toContain("Random Forest · Tumor measurements");

  const postCall = global.fetch.mock.calls.find(
    ([url, options]) => url === "/api/ml/training-jobs/" && options.method === "POST"
  );
  expect(postCall[1].headers.Authorization).toBe("Token test-token");
  expect(JSON.parse(postCall[1].body)).toEqual({
    dataset_id: 8,
    algorithm: "random_forest",
  });
  expect(global.fetch).toHaveBeenCalledWith(
    "/api/ml/training-jobs/41/",
    { headers: { Authorization: "Token test-token" } }
  );

  await clickButton("Download model");
  expect(global.fetch).toHaveBeenCalledWith(
    "/api/ml/training-jobs/41/download/",
    { headers: { Authorization: "Token test-token" } }
  );
  expect(URL.createObjectURL).toHaveBeenCalled();
  expect(HTMLAnchorElement.prototype.click).toHaveBeenCalled();
});

test("shows a useful error when the broker cannot queue the job", async () => {
  await renderPanel();
  global.fetch.mockImplementation((url, options = {}) => {
    if (url === "/api/ml/training-jobs/" && !options.method) {
      return Promise.resolve(jsonResponse({ count: 0, results: [] }));
    }
    if (url === "/api/ml/training-jobs/" && options.method === "POST") {
      return Promise.resolve(jsonResponse({
        job: {
          id: 42,
          dataset_name: "Tumor measurements",
          algorithm: "random_forest",
          status: "FAILED",
          error_message: "Worker service is unavailable.",
          metrics: {},
        },
        error: "Worker service is unavailable.",
      }, false));
    }
    throw new Error(`Unexpected API request: ${url}`);
  });

  await clickButton("Start training");

  expect(container.textContent).toContain("FAILED");
  expect(container.textContent).toContain("Worker service is unavailable.");
});

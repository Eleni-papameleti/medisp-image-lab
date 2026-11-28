import React, { act } from "react";
import { createRoot } from "react-dom/client";

import App from "./App";

globalThis.IS_REACT_ACT_ENVIRONMENT = true;

let container;
let root;
const originalFetch = global.fetch;
const originalCreateObjectURL = URL.createObjectURL;

function jsonResponse(data, ok = true) {
  return { ok, json: () => Promise.resolve(data) };
}

function getButton(text) {
  const button = Array.from(container.querySelectorAll("button")).find((item) =>
    item.textContent.includes(text)
  );

  if (!button) {
    throw new Error(`Could not find a button containing: ${text}`);
  }

  return button;
}

async function clickButton(text) {
  await act(async () => {
    getButton(text).click();
    await Promise.resolve();
  });
}

async function renderApp() {
  await act(async () => {
    root = createRoot(container);
    root.render(<App />);
    await Promise.resolve();
  });
}

async function renderAuthenticatedApp() {
  localStorage.setItem("medispToken", "test-token");
  await renderApp();
  await act(async () => {
    await new Promise((resolve) => setTimeout(resolve, 0));
  });
}

function setInputValue(input, value) {
  const valueSetter = Object.getOwnPropertyDescriptor(
    window.HTMLInputElement.prototype,
    "value"
  ).set;
  valueSetter.call(input, value);
  input.dispatchEvent(new Event("input", { bubbles: true }));
}

beforeEach(() => {
  container = document.createElement("div");
  document.body.appendChild(container);
  localStorage.clear();

  global.fetch = jest.fn((url) => {
    if (url === "/api/login/") {
      return Promise.resolve(jsonResponse({ token: "test-token" }));
    }
    if (url === "/api/me/") {
      return Promise.resolve(jsonResponse({
        username: "demo",
        first_name: "Demo",
        last_name: "User",
        email: "demo@example.com",
        last_login: "2026-11-22T12:00:00Z",
      }));
    }
    if (url === "/api/profile/") {
      return Promise.resolve(jsonResponse({ theme: "light", font_size: "medium" }));
    }
    if (url === "/api/logout/") {
      return Promise.resolve(jsonResponse({ detail: "Logged out successfully." }));
    }
    if (url === "/api/process-image/") {
      return Promise.resolve(jsonResponse({ image: "processed-image-data" }));
    }
    if (url === "/api/ml/csv/preview/") {
      return Promise.resolve(jsonResponse({
        filename: "tumor.csv",
        file_size_bytes: 64,
        sample_count: 2,
        feature_count: 2,
        feature_names: ["radius", "texture"],
        target_column_name: "diagnosis",
        sample_identifier_column: "sample_id",
        classes: ["Benign", "Malignant"],
        headers: ["sample_id", "diagnosis", "radius", "texture"],
        preview_rows: [
          {
            sample_identifier: "S-1",
            feature_values: [13.1, null],
            class_label: "Benign",
          },
          {
            sample_identifier: "S-2",
            feature_values: [14.0, 2.2],
            class_label: "Malignant",
          },
        ],
      }));
    }
    if (url === "/api/ml/csv/import/") {
      return Promise.resolve(jsonResponse({
        detail: "Dataset imported successfully.",
        dataset: {
          name: "tumor",
          sample_count: 2,
          feature_count: 2,
        },
      }));
    }
    if (url.startsWith("/api/ml/datasets/?")) {
      return Promise.resolve(jsonResponse({
        count: 1,
        page: 1,
        page_size: 25,
        pages: 1,
        previous: null,
        next: null,
        results: [{
          id: 8,
          name: "Tumor measurements",
          sample_count: 2,
          feature_count: 2,
          target_column_name: "diagnosis",
        }],
      }));
    }
    if (url === "/api/ml/training-jobs/") {
      return Promise.resolve(jsonResponse({ count: 0, results: [] }));
    }
    if (url.startsWith("/api/ml/datasets/8/")) {
      const page = Number(new URL(url, window.location.origin).searchParams.get("page") || 1);
      return Promise.resolve(jsonResponse({
        id: 8,
        name: "Tumor measurements",
        description: "Workshop data",
        target_column_name: "diagnosis",
        metadata: { sample_identifier_column: "sample_id" },
        features: [
          { name: "radius", position: 0 },
          { name: "texture", position: 1 },
        ],
        classes: ["Benign", "Malignant"],
        count: 2,
        page,
        page_size: 1,
        pages: 2,
        previous: page > 1 ? page - 1 : null,
        next: page < 2 ? page + 1 : null,
        results: [page === 1 ? {
          id: 12,
          sample_identifier: "S-1",
          feature_values: [13.1, null],
          class_label: "Benign",
        } : {
          id: 13,
          sample_identifier: "S-2",
          feature_values: [14.0, 2.2],
          class_label: "Malignant",
        }],
      }));
    }

    throw new Error(`Unexpected API request: ${url}`);
  });

  Object.defineProperty(URL, "createObjectURL", {
    configurable: true,
    value: jest.fn(() => "blob:preview-image"),
  });
});

afterEach(async () => {
  if (root) {
    await act(async () => {
      root.unmount();
    });
  }

  container.remove();
  root = null;
  global.fetch = originalFetch;
  Object.defineProperty(URL, "createObjectURL", {
    configurable: true,
    value: originalCreateObjectURL,
  });
});

test("shows module selection after login and keeps logout available", async () => {
  await renderApp();
  expect(container.textContent).toContain("Day 4 Login");

  const username = container.querySelector('input[name="username"]');
  const password = container.querySelector('input[name="password"]');
  await act(async () => {
    setInputValue(username, "demo");
    setInputValue(password, "demo1234");
  });

  await act(async () => {
    container.querySelector("form").dispatchEvent(
      new Event("submit", { bubbles: true, cancelable: true })
    );
    await new Promise((resolve) => setTimeout(resolve, 0));
  });

  expect(global.fetch).toHaveBeenCalledWith(
    "/api/login/",
    expect.objectContaining({ method: "POST" })
  );
  expect(container.textContent).toContain("Choose a module");
  expect(container.querySelectorAll(".module-card")).toHaveLength(2);

  await clickButton("Machine Learning");
  expect(container.textContent).toContain("The Machine Learning workspace is ready.");
  expect(container.textContent).not.toContain("Upload CSV");

  await clickButton("Choose Module");
  expect(container.textContent).toContain("Choose a module");

  await clickButton("Logout");
  expect(container.textContent).toContain("Day 4 Login");
  expect(localStorage.getItem("medispToken")).toBeNull();
});

test("previews a CSV before the user confirms dataset import", async () => {
  await renderAuthenticatedApp();
  await clickButton("Machine Learning");

  const fileInput = container.querySelector('input[aria-label="CSV file"]');
  const csv = new File(
    ["sample_id,diagnosis,radius,texture\nS-1,Benign,13.1,\n"],
    "tumor.csv",
    { type: "text/csv" }
  );
  await act(async () => {
    Object.defineProperty(fileInput, "files", {
      configurable: true,
      value: [csv],
    });
    fileInput.dispatchEvent(new Event("change", { bubbles: true }));
  });

  await clickButton("Preview CSV");
  await act(async () => {
    await new Promise((resolve) => setTimeout(resolve, 0));
  });

  expect(global.fetch).toHaveBeenCalledWith(
    "/api/ml/csv/preview/",
    expect.objectContaining({ method: "POST" })
  );
  expect(container.textContent).toContain("tumor.csv");
  expect(container.textContent).toContain("Input features");
  expect(container.textContent).toContain("Benign");
  expect(container.textContent).toContain("diagnosis (y)");

  await clickButton("Confirm Import");
  await act(async () => {
    await new Promise((resolve) => setTimeout(resolve, 0));
  });

  const importCall = global.fetch.mock.calls.find(
    ([url]) => url === "/api/ml/csv/import/"
  );
  expect(importCall).toBeDefined();
  expect(importCall[1].body.get("confirm_import")).toBe("true");
  expect(container.textContent).toContain("Imported tumor: 2 samples and 2 input features.");
});

test("explores owned datasets and shows position-aligned X values separately from y", async () => {
  await renderAuthenticatedApp();
  await clickButton("Machine Learning");
  await act(async () => {
    await new Promise((resolve) => setTimeout(resolve, 0));
  });

  expect(container.textContent).toContain("Tumor measurements");
  expect(container.textContent).toContain("2 samples");
  await clickButton("Explore");
  await act(async () => {
    await new Promise((resolve) => setTimeout(resolve, 0));
  });

  expect(global.fetch).toHaveBeenCalledWith(
    "/api/ml/datasets/8/?page=1",
    expect.objectContaining({ headers: { Authorization: "Token test-token" } })
  );
  expect(container.textContent).toContain("radius (X)");
  expect(container.textContent).toContain("texture (X)");
  expect(container.textContent).toContain("diagnosis (y)");
  expect(container.textContent).toContain("13.1");
  expect(container.textContent).toContain("—");
  expect(container.textContent).toContain("Benign");
  expect(container.querySelector('svg[aria-label="Histogram of radius"]')).not.toBeNull();
  expect(container.querySelector('svg[aria-label="Scatter plot of radius by texture"]')).not.toBeNull();
  expect(global.fetch).toHaveBeenCalledWith(
    "/api/ml/datasets/8/?page=1&page_size=100",
    expect.any(Object)
  );
  expect(global.fetch).toHaveBeenCalledWith(
    "/api/ml/datasets/8/?page=2&page_size=100",
    expect.any(Object)
  );

  await clickButton("Next samples");
  expect(global.fetch).toHaveBeenCalledWith(
    "/api/ml/datasets/8/?page=2",
    expect.any(Object)
  );
});

test("keeps Image Processing and user settings available", async () => {
  await renderAuthenticatedApp();
  await clickButton("Image Processing");

  expect(container.textContent).toContain("Day 4 Image Processing Lab");
  expect(container.querySelector('input[type="file"]')).not.toBeNull();
  expect(getButton("Process Image").disabled).toBe(true);

  await clickButton("User Settings");
  expect(container.textContent).toContain("Username: demo");
  await clickButton("Close");

  const fileInput = container.querySelector('input[type="file"]');
  const image = new File(["image-bytes"], "sample.png", { type: "image/png" });
  await act(async () => {
    Object.defineProperty(fileInput, "files", {
      configurable: true,
      value: [image],
    });
    fileInput.dispatchEvent(new Event("change", { bubbles: true }));
  });

  expect(getButton("Process Image").disabled).toBe(false);
  await act(async () => {
    getButton("Process Image").click();
    await new Promise((resolve) => setTimeout(resolve, 0));
  });

  expect(global.fetch).toHaveBeenCalledWith(
    "/api/process-image/",
    expect.objectContaining({ method: "POST" })
  );
  expect(container.querySelector('img[alt="Processed grayscale output"]').src).toContain(
    "data:image/png;base64,processed-image-data"
  );
});

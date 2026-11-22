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

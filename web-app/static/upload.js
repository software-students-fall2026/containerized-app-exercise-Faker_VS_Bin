const fileInput = document.querySelector("#receipt-file");
const preview = document.querySelector("#preview");
const message = document.querySelector("#message");
const removeButton = document.querySelector("#remove-receipt");
const scanButton = document.querySelector("#scan-receipt");
const ALLOWED_TYPES = new Set(["image/png", "image/jpeg"]);
const MAX_BYTES = 5_000_000;
const saveButton = document.querySelector("#save-receipt");
let previewUrl = null;
let selectionVersion = 0;
let scanController = null;
let saveState = "idle";
let pendingSave = null;
let receiptRawText = null;
function clearPreview() {
  resetReceiptScan();
  preview.hidden = true;
  preview.removeAttribute("src");

  if (previewUrl !== null) {
    URL.revokeObjectURL(previewUrl);
    previewUrl = null;
  }
}

function resetSelection(text = "") {
  selectionVersion += 1;
  clearPreview();

  fileInput.value = "";
  fileInput.removeAttribute("aria-invalid");
  removeButton.disabled = true;
  message.textContent = text;
}

function rejectFile(text) {
  resetSelection(text);
  fileInput.setAttribute("aria-invalid", "true");
}

fileInput.addEventListener("change", async () => {
  const file = fileInput.files[0];

  if (!file) {
    resetSelection();
    return;
  }

  const thisSelection = ++selectionVersion;

  clearPreview();
  fileInput.removeAttribute("aria-invalid");
  removeButton.disabled = false;

  if (!ALLOWED_TYPES.has(file.type)) {
    rejectFile("Choose a PNG or JPEG image.");
    return;
  }

  if (file.size === 0) {
    rejectFile("This file is empty. Choose another image.");
    return;
  }

  if (file.size > MAX_BYTES) {
    rejectFile("This image is too large. The limit is 5 MB.");
    return;
  }

  message.textContent = "Checking image…";

  const url = URL.createObjectURL(file);
  previewUrl = url;

  const image = new Image();
  image.src = url;

  try {
    await image.decode();

    // A newer selection or removal makes this result obsolete.
    if (thisSelection !== selectionVersion) {
      return;
    }

    preview.src = url;
    preview.hidden = false;
    scanButton.disabled = false;
    renderSaveState();
    message.textContent = `Preview ready: ${file.name}`;
  } catch {
    if (thisSelection !== selectionVersion) {
      return;
    }

    rejectFile("This image could not be opened. Choose another image.");
  }
});

removeButton.addEventListener("click", () => {
  resetSelection("Receipt removed.");
  fileInput.focus();
});

const reviewForm = document.querySelector("#receipt-review");
const reviewMessage = document.querySelector("#review-message");

function centsToInput(cents) {
  if (cents === null || cents === undefined) {
    return "";
  }

  return (cents / 100).toFixed(2);
}

function clearReviewForm() {
  reviewForm.reset();
  reviewMessage.textContent = "";
  pendingSave = null;
  receiptRawText = null;
  saveState = "idle";
  renderSaveState();
}

function fillReviewForm(receipt) {
  clearReviewForm();
  receiptRawText = receipt.raw_text ?? null;
  const fields = reviewForm.elements;

  fields.namedItem("merchant").value = receipt.merchant ?? "";
  fields.namedItem("date").value = receipt.date ?? "";

  fields.namedItem("subtotal").value =
    centsToInput(receipt.subtotal_cents);

  fields.namedItem("tax").value =
    centsToInput(receipt.tax_cents);

  fields.namedItem("total").value =
    centsToInput(receipt.total_cents);

  fields.namedItem("category").value = receipt.category ?? "";
}

// A different image needs a fresh review form.
fileInput.addEventListener("change", clearReviewForm);
removeButton.addEventListener("click", clearReviewForm);

reviewForm.addEventListener("input", () => {
  reviewMessage.textContent = "";
});
reviewForm.addEventListener("submit", saveReceipt);
function setReviewDisabled(disabled) {
  for (const control of reviewForm.elements) {
    control.disabled = disabled;
  }
}

function resetReceiptScan() {
  if (scanController !== null) {
    scanController.abort();
  }

  scanController = null;
  scanButton.disabled = true;
  scanButton.textContent = "Scan receipt";
  setReviewDisabled(false);
}

async function scanReceipt() {
  const file = fileInput.files[0];

  if (!file || preview.hidden || scanController !== null) {
    return;
  }

  const controller = new AbortController();
  const version = selectionVersion;

  scanController = controller;
  scanButton.disabled = true;
  scanButton.textContent = "Scanning…";
  setReviewDisabled(true);
  message.textContent = "Reading your receipt…";

  try {
    const response = await fetch("/api/receipts/scan", {
      method: "POST",
      headers: {
        "Content-Type": file.type,
        "X-CSRF-Token": document.querySelector('meta[name="csrf-token"]').content,
      },
      body: file,
      signal: controller.signal,
    });

    const result = await response.json();

    if (
      scanController !== controller ||
      version !== selectionVersion
    ) {
      return;
    }

    if (!response.ok) {
      message.textContent =
        typeof result.error === "string"
          ? result.error
          : "Scanning failed. Please try again.";
      return;
    }

    fillReviewForm(result);
    message.textContent =
      "Receipt scanned. Review and correct the details.";
  } catch (error) {
    if (
      scanController !== controller ||
      version !== selectionVersion ||
      error.name === "AbortError"
    ) {
      return;
    }

    message.textContent =
      "Could not scan the receipt. Please try again.";
  } finally {
    if (scanController === controller) {
      scanController = null;
      scanButton.disabled = preview.hidden;
      scanButton.textContent = "Scan receipt";
      setReviewDisabled(false);
    }
  }
}

scanButton.addEventListener("click", scanReceipt);
function renderSaveState() {
  const saving = saveState === "saving";
  const uncertain = saveState === "uncertain";
  const saved = saveState === "saved";

  setReviewDisabled(saving || uncertain || saved || scanController !== null);

  fileInput.disabled = saving || uncertain;
  removeButton.disabled =
    saving || uncertain || fileInput.files.length === 0;

  scanButton.disabled =
    saving || uncertain || saved || preview.hidden || scanController !== null;

  saveButton.disabled =
    saving || saved || preview.hidden || scanController !== null;

  saveButton.textContent = saving
    ? "Saving…"
    : uncertain
      ? "Retry saving"
      : saved
        ? "Saved"
        : "Save expense";
}

function inputToCents(value, optional = false) {
  const text = value.trim();

  if (optional && text === "") {
    return null;
  }

  if (!/^\d+(?:\.\d{1,2})?$/.test(text)) {
    throw new Error(
      "Amounts must be nonnegative, with at most two decimals."
    );
  }

  const [whole, fraction = ""] = text.split(".");
  const cents = Number(whole) * 100 + Number(fraction.padEnd(2, "0"));

  if (!Number.isSafeInteger(cents)) {
    throw new Error("An amount is too large.");
  }

  return cents;
}

function readReviewedReceipt() {
  const fields = reviewForm.elements;
  const merchant = fields.namedItem("merchant").value.trim();

  if (!merchant || merchant.length > 200) {
    throw new Error("Enter a merchant name of 1 to 200 characters.");
  }

  return {
    merchant,
    date: fields.namedItem("date").value,
    subtotal_cents: inputToCents(fields.namedItem("subtotal").value, true),
    tax_cents: inputToCents(fields.namedItem("tax").value, true),
    total_cents: inputToCents(fields.namedItem("total").value),
    category: fields.namedItem("category").value || "other",
    raw_text: receiptRawText,
  };
}

async function saveReceipt(event) {
  event.preventDefault();

  if (
    saveState === "saving" ||
    saveState === "saved" ||
    scanController !== null
  ) {
    return;
  }

  if (preview.hidden) {
    reviewMessage.textContent = "Choose a valid receipt image first.";
    return;
  }

  // Reuse the existing operation when retrying an uncertain save.
  if (pendingSave === null) {
    if (!reviewForm.reportValidity()) {
      return;
    }

    try {
      pendingSave = {
        key: crypto.randomUUID(),
        body: readReviewedReceipt(),
      };
    } catch (error) {
      reviewMessage.textContent = error.message;
      return;
    }
  }

  saveState = "saving";
  renderSaveState();
  reviewMessage.textContent = "Saving expense…";

  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), 15000);

  try {
    const response = await fetch("/api/receipts", {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        "Idempotency-Key": pendingSave.key,
        "X-CSRF-Token": document.querySelector('meta[name="csrf-token"]').content,
      },
      body: JSON.stringify(pendingSave.body),
      signal: controller.signal,
    });

    const result = await response.json().catch(() => null);

    // These responses mean the request was rejected before saving.
    if ([400, 401, 403, 404, 409, 413, 415, 422].includes(response.status)) {
      saveState = "idle";
      pendingSave = null;

      reviewMessage.textContent =
        response.status === 404
          ? "Saving is not connected yet."
          : typeof result?.error === "string"
            ? result.error
            : "Check the receipt details and try again.";
      return;
    }

    if (!response.ok || typeof result?.id !== "string" || !result.id) {
      throw new Error("Saving was not confirmed.");
    }

    saveState = "saved";
    pendingSave = null;
    reviewMessage.textContent = "Expense saved. Reference: " + result.id;
  } catch {
    saveState = "uncertain";
    reviewMessage.textContent =
      "Could not confirm saving. Your details are kept. Retry saving.";
  } finally {
    clearTimeout(timer);
    renderSaveState();
  }
}

renderSaveState();

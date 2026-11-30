(() => {
  const category = document.querySelector("#history-category");
  const refresh = document.querySelector("#history-refresh");
  const message = document.querySelector("#history-message");
  const table = document.querySelector("#history-table");
  const rows = document.querySelector("#history-rows");
  const range = document.querySelector("#history-range");
  const previous = document.querySelector("#history-prev");
  const next = document.querySelector("#history-next");

  const PAGE_SIZE = 10;
  let offset = 0;
  let hasNext = false;
  let loading = false;
  let activeRequest = null;

  function updateButtons() {
    previous.disabled = loading || offset === 0;
    next.disabled = loading || !hasNext;
    refresh.disabled = loading;
  }

  function money(cents) {
    if (!Number.isSafeInteger(cents) || cents < 0) {
      return "—";
    }

    return "$" + Math.floor(cents / 100).toLocaleString("en-US")
      + "." + String(cents % 100).padStart(2, "0");
  }

  function addRow(receipt) {
    const labels = {
      food: "Food",
      transport: "Transport",
      shopping: "Shopping",
      other: "Other",
    };

    const row = document.createElement("tr");

    for (const value of [
      receipt.date ?? "—",
      receipt.merchant ?? "Unknown merchant",
      labels[receipt.category] ?? "Other",
      money(receipt.total_cents),
    ]) {
      const cell = document.createElement("td");
      cell.textContent = value;
      row.append(cell);
    }

    rows.append(row);
  }

  async function loadReceipts() {
    activeRequest?.abort();

    const controller = new AbortController();
    activeRequest = controller;
    const requestedOffset = offset;

    const params = new URLSearchParams({
      limit: String(PAGE_SIZE + 1),
      offset: String(requestedOffset),
    });

    if (category.value) {
      params.set("category", category.value);
    }

    loading = true;
    updateButtons();
    table.hidden = true;
    rows.replaceChildren();
    range.textContent = "";
    message.textContent = "Loading receipts…";

    try {
      const response = await fetch("/api/receipts?" + params.toString(), {
        signal: controller.signal,
      });

      const data = await response.json().catch(() => null);

      if (activeRequest !== controller) {
        return;
      }

      if (!response.ok) {
        throw new Error(
          typeof data?.error === "string"
            ? data.error
            : "Could not load receipts. Try Refresh."
        );
      }

      if (!Array.isArray(data?.receipts)) {
        throw new Error("The server returned an invalid receipt list.");
      }

      const visible = data.receipts.slice(0, PAGE_SIZE);
      hasNext = data.receipts.length > PAGE_SIZE;

      for (const receipt of visible) {
        addRow(receipt);
      }

      table.hidden = visible.length === 0;

      message.textContent = visible.length
        ? ""
        : category.value
          ? "No receipts match this category."
          : "No saved receipts yet.";

      range.textContent = visible.length
        ? "Showing " + (requestedOffset + 1) + "–"
          + (requestedOffset + visible.length)
        : "";
    } catch (error) {
      if (activeRequest !== controller || error.name === "AbortError") {
        return;
      }

      hasNext = false;
      message.textContent = error instanceof TypeError
        ? "Could not reach the server. Try Refresh."
        : error.message;
    } finally {
      if (activeRequest === controller) {
        activeRequest = null;
        loading = false;
        updateButtons();
      }
    }
  }

  category.addEventListener("change", () => {
    offset = 0;
    loadReceipts();
  });

  refresh.addEventListener("click", loadReceipts);

  previous.addEventListener("click", () => {
    if (!loading && offset > 0) {
      offset = Math.max(0, offset - PAGE_SIZE);
      loadReceipts();
    }
  });

  next.addEventListener("click", () => {
    if (!loading && hasNext) {
      offset += PAGE_SIZE;
      loadReceipts();
    }
  });

  loadReceipts();
})();
const form = document.querySelector("#job-form");
const modeInput = document.querySelector("#mode");
const deliveryInput = document.querySelector("#delivery");
const modelSelect = document.querySelector("#model");
const qualitySelect = document.querySelector("#quality");
const sizeSelect = document.querySelector("#size");
const customSize = document.querySelector("#custom-size");
const sources = document.querySelector("#sources");
const fileInput = document.querySelector("#images");
const folderInput = document.querySelector("#image-folder");
const selection = document.querySelector("#selection");
const modelNote = document.querySelector("#model-note");
const statusEl = document.querySelector("#status");
const gallery = document.querySelector("#gallery");
const submit = document.querySelector("#submit");
const keyStatus = document.querySelector("#key-status");
const limits = document.querySelector("#limits");
const deliveryNote = document.querySelector("#delivery-note");
const batchWarning = document.querySelector("#batch-warning");
const cancelBatchButton = document.querySelector("#cancel-batch");

let models = [];
let mode = "generate";
let delivery = "direct";
let referenceFiles = [];
let submitting = false;
let activeBatchId = localStorage.getItem("activeImageBatchId");
let watchingBatchId = null;

function setStatus(text, kind) {
  statusEl.textContent = text;
  statusEl.className = "status" + (kind ? " " + kind : "");
}

function selectedModel() {
  return models.find((item) => item.id === modelSelect.value);
}

function syncModelOptions() {
  const model = selectedModel();
  const batchCompatible = Boolean(model && model.batch_supported);
  for (const option of modelSelect.options) {
    const optionModel = models.find((item) => item.id === option.value);
    option.disabled = delivery === "batch" && Boolean(optionModel && !optionModel.batch_supported);
  }
  modelNote.textContent = model
    ? model.note + (delivery === "batch" && !batchCompatible ? " · Not available with Batch API" : "")
    : "";
  for (const option of qualitySelect.options) {
    const extended = option.value === "xhigh" || option.value === "max";
    option.disabled = extended && model && !model.extended_quality;
  }
  if (qualitySelect.selectedOptions[0]?.disabled) qualitySelect.value = "high";
  const custom = sizeSelect.querySelector('option[value="custom"]');
  custom.disabled = Boolean(model && !model.custom_size);
  if (custom.disabled && sizeSelect.value === "custom") sizeSelect.value = "auto";
  customSize.classList.toggle("show", sizeSelect.value === "custom");
  updateSubmitState();
}

function updateSubmitState() {
  const model = selectedModel();
  const incompatible = delivery === "batch" && (!model || !model.batch_supported);
  submit.disabled = submitting || incompatible || (delivery === "batch" && Boolean(activeBatchId));
  cancelBatchButton.hidden = !activeBatchId;
}

function setMode(next) {
  mode = next;
  modeInput.value = next;
  for (const button of document.querySelectorAll(".modes button")) {
    button.classList.toggle("active", button.dataset.mode === next);
  }
  fileInput.hidden = next !== "edit";
  sources.hidden = next !== "edit";
  updateSubmitLabel();
}

function setDelivery(next) {
  delivery = next;
  deliveryInput.value = next;
  for (const button of document.querySelectorAll(".delivery-modes button")) {
    button.classList.toggle("active", button.dataset.delivery === next);
  }
  deliveryNote.textContent = next === "batch"
    ? "OpenAI Batch API uses discounted rates; results may take up to 24 hours."
    : "Immediate requests return results as they finish.";
  batchWarning.hidden = next !== "batch";
  limits.textContent = next === "batch"
    ? "Batch jobs run asynchronously. You can leave this page and return to check the saved job."
    : "Each API call returns at most 10 images. This tool splits larger counts and stops at 40 images per run.";
  updateSubmitLabel();
  syncModelOptions();
}

function updateSubmitLabel() {
  const label = delivery === "batch"
    ? "Submit Batch API job"
    : mode === "edit" ? "Edit images" : "Generate images";
  submit.querySelector("span").textContent = label;
}

async function loadConfig() {
  const response = await fetch("/api/config");
  if (!response.ok) throw new Error("Could not load the app config.");
  const config = await response.json();
  keyStatus.classList.toggle("configured", config.key_configured);
  keyStatus.querySelector(".status-dot").classList.toggle("ready", config.key_configured);
  keyStatus.lastChild.textContent = config.key_configured ? "API key ready" : "Add OPENAI_API_KEY to .env";
  models = config.models;
  modelSelect.innerHTML = models.map((model) => `<option value="${model.id}">${model.label}</option>`).join("");
  modelSelect.value = config.default_model;
  qualitySelect.innerHTML = config.qualities.map((quality) => `<option value="${quality}">${quality}</option>`).join("");
  qualitySelect.value = "auto";
  limits.textContent = `Each API call returns at most ${config.api_max_per_call} images. This tool splits larger counts and stops at ${config.batch_max} images per run.`;
  document.querySelector("#dashboard-model").textContent = models.find((model) => model.id === config.default_model)?.label || config.default_model;
  document.querySelector("#dashboard-batch").textContent = `${config.batch_max} max`;
  document.querySelector("#dashboard-references").textContent = `${config.max_references} max`;
  syncModelOptions();
}

function addCard(image, detail) {
  const empty = gallery.querySelector(".empty");
  if (empty) empty.remove();
  const card = document.createElement("article");
  card.className = "card";
  const img = document.createElement("img");
  img.src = image.url;
  img.alt = image.file;
  const meta = document.createElement("div");
  meta.className = "meta";
  const filename = document.createElement("strong");
  filename.textContent = image.file;
  const description = document.createElement("span");
  description.textContent = detail;
  const download = document.createElement("a");
  download.href = image.url;
  download.download = image.file;
  download.textContent = "Download";
  meta.append(filename, description, download);
  card.append(img, meta);
  gallery.prepend(card);
}

function updateReferenceSelection() {
  const allowed = /\.(png|jpe?g|webp)$/i;
  referenceFiles = Array.from(referenceFiles).filter((file) => allowed.test(file.name));
  if (!referenceFiles.length) {
    selection.textContent = "No reference images selected.";
    selection.classList.remove("invalid");
    return;
  }
  selection.textContent = `${referenceFiles.length} image${referenceFiles.length === 1 ? "" : "s"} selected: ${referenceFiles.map((file) => file.webkitRelativePath || file.name).join(", ")}`;
  selection.classList.toggle("invalid", referenceFiles.length > 16);
}

fileInput.addEventListener("change", () => {
  referenceFiles = Array.from(fileInput.files || []);
  folderInput.value = "";
  updateReferenceSelection();
});

folderInput.addEventListener("change", () => {
  referenceFiles = Array.from(folderInput.files || []);
  fileInput.value = "";
  updateReferenceSelection();
});

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  if (submitting) return;
  if (mode === "edit" && referenceFiles.length === 0) {
    setStatus("Select images or choose a folder before starting an edit.", "error");
    return;
  }
  if (mode === "edit" && referenceFiles.length > 16) {
    setStatus("Choose a folder or images containing no more than 16 supported images.", "error");
    return;
  }
  const model = selectedModel();
  if (delivery === "batch" && (!model || !model.batch_supported)) {
    setStatus("Choose GPT Image 2.5 Flare or GPT Image 2.5 Sunburst for Batch API.", "error");
    return;
  }
  if (delivery === "batch" && activeBatchId) {
    setStatus("A Batch API job is already active. Wait for it to finish before submitting another.", "warn");
    return;
  }
  submitting = true;
  updateSubmitState();
  setStatus(delivery === "batch" ? "Uploading and submitting your Batch API job…" : "Sending the request…", "");
  const data = new FormData(form);
  data.delete("delivery");
  data.delete("images");
  if (mode === "edit") {
    for (const file of referenceFiles) data.append("images", file, file.name);
  }
  if (!data.get("one_per_line")) data.set("one_per_line", "false");
  if (!data.get("output_compression")) data.delete("output_compression");
  if (sizeSelect.value !== "custom") {
    data.delete("width");
    data.delete("height");
  }
  if (mode !== "edit") data.delete("images");

  try {
    const response = await fetch(delivery === "batch" ? "/api/batches" : "/api/generate", {
      method: "POST",
      body: data,
    });
    if (!response.ok) {
      const body = await response.json().catch(() => ({}));
      throw new Error(body.detail || "Request failed.");
    }
    if (delivery === "batch") {
      const batch = await response.json();
      activeBatchId = batch.id;
      localStorage.setItem("activeImageBatchId", activeBatchId);
      setStatus(`Batch job ${batch.id} submitted (${batch.request_count} API requests). Results can take up to 24 hours.`, "warn");
      void watchBatch(activeBatchId);
      return;
    }
    const reader = response.body.getReader();
    const decoder = new TextDecoder();
    let buffer = "";
    let produced = 0;
    while (true) {
      const chunk = await reader.read();
      if (chunk.done) break;
      buffer += decoder.decode(chunk.value, { stream: true });
      const lines = buffer.split("\n");
      buffer = lines.pop();
      for (const line of lines) {
        if (!line.trim()) continue;
        const eventData = JSON.parse(line);
        if (eventData.type === "warning") setStatus(eventData.message, "warn");
        if (eventData.type === "error") throw new Error(eventData.message);
        if (eventData.type === "result") {
          const usage = eventData.usage ? `${eventData.usage.total_tokens} tokens` : "usage not returned";
          const detail = `${eventData.model} · ${eventData.size} · ${eventData.quality} · ${usage}`;
          for (const image of eventData.images) addCard(image, detail);
          produced += eventData.images.length;
          setStatus(`Call ${eventData.call} of ${eventData.calls} finished. ${produced} image${produced === 1 ? "" : "s"} saved.`, "ok");
        }
        if (eventData.type === "done") setStatus(`Finished. ${produced} image${produced === 1 ? "" : "s"} saved in output.`, "ok");
      }
    }
  } catch (error) {
    setStatus(error instanceof Error ? error.message : "The request failed.", "error");
  } finally {
    submitting = false;
    updateSubmitState();
  }
});

document.querySelectorAll(".modes button").forEach((button) => {
  button.addEventListener("click", () => setMode(button.dataset.mode));
});
modelSelect.addEventListener("change", syncModelOptions);
sizeSelect.addEventListener("change", syncModelOptions);
document.querySelectorAll(".delivery-modes button").forEach((button) => {
  button.addEventListener("click", () => setDelivery(button.dataset.delivery));
});
cancelBatchButton.addEventListener("click", async () => {
  if (!activeBatchId) return;
  cancelBatchButton.disabled = true;
  try {
    const response = await fetch(`/api/batches/${encodeURIComponent(activeBatchId)}/cancel`, {
      method: "POST",
    });
    const result = await response.json();
    if (!response.ok) throw new Error(result.detail || "Could not cancel the Batch API job.");
    setStatus(
      `Batch ${result.id} is ${result.status}. Already completed work may still be billed.`,
      "warn",
    );
  } catch (error) {
    setStatus(error instanceof Error ? error.message : "Could not cancel the Batch API job.", "error");
  } finally {
    cancelBatchButton.disabled = false;
  }
});
setMode("generate");
setDelivery("direct");
loadConfig()
  .then(() => activeBatchId && watchBatch(activeBatchId))
  .catch((error) => setStatus(error.message || "Could not load the app config.", "error"));

async function watchBatch(batchId) {
  if (watchingBatchId === batchId) return;
  watchingBatchId = batchId;
  try {
    while (activeBatchId === batchId) {
      const response = await fetch(`/api/batches/${encodeURIComponent(batchId)}`);
      if (!response.ok) {
        const body = await response.json().catch(() => ({}));
        throw new Error(body.detail || "Could not retrieve Batch API status.");
      }
      const batch = await response.json();
      const counts = batch.request_counts;
      const finished = counts.completed + counts.failed;
      setStatus(
        `Batch ${batch.status}: ${finished}/${batch.request_count} requests finished (${counts.completed} completed, ${counts.failed} failed).`,
        batch.status === "completed" ? "ok" : "warn",
      );
      if (["completed", "failed", "expired", "cancelled"].includes(batch.status)) {
        for (const image of batch.images) {
          addCard(image, `${image.model || batch.model} · ${image.size || batch.size} · ${image.quality || batch.quality}`);
        }
        const errorSummary = batch.errors.length
          ? ` ${batch.errors.length} request error${batch.errors.length === 1 ? "" : "s"}: ${batch.errors.slice(0, 2).map((item) => item.message).join("; ")}`
          : "";
        setStatus(
          `Batch ${batch.status}: ${batch.images.length} image${batch.images.length === 1 ? "" : "s"} saved. ${counts.completed} requests completed, ${counts.failed} failed.${errorSummary}`,
          batch.errors.length || batch.status !== "completed" ? "warn" : "ok",
        );
        activeBatchId = null;
        localStorage.removeItem("activeImageBatchId");
        updateSubmitState();
        return;
      }
      await new Promise((resolve) => setTimeout(resolve, 10000));
    }
  } catch (error) {
    setStatus(error instanceof Error ? `${error.message} The job ID is saved; refresh to retry.` : "Batch status check failed.", "error");
  } finally {
    watchingBatchId = null;
  }
}

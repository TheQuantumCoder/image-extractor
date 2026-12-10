const selectBtn = document.getElementById("selectBtn");
const openFolderBtn = document.getElementById("openFolderBtn");
const chooseOutputBtn = document.getElementById("chooseOutputBtn");
const resetOutputBtn = document.getElementById("resetOutputBtn");
const clearBtn = document.getElementById("clearBtn");
const dropZone = document.getElementById("dropZone");
const outputPathText = document.getElementById("outputPathText");
const progressBar = document.getElementById("progressBar");
const statusText = document.getElementById("statusText");
const imageGrid = document.getElementById("imageGrid");
const emptyState = document.getElementById("emptyState");
const imageCountBadge = document.getElementById("imageCountBadge");
const logOutput = document.getElementById("logOutput");
const tabGrid = document.getElementById("tabGrid");
const tabLog = document.getElementById("tabLog");
const panelGrid = document.getElementById("panelGrid");
const panelLog = document.getElementById("panelLog");
const extractShapesToggle = document.getElementById("extractShapesToggle");

let customOutputDir = null;
let lastOutputDir = null;
let isBusy = false;
let extractedCount = 0;
let hasLogEntries = false;

function formatBytes(bytes) {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
}

function setBusy(busy) {
  isBusy = busy;
  selectBtn.disabled = busy;
  chooseOutputBtn.disabled = busy;
  resetOutputBtn.disabled = busy;
  dropZone.classList.toggle("is-busy", busy);
  if (busy) {
    progressBar.removeAttribute("value");
  }
}

function setStatus(text, tone = "normal") {
  statusText.textContent = text;
  statusText.classList.remove("is-error", "is-done");
  if (tone === "error") statusText.classList.add("is-error");
  if (tone === "done") statusText.classList.add("is-done");
}

function appendLog(line) {
  if (!hasLogEntries) {
    logOutput.textContent = "";
    hasLogEntries = true;
    clearBtn.hidden = false;
  }
  logOutput.textContent += `${line}\n`;
  panelLog.scrollTop = panelLog.scrollHeight;
}

function addImageCard(item) {
  extractedCount += 1;
  imageCountBadge.textContent = String(extractedCount);
  emptyState.hidden = true;
  imageGrid.hidden = false;
  clearBtn.hidden = false;

  const card = document.createElement("button");
  card.type = "button";
  card.className = "image-card";
  card.title = `Open ${item.name}`;
  card.addEventListener("click", () => {
    window.pywebview?.api?.open_file(item.path);
  });

  const thumbWrap = document.createElement("div");
  thumbWrap.className = "thumb-wrap";

  if (item.thumb) {
    const img = document.createElement("img");
    img.src = item.thumb;
    img.alt = item.name;
    img.loading = "lazy";
    thumbWrap.appendChild(img);
  } else {
    const fallback = document.createElement("span");
    fallback.className = "thumb-fallback";
    fallback.textContent = (item.ext || "FILE").toUpperCase();
    thumbWrap.appendChild(fallback);
  }

  const meta = document.createElement("div");
  meta.className = "image-meta";

  const name = document.createElement("div");
  name.className = "image-name";
  name.textContent = item.name;

  const details = document.createElement("div");
  details.className = "image-details";
  const dims = item.width && item.height ? `${item.width}×${item.height} · ` : "";
  const kindSuffix = item.source_kind === "shape" ? " · Shape" : "";
  details.textContent = `${dims}${item.ext.toUpperCase()} · ${formatBytes(item.size_bytes)}${kindSuffix}`;

  meta.append(name, details);
  card.append(thumbWrap, meta);
  imageGrid.appendChild(card);
}

function switchTab(target) {
  const showGrid = target === "grid";
  tabGrid.classList.toggle("is-active", showGrid);
  tabLog.classList.toggle("is-active", !showGrid);
  tabGrid.setAttribute("aria-selected", String(showGrid));
  tabLog.setAttribute("aria-selected", String(!showGrid));
  panelGrid.hidden = !showGrid;
  panelLog.hidden = showGrid;
}

tabGrid.addEventListener("click", () => switchTab("grid"));
tabLog.addEventListener("click", () => switchTab("log"));

async function startExtraction(filePaths) {
  if (isBusy || !filePaths || filePaths.length === 0) return;
  setBusy(true);
  openFolderBtn.disabled = true;
  setStatus(`Starting (${filePaths.length} file${filePaths.length > 1 ? "s" : ""})…`);
  const extractShapes = Boolean(extractShapesToggle?.checked ?? true);
  await window.pywebview.api.start_extraction(filePaths, customOutputDir, extractShapes);
}

selectBtn.addEventListener("click", async () => {
  if (isBusy) return;
  const paths = await window.pywebview.api.select_files();
  if (paths && paths.length > 0) {
    await startExtraction(paths);
  }
});

dropZone.addEventListener("click", () => selectBtn.click());
dropZone.addEventListener("keydown", (e) => {
  if (e.key === "Enter" || e.key === " ") {
    e.preventDefault();
    selectBtn.click();
  }
});

dropZone.addEventListener("dragover", (e) => {
  e.preventDefault();
  if (!isBusy) dropZone.classList.add("is-dragover");
});

dropZone.addEventListener("dragleave", () => {
  dropZone.classList.remove("is-dragover");
});

dropZone.addEventListener("drop", (e) => {
  e.preventDefault();
  dropZone.classList.remove("is-dragover");
});

chooseOutputBtn.addEventListener("click", async () => {
  if (isBusy) return;
  const dir = await window.pywebview.api.select_output_dir(customOutputDir);
  if (dir) {
    customOutputDir = dir;
    outputPathText.textContent = dir;
    outputPathText.title = dir;
    resetOutputBtn.hidden = false;
  }
});

resetOutputBtn.addEventListener("click", () => {
  if (isBusy) return;
  customOutputDir = null;
  outputPathText.textContent = "Auto (folder next to each file)";
  outputPathText.title = "Auto: creates a folder next to each file";
  resetOutputBtn.hidden = true;
});

openFolderBtn.addEventListener("click", () => {
  if (lastOutputDir) {
    window.pywebview.api.open_file(lastOutputDir);
  }
});

clearBtn.addEventListener("click", () => {
  extractedCount = 0;
  imageCountBadge.textContent = "0";
  imageGrid.replaceChildren();
  imageGrid.hidden = true;
  emptyState.hidden = false;
  logOutput.textContent = "Waiting for document input…";
  hasLogEntries = false;
  clearBtn.hidden = true;
  progressBar.value = 0;
  progressBar.max = 100;
  setStatus("Ready");
});

// Events pushed from Python backend
window.appEvents = {
  onProgress(page, total, fileIndex, totalFiles, unitLabel = "Page") {
    const safeTotal = total || 1;
    const overallMax = totalFiles * safeTotal || 100;
    const overallValue = (fileIndex - 1) * safeTotal + page;
    progressBar.max = overallMax;
    progressBar.value = overallValue;
    const filePrefix = totalFiles > 1 ? `File ${fileIndex}/${totalFiles} · ` : "";
    setStatus(`${filePrefix}${unitLabel} ${page}/${safeTotal} · ${extractedCount} image${extractedCount === 1 ? "" : "s"}`);
  },
  onImage(item) {
    addImageCard(item);
  },
  onLog(line) {
    appendLog(line);
  },
  onDropState(active) {
    dropZone.classList.toggle("is-dragover", Boolean(active));
  },
  onComplete(totalExtracted, outputDir) {
    setBusy(false);
    progressBar.max = 100;
    progressBar.value = 100;
    lastOutputDir = outputDir;
    openFolderBtn.disabled = !outputDir;
    setStatus(
      `Done · ${totalExtracted} image${totalExtracted === 1 ? "" : "s"} extracted`,
      "done"
    );
  },
  onError(message) {
    setBusy(false);
    progressBar.max = 100;
    progressBar.value = 0;
    appendLog(`Error: ${message}`);
    setStatus("Extraction failed", "error");
  },
};

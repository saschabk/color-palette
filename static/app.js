"use strict";

// Front end only: handles input (drop / paste / file picker), calls the Python
// API, and draws the swatches it returns. All color math happens server side.
(() => {
  const $ = (id) => document.getElementById(id);
  const els = {
    drop: $("drop"),
    file: $("file"),
    error: $("error"),
    result: $("result"),
    preview: $("preview"),
    busy: $("busy"),
    spectrum: $("spectrum"),
    spectrumOut: $("spectrum-out"),
    tone: $("tone"),
    toneOut: $("tone-out"),
    downloadPng: $("download-png"),
    downloadJson: $("download-json"),
    copyCss: $("copy-css"),
    newImage: $("new-image"),
    meta: $("meta"),
    toast: $("toast"),
  };
  const ROWS = ["light", "medium", "dark", "spectrum"];
  const state = { file: null, data: null, previewUrl: null, seq: 0 };

  const counts = () => ({ spectrum: els.spectrum.value, tone: els.tone.value });
  const query = () => new URLSearchParams(counts()).toString();

  async function readJson(res) {
    try {
      return await res.json();
    } catch {
      return {};
    }
  }

  function messageFor(err) {
    if (err instanceof TypeError) return "Couldn't reach the server. Is it still running?";
    return err.message || "Something went wrong.";
  }

  // ---------- API calls ----------

  async function upload(file) {
    if (!file) return;
    if (file.type && !file.type.startsWith("image/")) {
      showError("That file isn't an image. Try JPG, PNG, WebP, GIF or BMP.");
      return;
    }
    const seq = ++state.seq;
    hideError();
    setBusy(true);
    try {
      const form = new FormData();
      form.append("image", file, file.name || "pasted-image.png");
      const c = counts();
      form.append("spectrum", c.spectrum);
      form.append("tone", c.tone);
      const res = await fetch("/api/upload", { method: "POST", body: form });
      const body = await readJson(res);
      if (!res.ok) throw new Error(body.error || `Upload failed (${res.status}).`);
      if (seq !== state.seq) return;
      state.file = file;
      setPreview(file);
      render(body);
      showResult();
    } catch (err) {
      if (seq === state.seq) {
        if (state.data) toast(messageFor(err));
        else showError(messageFor(err));
      }
    } finally {
      if (seq === state.seq) setBusy(false);
    }
  }

  async function refresh() {
    if (!state.data) return;
    const seq = ++state.seq;
    setBusy(true);
    try {
      const res = await fetch(`/api/palette/${state.data.id}?${query()}`);
      if (res.status === 404 && state.file) {
        // The server forgot this image (restart or cache eviction): send it again.
        await upload(state.file);
        return;
      }
      const body = await readJson(res);
      if (!res.ok) throw new Error(body.error || `Request failed (${res.status}).`);
      if (seq !== state.seq) return;
      render(body);
    } catch (err) {
      if (seq === state.seq) toast(messageFor(err));
    } finally {
      if (seq === state.seq) setBusy(false);
    }
  }

  async function download(kind, button) {
    if (!state.data) return;
    button.disabled = true;
    try {
      let res = await fetch(`/api/${kind}/${state.data.id}?${query()}`);
      if (res.status === 404 && state.file) {
        await upload(state.file);
        res = await fetch(`/api/${kind}/${state.data.id}?${query()}`);
      }
      if (!res.ok) {
        const body = await readJson(res);
        throw new Error(body.error || `Download failed (${res.status}).`);
      }
      const url = URL.createObjectURL(await res.blob());
      const link = document.createElement("a");
      link.href = url;
      link.download = `${state.data.stem}-palette.${kind}`;
      document.body.append(link);
      link.click();
      link.remove();
      setTimeout(() => URL.revokeObjectURL(url), 10000);
    } catch (err) {
      toast(messageFor(err));
    } finally {
      button.disabled = false;
    }
  }

  // ---------- Rendering ----------

  function swatchButton(swatch) {
    const button = document.createElement("button");
    button.type = "button";
    button.className = "swatch";
    button.style.setProperty("--c", swatch.hex);
    button.dataset.hex = swatch.hex;
    const percent = (swatch.share * 100).toFixed(1);
    button.setAttribute("aria-label", `${swatch.hex}, ${percent}% of this row. Click to copy.`);
    return button;
  }

  function render(body) {
    state.data = body;
    for (const row of ROWS) {
      const container = document.querySelector(`[data-row="${row}"] .swatches`);
      const swatches = body.palette[row] || [];
      container.replaceChildren(...swatches.map(swatchButton));
      container.closest(".row").classList.toggle("is-empty", swatches.length === 0);
    }
    els.meta.textContent = `${body.filename} · ${body.width} × ${body.height}px`;
  }

  function setPreview(file) {
    if (state.previewUrl) URL.revokeObjectURL(state.previewUrl);
    state.previewUrl = URL.createObjectURL(file);
    els.preview.src = state.previewUrl;
  }

  function showResult() {
    els.drop.hidden = true;
    els.result.hidden = false;
    document.body.classList.add("has-result");
  }

  function reset() {
    state.seq++;
    state.file = null;
    state.data = null;
    if (state.previewUrl) URL.revokeObjectURL(state.previewUrl);
    state.previewUrl = null;
    els.preview.removeAttribute("src");
    els.file.value = "";
    els.result.hidden = true;
    els.drop.hidden = false;
    document.body.classList.remove("has-result");
    setBusy(false);
    hideError();
    els.drop.focus();
  }

  function setBusy(on) {
    els.drop.classList.toggle("is-busy", on);
    els.busy.hidden = !on;
    els.result.setAttribute("aria-busy", String(on));
  }

  function showError(message) {
    els.error.textContent = message;
    els.error.hidden = false;
  }

  function hideError() {
    els.error.hidden = true;
  }

  let toastTimer;
  function toast(message, color) {
    els.toast.replaceChildren();
    if (color) {
      const chip = document.createElement("span");
      chip.className = "toast-chip";
      chip.style.background = color;
      els.toast.append(chip);
    }
    els.toast.append(document.createTextNode(message));
    els.toast.classList.add("is-visible");
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => els.toast.classList.remove("is-visible"), 1800);
  }

  async function copyText(text) {
    try {
      await navigator.clipboard.writeText(text);
      return true;
    } catch {
      // Clipboard API needs a secure context; fall back for plain-http hosting.
      const area = document.createElement("textarea");
      area.value = text;
      area.setAttribute("readonly", "");
      area.style.position = "fixed";
      area.style.opacity = "0";
      document.body.append(area);
      area.select();
      let ok = false;
      try {
        ok = document.execCommand("copy");
      } catch {
        ok = false;
      }
      area.remove();
      return ok;
    }
  }

  // ---------- Events ----------

  els.drop.addEventListener("click", () => {
    if (!els.drop.classList.contains("is-busy")) els.file.click();
  });
  els.drop.addEventListener("keydown", (event) => {
    if (event.key === "Enter" || event.key === " ") {
      event.preventDefault();
      els.drop.click();
    }
  });
  els.file.addEventListener("change", () => upload(els.file.files[0]));

  const hasFiles = (event) => Boolean(event.dataTransfer) && [...event.dataTransfer.types].includes("Files");
  let dragDepth = 0;
  window.addEventListener("dragenter", (event) => {
    if (!hasFiles(event)) return;
    event.preventDefault();
    dragDepth += 1;
    document.body.classList.add("is-dragging");
  });
  window.addEventListener("dragover", (event) => {
    if (hasFiles(event)) event.preventDefault();
  });
  window.addEventListener("dragleave", (event) => {
    if (!hasFiles(event)) return;
    dragDepth = Math.max(0, dragDepth - 1);
    if (dragDepth === 0) document.body.classList.remove("is-dragging");
  });
  window.addEventListener("drop", (event) => {
    if (!hasFiles(event)) return;
    event.preventDefault();
    dragDepth = 0;
    document.body.classList.remove("is-dragging");
    const files = [...event.dataTransfer.files];
    upload(files.find((f) => f.type.startsWith("image/")) || files[0]);
  });

  window.addEventListener("paste", (event) => {
    const items = [...(event.clipboardData ? event.clipboardData.items : [])];
    const item = items.find((i) => i.kind === "file" && i.type.startsWith("image/"));
    if (!item) return;
    event.preventDefault();
    upload(item.getAsFile());
  });

  let sliderTimer;
  for (const [input, output] of [
    [els.spectrum, els.spectrumOut],
    [els.tone, els.toneOut],
  ]) {
    input.addEventListener("input", () => {
      output.textContent = input.value;
      clearTimeout(sliderTimer);
      sliderTimer = setTimeout(refresh, 200);
    });
  }

  els.result.addEventListener("click", async (event) => {
    const swatch = event.target.closest(".swatch");
    if (!swatch) return;
    const hex = swatch.dataset.hex;
    toast((await copyText(hex)) ? `Copied ${hex}` : `Couldn't copy ${hex}`, hex);
  });

  els.copyCss.addEventListener("click", async () => {
    if (!state.data) return;
    toast((await copyText(state.data.css)) ? "CSS variables copied" : "Couldn't copy to the clipboard");
  });
  els.downloadPng.addEventListener("click", () => download("png", els.downloadPng));
  els.downloadJson.addEventListener("click", () => download("json", els.downloadJson));
  els.newImage.addEventListener("click", reset);
})();

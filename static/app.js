// SwaraSRT — Interactive Telugu SRT to Voice Studio

const state = {
  filename: "telugu_audio.srt",
  cues: [],
  languages: [],
  voices: [],
  locale: "te-IN",
  voice: "te-IN-ShrutiNeural",
  mode: "continuous",
  activeJobId: null,
  activeJobVoices: [],
  activePlaybackVoice: "te-IN-ShrutiNeural",
  eventSource: null,
  chunkChips: new Map(),
  searchQuery: "",
  activeCueIdx: null,
  audioCtx: null,
  analyser: null,
  sourceConnected: false,
  rafId: null,
  toastTimer: null,
  activeCueBtn: null,
  earlyPreviewActive: false,
  videoAsset: null,
  targetDurationMs: null,
  embedVideoFile: null,
  embedAudioFile: null,
  batchItems: {},
  batchEventSource: null,
  transFileName: "",
  transSrtContent: "",
  transSelectedLocales: new Set(["te-IN", "hi-IN", "ta-IN", "kn-IN"]),
  lastTranslatedItems: [],
  pasteTarget: "studio",
};

// Elements
const el = {
  engineStatusPill: document.getElementById("engineStatusPill"),
  engineStatusText: document.getElementById("engineStatusText"),
  cacheCount: document.getElementById("cacheCount"),
  cacheSize: document.getElementById("cacheSize"),
  clearCacheBtn: document.getElementById("clearCacheBtn"),

  languageSelect: document.getElementById("languageSelect"),
  voiceSelect: document.getElementById("voiceSelect"),
  voiceLocaleBadge: document.getElementById("voiceLocaleBadge"),
  voiceGrid: document.getElementById("voiceGrid"),
  dualVoiceToggle: document.getElementById("dualVoiceToggle"),

  modeContinuousBtn: document.getElementById("modeContinuousBtn"),
  modeTimelineBtn: document.getElementById("modeTimelineBtn"),
  modeHintBadge: document.getElementById("modeHintBadge"),
  modeDescription: document.getElementById("modeDescription"),
  autoFitRow: document.getElementById("autoFitRow"),
  autoFitToggle: document.getElementById("autoFitToggle"),
  strictSlotRow: document.getElementById("strictSlotRow"),
  strictSlotToggle: document.getElementById("strictSlotToggle"),
  maxTempoGroup: document.getElementById("maxTempoGroup"),
  maxTempoSlider: document.getElementById("maxTempoSlider"),
  maxTempoVal: document.getElementById("maxTempoVal"),
  scaleSrtToggle: document.getElementById("scaleSrtToggle"),
  muxVideoToggle: document.getElementById("muxVideoToggle"),
  bgAudioGroup: document.getElementById("bgAudioGroup"),
  bgAudioSlider: document.getElementById("bgAudioSlider"),
  bgAudioVal: document.getElementById("bgAudioVal"),

  videoSyncBar: document.getElementById("videoSyncBar"),
  videoFileInput: document.getElementById("videoFileInput"),
  loadedVideoTitle: document.getElementById("loadedVideoTitle"),
  loadedVideoSub: document.getElementById("loadedVideoSub"),
  browseVideoBtn: document.getElementById("browseVideoBtn"),
  scaleSrtBtn: document.getElementById("scaleSrtBtn"),
  removeVideoBtn: document.getElementById("removeVideoBtn"),
  videoPreviewWrap: document.getElementById("videoPreviewWrap"),
  videoPreview: document.getElementById("videoPreview"),
  videoOverlayCaption: document.getElementById("videoOverlayCaption"),
  syncAuditBanner: document.getElementById("syncAuditBanner"),
  syncAuditStatus: document.getElementById("syncAuditStatus"),
  syncAuditDetails: document.getElementById("syncAuditDetails"),
  downloadSyncedSrtBtn: document.getElementById("downloadSyncedSrtBtn"),
  downloadMp4Btn: document.getElementById("downloadMp4Btn"),

  rateSlider: document.getElementById("rateSlider"),
  rateVal: document.getElementById("rateVal"),
  pitchSlider: document.getElementById("pitchSlider"),
  pitchVal: document.getElementById("pitchVal"),
  volumeSlider: document.getElementById("volumeSlider"),
  volumeVal: document.getElementById("volumeVal"),
  concurrencySlider: document.getElementById("concurrencySlider"),
  concurrencyVal: document.getElementById("concurrencyVal"),
  normalizeZwnjToggle: document.getElementById("normalizeZwnjToggle"),
  resetProsodyBtn: document.getElementById("resetProsodyBtn"),

  generateBtn: document.getElementById("generateBtn"),
  generateSpinner: document.getElementById("generateSpinner"),
  generateBtnText: document.getElementById("generateBtnText"),
  exportSrtBtn: document.getElementById("exportSrtBtn"),

  dropzone: document.getElementById("dropzone"),
  srtFileInput: document.getElementById("srtFileInput"),
  loadedFileTitle: document.getElementById("loadedFileTitle"),
  loadedFileSub: document.getElementById("loadedFileSub"),
  browseBtn: document.getElementById("browseBtn"),
  pasteOpenBtn: document.getElementById("pasteOpenBtn"),
  loadDemoBtn: document.getElementById("loadDemoBtn"),
  removeSrtBtn: document.getElementById("removeSrtBtn"),

  kpiCues: document.getElementById("kpiCues"),
  kpiDuration: document.getElementById("kpiDuration"),
  kpiTtfa: document.getElementById("kpiTtfa"),
  kpiElapsed: document.getElementById("kpiElapsed"),
  kpiCacheHit: document.getElementById("kpiCacheHit"),
  kpiSize: document.getElementById("kpiSize"),

  jobStatusBadge: document.getElementById("jobStatusBadge"),
  playerTrackTitle: document.getElementById("playerTrackTitle"),
  abSwitcher: document.getElementById("abSwitcher"),
  progressWrap: document.getElementById("progressWrap"),
  progressLabel: document.getElementById("progressLabel"),
  progressPct: document.getElementById("progressPct"),
  progressFill: document.getElementById("progressFill"),
  chunkMap: document.getElementById("chunkMap"),

  waveformCanvas: document.getElementById("waveformCanvas"),
  seekBar: document.getElementById("seekBar"),
  skipBackBtn: document.getElementById("skipBackBtn"),
  playPauseBtn: document.getElementById("playPauseBtn"),
  skipFwdBtn: document.getElementById("skipFwdBtn"),
  currentTimeLabel: document.getElementById("currentTimeLabel"),
  totalTimeLabel: document.getElementById("totalTimeLabel"),
  playEarlyBtn: document.getElementById("playEarlyBtn"),
  playbackSpeedSelect: document.getElementById("playbackSpeedSelect"),
  downloadMp3Btn: document.getElementById("downloadMp3Btn"),
  downloadZipBtn: document.getElementById("downloadZipBtn"),
  mainAudio: document.getElementById("mainAudio"),
  cueAudio: document.getElementById("cueAudio"),

  cueFilterCount: document.getElementById("cueFilterCount"),
  cueSearchInput: document.getElementById("cueSearchInput"),
  addCueBtn: document.getElementById("addCueBtn"),
  cueList: document.getElementById("cueList"),

  pasteModal: document.getElementById("pasteModal"),
  pasteModalTitle: document.getElementById("pasteModalTitle"),
  pasteTextarea: document.getElementById("pasteTextarea"),
  pasteCloseBtn: document.getElementById("pasteCloseBtn"),
  pasteCancelBtn: document.getElementById("pasteCancelBtn"),
  pasteApplyBtn: document.getElementById("pasteApplyBtn"),
  toast: document.getElementById("toast"),

  embedVideoInput: document.getElementById("embedVideoInput"),
  embedVideoName: document.getElementById("embedVideoName"),
  embedVideoBtn: document.getElementById("embedVideoBtn"),
  embedVideoClearBtn: document.getElementById("embedVideoClearBtn"),
  embedAudioInput: document.getElementById("embedAudioInput"),
  embedAudioName: document.getElementById("embedAudioName"),
  embedAudioBtn: document.getElementById("embedAudioBtn"),
  embedAudioClearBtn: document.getElementById("embedAudioClearBtn"),
  embedFitModeSelect: document.getElementById("embedFitModeSelect"),
  embedBgVolSlider: document.getElementById("embedBgVolSlider"),
  embedBgVolVal: document.getElementById("embedBgVolVal"),
  embedNewVolSlider: document.getElementById("embedNewVolSlider"),
  embedNewVolVal: document.getElementById("embedNewVolVal"),
  embedRunBtn: document.getElementById("embedRunBtn"),
  embedSpinner: document.getElementById("embedSpinner"),
  embedRunBtnText: document.getElementById("embedRunBtnText"),
  embedResult: document.getElementById("embedResult"),
  embedResultMeta: document.getElementById("embedResultMeta"),
  embedDownloadBtn: document.getElementById("embedDownloadBtn"),
  embedPreviewVideo: document.getElementById("embedPreviewVideo"),

  batchBulkDropzone: document.getElementById("batchBulkDropzone"),
  batchBulkInput: document.getElementById("batchBulkInput"),
  batchBulkBtn: document.getElementById("batchBulkBtn"),
  batchClearAllBtn: document.getElementById("batchClearAllBtn"),
  batchLangList: document.getElementById("batchLangList"),
  batchConcurrencySelect: document.getElementById("batchConcurrencySelect"),
  batchReadyCount: document.getElementById("batchReadyCount"),
  batchDownloadZipBtn: document.getElementById("batchDownloadZipBtn"),
  batchRunBtn: document.getElementById("batchRunBtn"),
  batchSpinner: document.getElementById("batchSpinner"),
  batchRunBtnText: document.getElementById("batchRunBtnText"),

  transFileInput: document.getElementById("transFileInput"),
  transFileName: document.getElementById("transFileName"),
  transChooseBtn: document.getElementById("transChooseBtn"),
  transPasteBtn: document.getElementById("transPasteBtn"),
  transUseLoadedBtn: document.getElementById("transUseLoadedBtn"),
  transSourceSelect: document.getElementById("transSourceSelect"),
  transTermsInput: document.getElementById("transTermsInput"),
  transSelectAllBtn: document.getElementById("transSelectAllBtn"),
  transClearTargetsBtn: document.getElementById("transClearTargetsBtn"),
  transTargetsGrid: document.getElementById("transTargetsGrid"),
  transStatusLabel: document.getElementById("transStatusLabel"),
  transZipBtn: document.getElementById("transZipBtn"),
  transSendBatchBtn: document.getElementById("transSendBatchBtn"),
  transRunBtn: document.getElementById("transRunBtn"),
  transSpinner: document.getElementById("transSpinner"),
  transRunBtnText: document.getElementById("transRunBtnText"),
  transResults: document.getElementById("transResults"),
};

// ---------- Utilities ----------

function toast(msg, duration = 3000) {
  el.toast.textContent = msg;
  el.toast.classList.remove("hidden");
  clearTimeout(state.toastTimer);
  state.toastTimer = setTimeout(() => el.toast.classList.add("hidden"), duration);
}

function fmtTime(sec) {
  if (!Number.isFinite(sec) || sec < 0) return "00:00";
  const s = Math.floor(sec);
  const h = Math.floor(s / 3600);
  const m = Math.floor((s % 3600) / 60);
  const r = s % 60;
  return h > 0
    ? `${h}:${String(m).padStart(2, "0")}:${String(r).padStart(2, "0")}`
    : `${String(m).padStart(2, "0")}:${String(r).padStart(2, "0")}`;
}

function fmtMs(ms) {
  if (ms == null || !Number.isFinite(ms)) return "—";
  return ms >= 1000 ? `${(ms / 1000).toFixed(2)}s` : `${Math.round(ms)}ms`;
}

function fmtBytes(bytes) {
  if (!bytes) return "—";
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(0)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
}

function fmtMsPrecise(ms) {
  if (ms == null || !Number.isFinite(ms)) return "00:00.000";
  const clamped = Math.max(0, Math.round(ms));
  const hrs = Math.floor(clamped / 3600000);
  const mins = Math.floor((clamped % 3600000) / 60000);
  const secs = Math.floor((clamped % 60000) / 1000);
  const millis = clamped % 1000;
  if (hrs > 0) {
    return `${String(hrs).padStart(2, "0")}:${String(mins).padStart(2, "0")}:${String(secs).padStart(2, "0")}.${String(millis).padStart(3, "0")}`;
  }
  return `${String(mins).padStart(2, "0")}:${String(secs).padStart(2, "0")}.${String(millis).padStart(3, "0")}`;
}

function parseDurationInput(raw) {
  const s = (raw || "").trim().replace(",", ".");
  if (!s) return null;
  const parts = s.split(":");
  try {
    if (parts.length === 1) {
      const sec = Number(parts[0]);
      return Number.isFinite(sec) && sec >= 0.5 ? Math.round(sec * 1000) : null;
    }
    if (parts.length === 2) {
      const m = Number(parts[0]), sec = Number(parts[1]);
      return Number.isFinite(m) && Number.isFinite(sec) ? Math.round((m * 60 + sec) * 1000) : null;
    }
    if (parts.length === 3) {
      const h = Number(parts[0]), m = Number(parts[1]), sec = Number(parts[2]);
      return Number.isFinite(h) && Number.isFinite(m) && Number.isFinite(sec)
        ? Math.round((h * 3600 + m * 60 + sec) * 1000)
        : null;
    }
  } catch {}
  return null;
}

function msToShortTs(ms) {
  const s = Math.floor(Math.max(0, ms) / 1000);
  const m = Math.floor(s / 60);
  const r = s % 60;
  return `${String(m).padStart(2, "0")}:${String(r).padStart(2, "0")}`;
}

// ---------- Health & Cache ----------

async function refreshHealth() {
  try {
    const res = await fetch("/api/health");
    const data = await res.json();
    const dot = el.engineStatusPill.querySelector(".dot");
    dot.className = "dot dot-ok";
    el.engineStatusText.textContent = data.ffmpeg_available
      ? "Engine ready · ffmpeg synced"
      : "Engine ready · Fast mode";
    el.cacheCount.textContent = data.cache.cached_segments;
    el.cacheSize.textContent = `${data.cache.cache_size_mb} MB`;
  } catch {
    const dot = el.engineStatusPill.querySelector(".dot");
    dot.className = "dot dot-err";
    el.engineStatusText.textContent = "Backend unreachable";
  }
}

el.clearCacheBtn.addEventListener("click", async () => {
  const res = await fetch("/api/cache", { method: "DELETE" });
  const data = await res.json();
  toast(`Cleared ${data.removed_files} cached segments.`);
  refreshHealth();
});

// ---------- Indian Language & Voice Catalog ----------

function getVoiceMeta(voiceId) {
  return state.voices.find((v) => v.id === voiceId) || {
    id: voiceId,
    name: voiceId.includes("Mohan") ? "Mohan" : "Shruti",
    native_name: "",
    gender: voiceId.includes("Mohan") ? "Male" : "Female",
    locale: state.locale,
    style: "Neural voice",
  };
}

function getLocaleVoices(locale = state.locale) {
  return state.voices.filter((v) => v.locale === locale);
}

function getLanguageName(locale = state.locale) {
  const lang = state.languages.find((l) => l.locale === locale);
  return lang ? lang.name : locale;
}

async function loadVoiceCatalog() {
  try {
    const res = await fetch("/api/voices");
    const data = await res.json();
    state.languages = data.languages || [];
    state.voices = data.voices || [];
    state.locale = data.default_locale || "te-IN";

    el.languageSelect.innerHTML = "";
    for (const lang of state.languages) {
      const opt = document.createElement("option");
      opt.value = lang.locale;
      opt.textContent = `${lang.name} (${lang.native_name}) — ${lang.locale}`;
      el.languageSelect.appendChild(opt);
    }
    el.languageSelect.value = state.locale;
    applyLocale(state.locale);
    renderBatchRows();
    renderTranslateTargets();
  } catch {
    toast("Failed to load Indian voice catalog.");
  }
}

function applyLocale(locale, preferredVoiceId = null) {
  state.locale = locale;
  el.voiceLocaleBadge.textContent = `${locale} Neural`;

  const locVoices = getLocaleVoices(locale);
  if (!locVoices.length) return;

  // Populate Voice Profile dropdown
  el.voiceSelect.innerHTML = "";
  for (const v of locVoices) {
    const opt = document.createElement("option");
    opt.value = v.id;
    opt.textContent = `${v.name} (${v.gender}) — ${v.id}`;
    el.voiceSelect.appendChild(opt);
  }

  const nextVoice =
    (preferredVoiceId && locVoices.some((v) => v.id === preferredVoiceId))
      ? preferredVoiceId
      : locVoices[0].id;
  state.voice = nextVoice;
  el.voiceSelect.value = nextVoice;

  renderVoiceCards(locVoices);
  // Update button label cleanly to reflect language when idle
  if (!el.generateSpinner || el.generateSpinner.classList.contains("hidden")) {
    el.generateBtnText.textContent = `Generate ${getLanguageName(locale)} Audio`;
  }
  // Re-render cue rows so per-cue override dropdowns reflect selected language voices
  if (state.cues.length > 0) {
    renderCues();
  }
}

function renderVoiceCards(locVoices) {
  el.voiceGrid.innerHTML = "";
  for (const v of locVoices) {
    const isFemale = v.gender === "Female";
    const card = document.createElement("button");
    card.type = "button";
    card.className = `voice-card${v.id === state.voice ? " active" : ""}`;
    card.dataset.voice = v.id;

    const top = document.createElement("div");
    top.className = "voice-card-top";
    top.innerHTML = `
      <span class="voice-avatar ${isFemale ? "avatar-female" : "avatar-male"}">${isFemale ? "F" : "M"}</span>
      <div class="voice-meta">
        <div class="voice-name">${v.name} <span class="te-inline">${v.native_name || ""}</span></div>
        <div class="voice-gender">${v.gender} · ${v.style}</div>
      </div>
      <span class="voice-check" aria-hidden="true">✓</span>
    `;

    const bottom = document.createElement("div");
    bottom.className = "voice-card-bottom";
    const idSpan = document.createElement("span");
    idSpan.className = "voice-id";
    idSpan.textContent = v.id;
    const sampleBtn = document.createElement("span");
    sampleBtn.className = "sample-btn";
    sampleBtn.setAttribute("role", "button");
    sampleBtn.setAttribute("tabindex", "0");
    sampleBtn.dataset.sample = v.id;
    sampleBtn.title = `Hear instant ${v.name} sample`;
    sampleBtn.textContent = "▶ Sample";
    sampleBtn.addEventListener("click", (e) => {
      e.stopPropagation();
      playVoiceSample(v.id, sampleBtn);
    });
    bottom.append(idSpan, sampleBtn);

    card.append(top, bottom);
    card.addEventListener("click", (e) => {
      if (e.target.closest(".sample-btn")) return;
      setVoice(v.id);
    });
    el.voiceGrid.appendChild(card);
  }
}

async function playVoiceSample(voiceId, btn) {
  const meta = getVoiceMeta(voiceId);
  const orig = btn.textContent;
  btn.textContent = "Loading…";
  try {
    const params = new URLSearchParams({
      voice: voiceId,
      rate_percent: el.rateSlider.value,
      pitch_hz: el.pitchSlider.value,
      volume_percent: el.volumeSlider.value,
    });
    el.mainAudio.pause();
    el.cueAudio.src = `/api/preview?${params.toString()}&_=${Date.now()}`;
    await el.cueAudio.play();
    toast(`Playing ${meta.name} (${meta.gender}) sample`);
  } catch {
    toast("Unable to play sample — check internet connection for neural voices.");
  } finally {
    setTimeout(() => { btn.textContent = orig; }, 450);
  }
}

function setVoice(voiceId) {
  state.voice = voiceId;
  if (el.voiceSelect.value !== voiceId) {
    el.voiceSelect.value = voiceId;
  }
  el.voiceGrid.querySelectorAll(".voice-card").forEach((card) => {
    card.classList.toggle("active", card.dataset.voice === voiceId);
  });
}

el.languageSelect.addEventListener("change", () => {
  applyLocale(el.languageSelect.value);
  toast(`Switched language to ${getLanguageName(el.languageSelect.value)}`);
});

el.voiceSelect.addEventListener("change", () => {
  setVoice(el.voiceSelect.value);
});

function setMode(mode) {
  state.mode = mode;
  el.modeContinuousBtn.classList.toggle("active", mode === "continuous");
  el.modeTimelineBtn.classList.toggle("active", mode === "timeline");
  if (mode === "continuous") {
    el.modeHintBadge.textContent = "Fastest";
    el.modeDescription.textContent =
      "Groups adjacent cues into natural sentence chunks synthesized in parallel for minimal latency and smooth narration.";
    el.autoFitRow.classList.add("hidden");
    el.strictSlotRow.classList.add("hidden");
    el.maxTempoGroup.classList.add("hidden");
  } else {
    el.modeHintBadge.textContent = "Exact Sync";
    el.modeDescription.textContent =
      "Aligns every cue to its exact SRT start timestamp with optional tempo fitting so audio stays locked to video.";
    el.autoFitRow.classList.remove("hidden");
    el.strictSlotRow.classList.remove("hidden");
    el.maxTempoGroup.classList.remove("hidden");
  }
}

el.modeContinuousBtn.addEventListener("click", () => setMode("continuous"));
el.modeTimelineBtn.addEventListener("click", () => setMode("timeline"));

function syncSliderLabels() {
  const r = Number(el.rateSlider.value);
  const p = Number(el.pitchSlider.value);
  const v = Number(el.volumeSlider.value);
  el.rateVal.textContent = `${r >= 0 ? "+" : ""}${r}%`;
  el.pitchVal.textContent = `${p >= 0 ? "+" : ""}${p}Hz`;
  el.volumeVal.textContent = `${v >= 0 ? "+" : ""}${v}%`;
  el.concurrencyVal.textContent = `${el.concurrencySlider.value}×`;
  el.maxTempoVal.textContent = `${Number(el.maxTempoSlider.value).toFixed(2)}×`;
  el.bgAudioVal.textContent = `${el.bgAudioSlider.value}%`;
}

[
  el.rateSlider,
  el.pitchSlider,
  el.volumeSlider,
  el.concurrencySlider,
  el.maxTempoSlider,
  el.bgAudioSlider,
].forEach((s) => s.addEventListener("input", syncSliderLabels));

el.resetProsodyBtn.addEventListener("click", () => {
  el.rateSlider.value = 0;
  el.pitchSlider.value = 0;
  el.volumeSlider.value = 0;
  el.concurrencySlider.value = 6;
  syncSliderLabels();
});

// ---------- SRT Loading & Parsing ----------

function applyParsedScript(data) {
  state.filename = data.filename || "telugu_script.srt";
  state.cues = data.cues || [];
  el.loadedFileTitle.textContent = state.filename;
  el.loadedFileSub.textContent = `${data.summary.cue_count} cues · ${data.summary.total_words} words · ${data.summary.total_chars.toLocaleString()} chars`;
  el.kpiCues.textContent = data.summary.cue_count;
  el.kpiDuration.textContent = data.summary.duration_precise || data.summary.duration_formatted;
  el.generateBtn.disabled = state.cues.length === 0;
  el.exportSrtBtn.disabled = state.cues.length === 0;
  el.removeSrtBtn.classList.toggle("hidden", state.cues.length === 0);
  renderCues();
  toast(`Loaded ${state.cues.length} cues from ${state.filename}`);
}

el.removeSrtBtn.addEventListener("click", () => {
  state.filename = "telugu_audio.srt";
  state.cues = [];
  state.activeCueIdx = null;
  state.searchQuery = "";
  el.cueSearchInput.value = "";
  el.loadedFileTitle.innerHTML = "Drop your Telugu <code>.srt</code> file here";
  el.loadedFileSub.textContent =
    "Supports UTF-8 & UTF-16 SRT · Instant parsing · Mixed Telugu + English preserved";
  el.kpiCues.textContent = "0";
  el.kpiDuration.textContent = "00:00";
  el.generateBtn.disabled = true;
  el.exportSrtBtn.disabled = true;
  el.removeSrtBtn.classList.add("hidden");
  el.videoOverlayCaption.textContent = "";
  renderCues();
  toast("Removed SRT file.");
});

// ---------- Video Upload, Exact Length Probe & SRT Scaling ----------

async function uploadVideoFile(file) {
  const origText = el.browseVideoBtn.textContent;
  el.browseVideoBtn.textContent = "Probing…";
  el.browseVideoBtn.disabled = true;
  el.loadedVideoTitle.textContent = `Uploading ${file.name}…`;
  try {
    const fd = new FormData();
    fd.append("file", file);
    const res = await fetch("/api/upload-video", { method: "POST", body: fd });
    const data = await res.json();
    if (!res.ok) throw new Error(data.detail || "Video upload failed");

    state.videoAsset = data;
    state.targetDurationMs = data.duration_ms;
    el.loadedVideoTitle.textContent = `${data.filename}`;
    const resText = data.width && data.height ? ` · ${data.width}×${data.height}` : "";
    const fpsText = data.fps ? ` @ ${data.fps} fps` : "";
    const audioText = data.has_audio ? " · Has original audio" : " · Video only";
    el.loadedVideoSub.textContent = `Exact length: ${data.duration_formatted} (${(data.duration_ms / 1000).toFixed(3)}s)${resText}${fpsText}${audioText}`;
    el.removeVideoBtn.classList.remove("hidden");
    el.bgAudioGroup.classList.toggle("hidden", !data.has_audio);
    el.videoPreview.src = data.preview_url;
    el.videoPreviewWrap.classList.remove("hidden");

    // Recommend SRT Time-Synced mode when a video is uploaded
    setMode("timeline");
    toast(`Video length detected: ${data.duration_formatted} — switched to SRT Time-Synced mode!`);
  } catch (err) {
    el.loadedVideoTitle.textContent = "Optional: Upload video for exact length sync & MP4 mux";
    toast(`Video error: ${err.message}`, 4500);
  } finally {
    el.browseVideoBtn.textContent = origText;
    el.browseVideoBtn.disabled = false;
  }
}

el.browseVideoBtn.addEventListener("click", () => el.videoFileInput.click());
el.videoFileInput.addEventListener("change", (e) => {
  if (e.target.files?.[0]) uploadVideoFile(e.target.files[0]);
  e.target.value = "";
});

["dragenter", "dragover"].forEach((evt) => {
  el.videoSyncBar.addEventListener(evt, (e) => {
    e.preventDefault();
    el.videoSyncBar.classList.add("dragover");
  });
});
["dragleave", "drop"].forEach((evt) => {
  el.videoSyncBar.addEventListener(evt, (e) => {
    e.preventDefault();
    el.videoSyncBar.classList.remove("dragover");
  });
});
el.videoSyncBar.addEventListener("drop", (e) => {
  const file = e.dataTransfer?.files?.[0];
  if (file) uploadVideoFile(file);
});

el.removeVideoBtn.addEventListener("click", async () => {
  if (state.videoAsset?.video_id) {
    await fetch(`/api/videos/${state.videoAsset.video_id}`, { method: "DELETE" }).catch(() => {});
  }
  state.videoAsset = null;
  state.targetDurationMs = null;
  el.loadedVideoTitle.textContent = "Optional: Upload video for exact length sync & MP4 mux";
  el.loadedVideoSub.textContent =
    "Auto-detects exact duration (ms), resolution & fps for synced audio & MP4 mux";
  el.removeVideoBtn.classList.add("hidden");
  el.bgAudioGroup.classList.add("hidden");
  el.videoPreview.removeAttribute("src");
  el.videoPreviewWrap.classList.add("hidden");
  el.videoOverlayCaption.textContent = "";
  toast("Removed uploaded video.");
});

el.scaleSrtBtn.addEventListener("click", async () => {
  if (!state.cues.length) return toast("Load an SRT file first.");
  const targetMs = state.videoAsset?.duration_ms || null;
  if (!targetMs) return toast("Upload a video first to match SRT length.");
  try {
    const res = await fetch("/api/scale-srt", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        cues: state.cues.map((c) => ({
          index: c.index,
          start_ms: c.start_ms,
          end_ms: c.end_ms,
          text: c.text,
          voice: c.voice || null,
        })),
        target_duration_ms: targetMs,
        preserve_lead_in: true,
      }),
    });
    const data = await res.json();
    if (!res.ok) throw new Error(data.detail || "Scale failed");
    state.cues = data.cues;
    state.targetDurationMs = data.target_duration_ms;
    el.kpiDuration.textContent = data.summary.duration_precise || data.summary.duration_formatted;
    renderCues();
    toast(`Scaled ${state.cues.length} cues to match video length ${data.target_formatted}!`);
  } catch (err) {
    toast(`Scale error: ${err.message}`);
  }
});

async function uploadSrtFile(file) {
  const fd = new FormData();
  fd.append("file", file);
  const norm = el.normalizeZwnjToggle.checked ? "true" : "false";
  try {
    const res = await fetch(`/api/parse-srt?normalize_zwnj=${norm}`, {
      method: "POST",
      body: fd,
    });
    const data = await res.json();
    if (!res.ok) throw new Error(data.detail || "Failed to parse SRT");
    applyParsedScript(data);
  } catch (err) {
    toast(`Error: ${err.message}`);
  }
}

el.browseBtn.addEventListener("click", () => el.srtFileInput.click());
el.srtFileInput.addEventListener("change", (e) => {
  if (e.target.files?.[0]) uploadSrtFile(e.target.files[0]);
  e.target.value = "";
});

["dragenter", "dragover"].forEach((evt) => {
  el.dropzone.addEventListener(evt, (e) => {
    e.preventDefault();
    el.dropzone.classList.add("dragover");
  });
});

["dragleave", "drop"].forEach((evt) => {
  el.dropzone.addEventListener(evt, (e) => {
    e.preventDefault();
    el.dropzone.classList.remove("dragover");
  });
});

el.dropzone.addEventListener("drop", (e) => {
  const file = e.dataTransfer?.files?.[0];
  if (file) uploadSrtFile(file);
});

el.loadDemoBtn.addEventListener("click", async () => {
  const norm = el.normalizeZwnjToggle.checked ? "true" : "false";
  el.loadDemoBtn.textContent = "Loading…";
  try {
    const res = await fetch(`/api/demo-srt?normalize_zwnj=${norm}`);
    const data = await res.json();
    if (!res.ok) throw new Error(data.detail || "Demo SRT unavailable");
    applyParsedScript(data);
  } catch (err) {
    toast(`Error: ${err.message}`);
  } finally {
    el.loadDemoBtn.textContent = "Load Demo SRT";
  }
});

// Paste Modal (shared cleanly between main studio & SRT Translator)
function closePasteModal() {
  el.pasteModal.classList.add("hidden");
}
el.pasteOpenBtn.addEventListener("click", () => {
  state.pasteTarget = "studio";
  if (el.pasteModalTitle) el.pasteModalTitle.textContent = "Paste SRT or Text Script";
  el.pasteModal.classList.remove("hidden");
});
el.pasteCloseBtn.addEventListener("click", closePasteModal);
el.pasteCancelBtn.addEventListener("click", closePasteModal);
el.pasteApplyBtn.addEventListener("click", async () => {
  const content = el.pasteTextarea.value.trim();
  if (!content) return toast("Please paste SRT or script text first.");

  if (state.pasteTarget === "translator") {
    state.transFileName = "pasted_script.srt";
    state.transSrtContent = content;
    const isSrt = content.includes("-->");
    el.transFileName.textContent = isSrt ? "pasted_script.srt (SRT)" : "pasted_script.srt (plain text)";
    el.transFileName.classList.add("has-file");
    updateTranslateBtn();
    closePasteModal();
    toast("Pasted script loaded into SRT Translator!");
    return;
  }

  try {
    const res = await fetch("/api/parse-text", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        content,
        normalize_zwnj: el.normalizeZwnjToggle.checked,
      }),
    });
    const data = await res.json();
    if (!res.ok) throw new Error(data.detail || "Parse failed");
    applyParsedScript(data);
    closePasteModal();
  } catch (err) {
    toast(`Error: ${err.message}`);
  }
});

// Export Cleaned SRT
el.exportSrtBtn.addEventListener("click", async () => {
  const res = await fetch("/api/export-srt", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ cues: state.cues }),
  });
  if (!res.ok) return toast("Failed to export SRT");
  const blob = await res.blob();
  const a = document.createElement("a");
  a.href = URL.createObjectURL(blob);
  a.download = `${state.filename.replace(/\.srt$/i, "")}_cleaned.srt`;
  a.click();
  URL.revokeObjectURL(a.href);
});

// ---------- Cue List Rendering & Instant Cue Streaming ----------

function renderCues() {
  const q = state.searchQuery.trim().toLowerCase();
  const visible = state.cues.filter(
    (c) =>
      !q ||
      c.text.toLowerCase().includes(q) ||
      String(c.index).includes(q)
  );
  el.cueFilterCount.textContent = `${visible.length} shown`;

  if (state.cues.length === 0) {
    el.cueList.innerHTML = `
      <div class="empty-state">
        <div class="empty-icon">♪</div>
        <div class="empty-title">No SRT loaded yet</div>
        <p>Click <strong>Load Demo SRT</strong> to load the attached Telugu Linux SRT, or drop a file above.</p>
      </div>`;
    return;
  }

  const frag = document.createDocumentFragment();
  for (const cue of visible) {
    const row = document.createElement("div");
    row.className = "cue-row";
    row.dataset.cueIndex = String(cue.index);
    if (state.activeCueIdx === cue.index) row.classList.add("active-cue");

    const meta = document.createElement("div");
    meta.className = "cue-meta";
    const num = document.createElement("span");
    num.className = "cue-num";
    num.textContent = `#${cue.index}`;
    const tsBtn = document.createElement("button");
    tsBtn.type = "button";
    tsBtn.className = "cue-ts";
    tsBtn.title = "Seek audio to this cue timestamp";
    tsBtn.textContent = `${msToShortTs(cue.start_ms)} → ${msToShortTs(cue.end_ms)}`;
    tsBtn.addEventListener("click", () => {
      if (el.mainAudio.src && Number.isFinite(el.mainAudio.duration)) {
        const t = Math.min(el.mainAudio.duration, cue.start_ms / 1000);
        el.mainAudio.currentTime = t;
        if (state.videoAsset) el.videoPreview.currentTime = t;
        el.mainAudio.play().catch(() => {});
      }
    });
    meta.append(num, tsBtn);

    const ta = document.createElement("textarea");
    ta.className = "cue-text";
    ta.value = cue.text;
    ta.rows = 2;
    ta.addEventListener("input", () => {
      cue.text = ta.value;
    });

    const actions = document.createElement("div");
    actions.className = "cue-actions";

    const vSel = document.createElement("select");
    vSel.className = "cue-voice-select";
    vSel.title = "Per-cue voice override";
    const autoOpt = document.createElement("option");
    autoOpt.value = "";
    autoOpt.textContent = "Auto";
    vSel.appendChild(autoOpt);
    for (const lv of getLocaleVoices()) {
      const o = document.createElement("option");
      o.value = lv.id;
      o.textContent = `${lv.gender[0]} · ${lv.name}`;
      vSel.appendChild(o);
    }
    if (cue.voice && !getLocaleVoices().some((lv) => lv.id === cue.voice)) {
      const ov = getVoiceMeta(cue.voice);
      const extra = document.createElement("option");
      extra.value = ov.id;
      extra.textContent = `${ov.gender[0]} · ${ov.name}`;
      vSel.appendChild(extra);
    }
    vSel.value = cue.voice || "";
    vSel.addEventListener("change", () => {
      cue.voice = vSel.value || null;
    });

    const playBtn = document.createElement("button");
    playBtn.type = "button";
    playBtn.className = "cue-play-btn";
    playBtn.textContent = "▶ Stream";
    playBtn.title = "Instant low-latency preview of this cue";
    playBtn.addEventListener("click", () => streamSingleCue(cue, playBtn));

    const delBtn = document.createElement("button");
    delBtn.type = "button";
    delBtn.className = "cue-del-btn";
    delBtn.textContent = "✕";
    delBtn.title = "Remove cue";
    delBtn.addEventListener("click", () => {
      state.cues = state.cues.filter((c) => c.index !== cue.index);
      el.kpiCues.textContent = state.cues.length;
      if (state.cues.length === 0) {
        el.generateBtn.disabled = true;
        el.exportSrtBtn.disabled = true;
        el.removeSrtBtn.classList.add("hidden");
      }
      renderCues();
    });

    actions.append(vSel, playBtn, delBtn);
    row.append(meta, ta, actions);
    frag.appendChild(row);
  }

  el.cueList.innerHTML = "";
  el.cueList.appendChild(frag);
}

el.cueSearchInput.addEventListener("input", () => {
  state.searchQuery = el.cueSearchInput.value;
  renderCues();
});

el.addCueBtn.addEventListener("click", () => {
  const last = state.cues[state.cues.length - 1];
  const nextIdx = last ? last.index + 1 : 1;
  const start = last ? last.end_ms + 300 : 0;
  state.cues.push({
    index: nextIdx,
    start_ms: start,
    end_ms: start + 4000,
    text: "కొత్త తెలుగు వాక్యం ఇక్కడ టైప్ చేయండి.",
    voice: null,
  });
  el.kpiCues.textContent = state.cues.length;
  el.generateBtn.disabled = false;
  el.exportSrtBtn.disabled = false;
  el.removeSrtBtn.classList.remove("hidden");
  renderCues();
  el.cueList.scrollTop = el.cueList.scrollHeight;
});

async function streamSingleCue(cue, btn) {
  if (!cue.text.trim()) return;
  if (state.activeCueBtn) {
    state.activeCueBtn.classList.remove("playing");
    state.activeCueBtn.textContent = "▶ Stream";
  }
  state.activeCueBtn = btn;
  btn.textContent = "…";
  btn.classList.add("playing");

  const t0 = performance.now();
  try {
    el.mainAudio.pause();
    const res = await fetch("/api/stream-cue", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        text: cue.text,
        voice: cue.voice || state.voice,
        rate_percent: Number(el.rateSlider.value),
        pitch_hz: Number(el.pitchSlider.value),
        volume_percent: Number(el.volumeSlider.value),
        normalize_zwnj: el.normalizeZwnjToggle.checked,
      }),
    });
    if (!res.ok) throw new Error("Cue stream failed");
    const blob = await res.blob();
    const url = URL.createObjectURL(blob);
    el.cueAudio.src = url;
    await el.cueAudio.play();
    const latency = Math.round(performance.now() - t0);
    btn.textContent = `■ ${latency}ms`;
    el.cueAudio.onended = () => {
      btn.classList.remove("playing");
      btn.textContent = "▶ Stream";
      URL.revokeObjectURL(url);
    };
    refreshHealth();
  } catch (err) {
    btn.classList.remove("playing");
    btn.textContent = "▶ Stream";
    toast(`Preview failed: ${err.message}`);
  }
}

// ---------- Concurrent Synthesis Job + SSE ----------

function setGeneratingUI(active) {
  el.generateBtn.disabled = active || state.cues.length === 0;
  el.generateSpinner.classList.toggle("hidden", !active);
  el.generateBtnText.textContent = active
    ? "Synthesizing..."
    : `Generate ${getLanguageName()} Audio`;
}

function setStatusBadge(status, label) {
  el.jobStatusBadge.className = `status-badge ${status}`;
  el.jobStatusBadge.textContent = label;
}

el.generateBtn.addEventListener("click", async () => {
  if (!state.cues.length) return;
  if (state.eventSource) {
    state.eventSource.close();
    state.eventSource = null;
  }

  state.earlyPreviewActive = false;
  state.chunkChips.clear();
  el.chunkMap.innerHTML = "";
  el.progressWrap.classList.remove("hidden");
  el.progressFill.style.width = "0%";
  el.progressPct.textContent = "0%";
  el.progressLabel.textContent = "Dispatching parallel TTS workers…";
  el.playEarlyBtn.classList.add("hidden");
  el.abSwitcher.classList.add("hidden");
  el.downloadZipBtn.classList.add("hidden");
  el.downloadSyncedSrtBtn.classList.add("hidden");
  el.downloadMp4Btn.classList.add("hidden");
  el.syncAuditBanner.classList.add("hidden");
  el.downloadMp3Btn.classList.add("disabled-link");
  el.kpiTtfa.textContent = "—";
  el.kpiElapsed.textContent = "—";
  el.kpiCacheHit.textContent = "—";
  el.kpiSize.textContent = "—";

  setGeneratingUI(true);
  setStatusBadge("running", "Running");

  const parsedTarget = state.videoAsset?.duration_ms || null;

  const payload = {
    title: state.filename,
    cues: state.cues.map((c) => ({
      index: c.index,
      start_ms: c.start_ms,
      end_ms: c.end_ms,
      text: c.text,
      voice: c.voice || null,
    })),
    voice: state.voice,
    mode: state.mode,
    dual_voice: el.dualVoiceToggle.checked,
    rate_percent: Number(el.rateSlider.value),
    pitch_hz: Number(el.pitchSlider.value),
    volume_percent: Number(el.volumeSlider.value),
    concurrency: Number(el.concurrencySlider.value),
    normalize_zwnj: el.normalizeZwnjToggle.checked,
    auto_fit_tempo: el.autoFitToggle.checked,
    strict_slot: el.strictSlotToggle.checked,
    max_tempo: Number(el.maxTempoSlider.value),
    video_id: state.videoAsset?.video_id || null,
    target_duration_ms: parsedTarget,
    scale_srt_to_target: el.scaleSrtToggle.checked,
    mux_video: el.muxVideoToggle.checked && Boolean(state.videoAsset),
    bg_audio_volume: Number(el.bgAudioSlider.value) / 100.0,
  };

  try {
    const res = await fetch("/api/jobs", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    const job = await res.json();
    if (!res.ok) throw new Error(job.detail || "Failed to start job");

    state.activeJobId = job.job_id;
    state.activeJobVoices = job.target_voices;
    state.activePlaybackVoice = state.voice;
    const vMeta = getVoiceMeta(state.voice);
    el.playerTrackTitle.textContent = `${state.filename} · ${
      el.dualVoiceToggle.checked
        ? `${getLanguageName(vMeta.locale)} (Female & Male)`
        : `${vMeta.name} (${vMeta.gender})`
    }`;

    subscribeJobEvents(job.job_id);
  } catch (err) {
    setGeneratingUI(false);
    setStatusBadge("error", "Error");
    el.progressLabel.textContent = err.message;
    toast(`Error: ${err.message}`);
  }
});

function updateChunkMap(lastChunk) {
  if (!lastChunk) return;
  const key = `${lastChunk.voice}_${lastChunk.chunk_index}`;
  let chip = state.chunkChips.get(key);
  if (!chip) {
    chip = document.createElement("span");
    chip.className = "chunk-chip";
    state.chunkChips.set(key, chip);
    el.chunkMap.appendChild(chip);
  }
  const tag = getVoiceMeta(lastChunk.voice).gender === "Female" ? "F" : "M";
  chip.className = `chunk-chip ${lastChunk.cache_hit ? "hit" : "ready"}`;
  chip.textContent = `${tag}${lastChunk.chunk_index + 1} · ${
    lastChunk.cache_hit ? "cache" : `${Math.round(lastChunk.latency_ms)}ms`
  }`;
}

function subscribeJobEvents(jobId) {
  const es = new EventSource(`/api/jobs/${jobId}/events`);
  state.eventSource = es;

  es.addEventListener("progress", (evt) => {
    const data = JSON.parse(evt.data);
    el.progressFill.style.width = `${data.progress_pct}%`;
    el.progressPct.textContent = `${data.progress_pct}%`;
    el.progressLabel.textContent =
      data.status === "merging"
        ? "Aligning audio timeline to exact duration…"
        : data.status === "muxing"
        ? "Muxing synced Telugu voice into MP4 video…"
        : `Synthesized ${data.completed_chunks} / ${data.total_chunks} chunks`;
    el.kpiElapsed.textContent = fmtMs(data.elapsed_ms);
    if (data.first_audio_ms) el.kpiTtfa.textContent = fmtMs(data.first_audio_ms);
    if (data.completed_chunks > 0) el.kpiCacheHit.textContent = `${data.cache_hit_pct}%`;
    if (data.total_bytes > 0) el.kpiSize.textContent = fmtBytes(data.total_bytes);
    if (data.first_chunk_ready && data.status === "running") {
      el.playEarlyBtn.classList.remove("hidden");
    }
    updateChunkMap(data.last_chunk);
  });

  es.addEventListener("done", (evt) => {
    const data = JSON.parse(evt.data);
    es.close();
    state.eventSource = null;
    setGeneratingUI(false);
    setStatusBadge("done", "Ready");
    el.playEarlyBtn.classList.add("hidden");
    el.progressFill.style.width = "100%";
    el.progressPct.textContent = "100%";
    el.progressLabel.textContent = `Complete · ${data.total_chunks} chunks in ${fmtMs(data.elapsed_ms)}`;

    if (data.first_audio_ms) el.kpiTtfa.textContent = fmtMs(data.first_audio_ms);
    el.kpiElapsed.textContent = fmtMs(data.elapsed_ms);
    el.kpiCacheHit.textContent = `${data.cache_hit_pct}%`;
    el.kpiSize.textContent = fmtBytes(data.total_bytes);

    // Load final audio track
    const primaryVoice = data.output_voices.includes(state.voice)
      ? state.voice
      : data.output_voices[0];
    state.activePlaybackVoice = primaryVoice;
    loadMainTrack(jobId, primaryVoice, false);

    // Show exact sync accuracy banner
    if (data.sync_report) {
      const rep = data.sync_report;
      const absDrift = Math.abs(rep.drift_ms || 0);
      const exact = absDrift <= 80 && !rep.cues_overflow;
      el.syncAuditBanner.classList.remove("hidden");
      el.syncAuditBanner.classList.toggle("warn", !exact);
      el.syncAuditStatus.textContent = exact ? "EXACT SYNC ✓" : "SYNC CHECK";
      const fitNote = rep.cues_fitted ? ` · ${rep.cues_fitted} cues fitted` : "";
      const tempoNote =
        rep.max_tempo_used && rep.max_tempo_used > 1.01
          ? ` · max ${rep.max_tempo_used}× / avg ${rep.avg_tempo_used}×`
          : " · 1.00× natural";
      const trimNote =
        rep.silence_trimmed_ms && rep.silence_trimmed_ms > 500
          ? ` · trimmed ${(rep.silence_trimmed_ms / 1000).toFixed(1)}s dead air`
          : "";
      const overNote = rep.cues_overflow ? ` · ${rep.cues_overflow} clipped at cap` : "";
      el.syncAuditDetails.textContent = `Target: ${rep.target_formatted} · Output: ${rep.output_formatted} · Δ ${rep.drift_ms >= 0 ? "+" : ""}${rep.drift_ms}ms${tempoNote}${trimNote}${fitNote}${overNote}`;
    }

    // Download Synced SRT
    if (data.has_synced_srt) {
      el.downloadSyncedSrtBtn.href = `/api/jobs/${jobId}/synced-srt`;
      el.downloadSyncedSrtBtn.classList.remove("hidden");
    }

    // Download Muxed MP4 if video was uploaded & muxed
    if (data.muxed_voices && data.muxed_voices.length > 0) {
      const mv = data.muxed_voices.includes(primaryVoice) ? primaryVoice : data.muxed_voices[0];
      el.downloadMp4Btn.href = `/api/jobs/${jobId}/video?voice=${encodeURIComponent(mv)}&download=true`;
      el.downloadMp4Btn.classList.remove("hidden");
    }

    // Setup A/B voice switcher if both generated
    if (data.output_voices.length > 1) {
      el.abSwitcher.innerHTML = `<span class="ab-label">A/B Voice</span>`;
      for (const vid of data.output_voices) {
        const vm = getVoiceMeta(vid);
        const btn = document.createElement("button");
        btn.type = "button";
        btn.className = `ab-btn${vid === primaryVoice ? " active" : ""}`;
        btn.dataset.abVoice = vid;
        btn.textContent = `${vm.gender} · ${vm.name}`;
        btn.addEventListener("click", () => switchAbVoice(vid));
        el.abSwitcher.appendChild(btn);
      }
      el.abSwitcher.classList.remove("hidden");
      el.downloadZipBtn.href = `/api/jobs/${jobId}/bundle`;
      el.downloadZipBtn.classList.remove("hidden");
    }

    refreshHealth();
    toast(`Audio ready in ${fmtMs(data.elapsed_ms)}! (TTFA ${fmtMs(data.first_audio_ms)})`);
  });

  es.addEventListener("error", (evt) => {
    es.close();
    state.eventSource = null;
    setGeneratingUI(false);
    setStatusBadge("error", "Error");
    try {
      const data = JSON.parse(evt.data);
      el.progressLabel.textContent = `Error: ${data.error}`;
      toast(`Generation error: ${data.error}`, 5000);
    } catch {
      el.progressLabel.textContent = "Connection lost during synthesis.";
    }
  });
}

el.playEarlyBtn.addEventListener("click", () => {
  if (!state.activeJobId) return;
  el.cueAudio.pause();
  el.mainAudio.src = `/api/jobs/${state.activeJobId}/chunk/0`;
  enablePlayerControls(true);
  el.mainAudio.play().catch(() => {});
  toast("Streaming Chunk 1 while remaining chunks finish in parallel!");
});

function loadMainTrack(jobId, voiceId, preservePosition) {
  const prevTime = preservePosition ? el.mainAudio.currentTime : 0;
  const wasPlaying = preservePosition && !el.mainAudio.paused;
  const src = `/api/jobs/${jobId}/audio?voice=${encodeURIComponent(voiceId)}`;
  el.mainAudio.src = src;
  el.mainAudio.playbackRate = Number(el.playbackSpeedSelect.value);
  el.downloadMp3Btn.href = `${src}&download=true`;
  el.downloadMp3Btn.classList.remove("disabled-link");
  enablePlayerControls(true);

  if (preservePosition) {
    el.mainAudio.addEventListener(
      "loadedmetadata",
      () => {
        el.mainAudio.currentTime = Math.min(prevTime, el.mainAudio.duration || prevTime);
        if (wasPlaying) el.mainAudio.play().catch(() => {});
      },
      { once: true }
    );
  }
}

function switchAbVoice(vid) {
  if (!state.activeJobId || vid === state.activePlaybackVoice) return;
  state.activePlaybackVoice = vid;
  el.abSwitcher.querySelectorAll(".ab-btn").forEach((b) =>
    b.classList.toggle("active", b.dataset.abVoice === vid)
  );
  loadMainTrack(state.activeJobId, vid, true);
  if (!el.downloadMp4Btn.classList.contains("hidden")) {
    el.downloadMp4Btn.href = `/api/jobs/${state.activeJobId}/video?voice=${encodeURIComponent(vid)}&download=true`;
  }
  const vm = getVoiceMeta(vid);
  toast(`Switched to ${vm.name} (${vm.gender})`);
}

// ---------- Audio Player & Live Waveform ----------

function enablePlayerControls(enabled) {
  el.playPauseBtn.disabled = !enabled;
  el.skipBackBtn.disabled = !enabled;
  el.skipFwdBtn.disabled = !enabled;
  el.seekBar.disabled = !enabled;
}

function ensureAudioAnalyser() {
  if (state.sourceConnected) return;
  try {
    const Ctx = window.AudioContext || window.webkitAudioContext;
    if (!Ctx) return;
    state.audioCtx = new Ctx();
    state.analyser = state.audioCtx.createAnalyser();
    state.analyser.fftSize = 128;
    const srcNode = state.audioCtx.createMediaElementSource(el.mainAudio);
    srcNode.connect(state.analyser);
    state.analyser.connect(state.audioCtx.destination);
    state.sourceConnected = true;
  } catch {
    // Graceful fallback to idle waveform
  }
}

function drawWaveform() {
  const canvas = el.waveformCanvas;
  const ctx = canvas.getContext("2d");
  const dpr = window.devicePixelRatio || 1;
  const w = canvas.clientWidth;
  const h = canvas.clientHeight;
  if (canvas.width !== w * dpr || canvas.height !== h * dpr) {
    canvas.width = w * dpr;
    canvas.height = h * dpr;
  }
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  ctx.clearRect(0, 0, w, h);

  const barCount = 64;
  const gap = 3;
  const barW = Math.max(2, (w - gap * (barCount - 1)) / barCount);
  const progress =
    el.mainAudio.duration > 0 ? el.mainAudio.currentTime / el.mainAudio.duration : 0;

  let freq = null;
  if (state.analyser && !el.mainAudio.paused) {
    freq = new Uint8Array(state.analyser.frequencyBinCount);
    state.analyser.getByteFrequencyData(freq);
  }

  for (let i = 0; i < barCount; i++) {
    let amp = 0.16 + 0.12 * Math.sin(i * 0.45);
    if (freq) {
      const bin = freq[Math.floor((i / barCount) * freq.length)] || 0;
      amp = Math.max(0.1, bin / 255);
    }
    const barH = Math.max(4, amp * (h - 8));
    const x = i * (barW + gap);
    const y = (h - barH) / 2;
    const played = i / barCount <= progress;
    ctx.fillStyle = played
      ? "#2563eb"
      : !el.mainAudio.paused
      ? "#93c5fd"
      : "#cbd5e1";
    ctx.beginPath();
    ctx.roundRect(x, y, barW, barH, 1.5);
    ctx.fill();
  }

  state.rafId = requestAnimationFrame(drawWaveform);
}

el.playPauseBtn.addEventListener("click", async () => {
  ensureAudioAnalyser();
  if (state.audioCtx?.state === "suspended") await state.audioCtx.resume();
  if (el.mainAudio.paused) {
    el.cueAudio.pause();
    el.mainAudio.play().catch(() => {});
  } else {
    el.mainAudio.pause();
  }
});

el.skipBackBtn.addEventListener("click", () => {
  const t = Math.max(0, el.mainAudio.currentTime - 5);
  el.mainAudio.currentTime = t;
  if (state.videoAsset) el.videoPreview.currentTime = t;
});
el.skipFwdBtn.addEventListener("click", () => {
  const t = Math.min(el.mainAudio.duration || 0, el.mainAudio.currentTime + 5);
  el.mainAudio.currentTime = t;
  if (state.videoAsset) el.videoPreview.currentTime = t;
});

el.playbackSpeedSelect.addEventListener("change", () => {
  const rate = Number(el.playbackSpeedSelect.value);
  el.mainAudio.playbackRate = rate;
  if (state.videoAsset) el.videoPreview.playbackRate = rate;
});

el.mainAudio.addEventListener("play", () => {
  el.playPauseBtn.textContent = "❚❚";
  if (state.videoAsset && el.videoPreview.src) {
    el.videoPreview.currentTime = el.mainAudio.currentTime;
    el.videoPreview.playbackRate = el.mainAudio.playbackRate;
    el.videoPreview.play().catch(() => {});
  }
});
el.mainAudio.addEventListener("pause", () => {
  el.playPauseBtn.textContent = "▶";
  if (state.videoAsset) el.videoPreview.pause();
});
el.mainAudio.addEventListener("loadedmetadata", () => {
  el.totalTimeLabel.textContent = fmtTime(el.mainAudio.duration);
});
el.mainAudio.addEventListener("timeupdate", () => {
  const cur = el.mainAudio.currentTime;
  const dur = el.mainAudio.duration || 0;
  el.currentTimeLabel.textContent = fmtTime(cur);
  if (dur > 0) {
    el.seekBar.value = ((cur / dur) * 100).toFixed(2);
  }
  if (state.videoAsset && !el.mainAudio.paused && Math.abs(el.videoPreview.currentTime - cur) > 0.18) {
    el.videoPreview.currentTime = cur;
  }
  highlightActiveCue(cur * 1000);
});

el.seekBar.addEventListener("input", () => {
  if (el.mainAudio.duration > 0) {
    const t = (Number(el.seekBar.value) / 100) * el.mainAudio.duration;
    el.mainAudio.currentTime = t;
    if (state.videoAsset) el.videoPreview.currentTime = t;
  }
});

function highlightActiveCue(curMs) {
  if (!state.cues.length) {
    el.videoOverlayCaption.textContent = "";
    return;
  }
  const match = state.cues.find((c) => curMs >= c.start_ms && curMs <= c.end_ms);
  const newIdx = match ? match.index : null;
  el.videoOverlayCaption.textContent = match ? match.text : "";
  if (newIdx === state.activeCueIdx) return;
  state.activeCueIdx = newIdx;
  document.querySelectorAll(".cue-row.active-cue").forEach((r) => r.classList.remove("active-cue"));
  if (newIdx != null) {
    const row = el.cueList.querySelector(`[data-cue-index="${newIdx}"]`);
    if (row) {
      row.classList.add("active-cue");
    }
  }
}

// ---------- Standalone Embed Audio into Video ----------

function syncEmbedState() {
  el.embedRunBtn.disabled = !(state.embedVideoFile && state.embedAudioFile);
  el.embedBgVolVal.textContent = `${el.embedBgVolSlider.value}%`;
  el.embedNewVolVal.textContent = `${el.embedNewVolSlider.value}%`;
}

el.embedVideoBtn.addEventListener("click", () => el.embedVideoInput.click());
el.embedVideoInput.addEventListener("change", (e) => {
  const f = e.target.files?.[0];
  if (!f) return;
  state.embedVideoFile = f;
  el.embedVideoName.textContent = f.name;
  el.embedVideoName.classList.add("has-file");
  el.embedVideoClearBtn.classList.remove("hidden");
  syncEmbedState();
  e.target.value = "";
});
el.embedVideoClearBtn.addEventListener("click", () => {
  state.embedVideoFile = null;
  el.embedVideoName.textContent = "No video selected";
  el.embedVideoName.classList.remove("has-file");
  el.embedVideoClearBtn.classList.add("hidden");
  syncEmbedState();
});

el.embedAudioBtn.addEventListener("click", () => el.embedAudioInput.click());
el.embedAudioInput.addEventListener("change", (e) => {
  const f = e.target.files?.[0];
  if (!f) return;
  state.embedAudioFile = f;
  el.embedAudioName.textContent = f.name;
  el.embedAudioName.classList.add("has-file");
  el.embedAudioClearBtn.classList.remove("hidden");
  syncEmbedState();
  e.target.value = "";
});
el.embedAudioClearBtn.addEventListener("click", () => {
  state.embedAudioFile = null;
  el.embedAudioName.textContent = "No audio selected";
  el.embedAudioName.classList.remove("has-file");
  el.embedAudioClearBtn.classList.add("hidden");
  syncEmbedState();
});

el.embedBgVolSlider.addEventListener("input", syncEmbedState);
el.embedNewVolSlider.addEventListener("input", syncEmbedState);

el.embedRunBtn.addEventListener("click", async () => {
  if (!state.embedVideoFile || !state.embedAudioFile) return;
  el.embedRunBtn.disabled = true;
  el.embedSpinner.classList.remove("hidden");
  el.embedRunBtnText.textContent = "Embedding…";
  el.embedResult.classList.add("hidden");

  try {
    const fd = new FormData();
    fd.append("video", state.embedVideoFile);
    fd.append("audio", state.embedAudioFile);
    fd.append("fit_mode", el.embedFitModeSelect.value);
    fd.append("bg_volume", String(Number(el.embedBgVolSlider.value) / 100.0));
    fd.append("new_volume", String(Number(el.embedNewVolSlider.value) / 100.0));

    const res = await fetch("/api/embed-audio-video", { method: "POST", body: fd });
    const data = await res.json();
    if (!res.ok) throw new Error(data.detail || "Embed failed");

    const tempoInfo =
      data.tempo_used && data.tempo_used !== 1 ? ` · tempo ${data.tempo_used}×` : "";
    el.embedResultMeta.textContent = `Video: ${data.video_duration_formatted} · Audio: ${data.audio_duration_formatted} · Output: ${data.output_duration_formatted} · ${fmtBytes(data.output_bytes)}${tempoInfo}`;
    el.embedDownloadBtn.href = data.download_url;
    el.embedDownloadBtn.setAttribute("download", data.filename);
    el.embedPreviewVideo.src = `${data.preview_url}?_=${Date.now()}`;
    el.embedResult.classList.remove("hidden");
    toast(`Embedded MP4 ready: ${data.output_duration_formatted}!`);
  } catch (err) {
    toast(`Embed error: ${err.message}`, 4500);
  } finally {
    el.embedSpinner.classList.add("hidden");
    el.embedRunBtnText.textContent = "Embed Audio into Video";
    syncEmbedState();
  }
});

// ---------- Multi-Language Batch Studio ----------

function guessLocaleFromFilename(name) {
  const lower = (name || "").toLowerCase();
  const map = [
    ["te-IN", /([_\-\.]te(?:[_\-\.]|$)|telugu)/],
    ["hi-IN", /([_\-\.]hi(?:[_\-\.]|$)|hindi)/],
    ["ta-IN", /([_\-\.]ta(?:[_\-\.]|$)|tamil)/],
    ["kn-IN", /([_\-\.]kn(?:[_\-\.]|$)|kannada)/],
    ["ml-IN", /([_\-\.]ml(?:[_\-\.]|$)|malayalam)/],
    ["bn-IN", /([_\-\.]bn(?:[_\-\.]|$)|bengali|bangla)/],
    ["mr-IN", /([_\-\.]mr(?:[_\-\.]|$)|marathi)/],
    ["gu-IN", /([_\-\.]gu(?:[_\-\.]|$)|gujarati)/],
    ["ur-IN", /([_\-\.]ur(?:[_\-\.]|$)|urdu)/],
    ["en-IN", /([_\-\.]en(?:[_\-\.]|$)|english)/],
  ];
  for (const [locale, rx] of map) {
    if (rx.test(lower)) return locale;
  }
  return null;
}

function updateBatchSummary() {
  const ready = Object.values(state.batchItems).filter((it) => it && it.srtContent).length;
  el.batchReadyCount.textContent = `${ready} language${ready === 1 ? "" : "s"} ready`;
  el.batchRunBtn.disabled = ready === 0;
}

function renderBatchRows(progressMap = null) {
  if (!el.batchLangList) return;
  el.batchLangList.innerHTML = "";
  for (const lang of state.languages) {
    const loc = lang.locale;
    const locVoices = getLocaleVoices(loc);
    if (!state.batchItems[loc]) {
      state.batchItems[loc] = {
        locale: loc,
        voice: locVoices[0]?.id || "",
        dualVoice: false,
        fileName: "",
        srtContent: "",
      };
    }
    const item = state.batchItems[loc];
    const prog = progressMap?.get(loc) || null;

    const row = document.createElement("div");
    row.className = "batch-row";
    if (item.srtContent) row.classList.add("has-srt");
    if (prog?.status === "done") row.classList.add("done");
    if (prog?.status === "error") row.classList.add("error");
    row.dataset.locale = loc;

    const top = document.createElement("div");
    top.className = "batch-row-top";
    top.innerHTML = `
      <div>
        <span class="batch-lang-title">${lang.name} <span class="te-inline">${lang.native_name}</span></span>
        <span class="batch-lang-code">${loc}</span>
      </div>
      <span class="batch-file-tag" title="${item.fileName || "No SRT uploaded"}">${item.fileName || "No SRT"}</span>
    `;

    const controls = document.createElement("div");
    controls.className = "batch-row-controls";

    const fileInput = document.createElement("input");
    fileInput.type = "file";
    fileInput.accept = ".srt,.txt";
    fileInput.hidden = true;
    fileInput.addEventListener("change", async (e) => {
      const f = e.target.files?.[0];
      if (!f) return;
      item.fileName = f.name;
      item.srtContent = await f.text();
      renderBatchRows();
      toast(`Attached ${f.name} to ${lang.name}`);
      e.target.value = "";
    });

    const uploadBtn = document.createElement("button");
    uploadBtn.type = "button";
    uploadBtn.className = "btn-secondary btn-sm";
    uploadBtn.textContent = item.srtContent ? "Replace SRT" : "Upload SRT";
    uploadBtn.addEventListener("click", () => fileInput.click());

    const vSel = document.createElement("select");
    vSel.className = "studio-select batch-voice-sel";
    for (const v of locVoices) {
      const o = document.createElement("option");
      o.value = v.id;
      o.textContent = `${v.name} (${v.gender[0]})`;
      vSel.appendChild(o);
    }
    vSel.value = item.voice || (locVoices[0]?.id || "");
    vSel.addEventListener("change", () => { item.voice = vSel.value; });

    const dualLbl = document.createElement("label");
    dualLbl.className = "batch-dual-lbl";
    const dualChk = document.createElement("input");
    dualChk.type = "checkbox";
    dualChk.checked = Boolean(item.dualVoice);
    dualChk.addEventListener("change", () => { item.dualVoice = dualChk.checked; });
    dualLbl.append(dualChk, document.createTextNode("F+M"));

    controls.append(fileInput, uploadBtn, vSel, dualLbl);

    if (item.srtContent) {
      const clrBtn = document.createElement("button");
      clrBtn.type = "button";
      clrBtn.className = "btn-ghost btn-sm";
      clrBtn.textContent = "✕";
      clrBtn.title = `Remove ${lang.name} SRT`;
      clrBtn.addEventListener("click", () => {
        item.fileName = "";
        item.srtContent = "";
        renderBatchRows();
      });
      controls.appendChild(clrBtn);
    }

    row.append(top, controls);

    if (prog) {
      const track = document.createElement("div");
      track.className = "batch-progress-track";
      const fill = document.createElement("div");
      fill.className = "batch-progress-fill";
      fill.style.width = `${prog.progress_pct || 0}%`;
      track.appendChild(fill);

      const stRow = document.createElement("div");
      stRow.className = "batch-row-status";
      const stTxt = document.createElement("span");
      stTxt.className = "mono";
      stTxt.textContent =
        prog.status === "done"
          ? `DONE · ${prog.completed_chunks}/${prog.total_chunks} · ${fmtMs(prog.elapsed_ms)}`
          : prog.status === "error"
          ? `ERROR: ${prog.error || "failed"}`
          : `${prog.status.toUpperCase()} · ${prog.completed_chunks}/${prog.total_chunks} (${prog.progress_pct}%)`;
      stRow.appendChild(stTxt);

      if (prog.status === "done" && prog.batch_id) {
        const dls = document.createElement("span");
        dls.className = "batch-dl-links";
        for (const vid of prog.output_voices || []) {
          const vm = getVoiceMeta(vid);
          const a = document.createElement("a");
          a.href = `/api/batch-jobs/${prog.batch_id}/item/${prog.item_id}/audio?voice=${encodeURIComponent(vid)}`;
          a.textContent = `${vm.gender[0]} MP3`;
          dls.appendChild(a);
        }
        if (prog.has_synced_srt) {
          const a = document.createElement("a");
          a.href = `/api/batch-jobs/${prog.batch_id}/item/${prog.item_id}/synced-srt`;
          a.textContent = "SRT";
          dls.appendChild(a);
        }
        stRow.appendChild(dls);
      }
      row.append(track, stRow);
    }

    el.batchLangList.appendChild(row);
  }
  updateBatchSummary();
}

async function handleBulkSrtFiles(files) {
  let matched = 0;
  let unmatched = [];
  for (const f of files) {
    const loc = guessLocaleFromFilename(f.name);
    if (loc && state.batchItems[loc]) {
      state.batchItems[loc].fileName = f.name;
      state.batchItems[loc].srtContent = await f.text();
      matched += 1;
    } else {
      unmatched.push(f.name);
    }
  }
  renderBatchRows();
  if (matched) toast(`Auto-matched ${matched} language SRT file(s)!`);
  if (unmatched.length) {
    toast(`Couldn't auto-detect language for: ${unmatched.join(", ")}. Upload in its row.`, 4500);
  }
}

el.batchBulkBtn.addEventListener("click", () => el.batchBulkInput.click());
el.batchBulkInput.addEventListener("change", (e) => {
  if (e.target.files?.length) handleBulkSrtFiles(Array.from(e.target.files));
  e.target.value = "";
});

["dragenter", "dragover"].forEach((evt) => {
  el.batchBulkDropzone.addEventListener(evt, (e) => {
    e.preventDefault();
    el.batchBulkDropzone.classList.add("dragover");
  });
});
["dragleave", "drop"].forEach((evt) => {
  el.batchBulkDropzone.addEventListener(evt, (e) => {
    e.preventDefault();
    el.batchBulkDropzone.classList.remove("dragover");
  });
});
el.batchBulkDropzone.addEventListener("drop", (e) => {
  if (e.dataTransfer?.files?.length) handleBulkSrtFiles(Array.from(e.dataTransfer.files));
});

el.batchClearAllBtn.addEventListener("click", () => {
  if (state.batchEventSource) {
    state.batchEventSource.close();
    state.batchEventSource = null;
  }
  for (const loc of Object.keys(state.batchItems)) {
    state.batchItems[loc].fileName = "";
    state.batchItems[loc].srtContent = "";
  }
  el.batchDownloadZipBtn.classList.add("hidden");
  renderBatchRows();
  toast("Cleared all batch SRT files.");
});

el.batchRunBtn.addEventListener("click", async () => {
  const activeItems = Object.values(state.batchItems).filter((it) => it && it.srtContent);
  if (!activeItems.length) return;
  if (state.batchEventSource) {
    state.batchEventSource.close();
    state.batchEventSource = null;
  }

  el.batchRunBtn.disabled = true;
  el.batchSpinner.classList.remove("hidden");
  el.batchRunBtnText.textContent = "Generating Batch…";
  el.batchDownloadZipBtn.classList.add("hidden");

  try {
    const payload = {
      items: activeItems.map((it) => ({
        locale: it.locale,
        title: it.fileName || it.locale,
        voice: it.voice,
        dual_voice: Boolean(it.dualVoice),
        srt_content: it.srtContent,
      })),
      mode: state.mode,
      rate_percent: Number(el.rateSlider.value),
      pitch_hz: Number(el.pitchSlider.value),
      volume_percent: Number(el.volumeSlider.value),
      global_concurrency: Number(el.batchConcurrencySelect.value),
      normalize_zwnj: el.normalizeZwnjToggle.checked,
      auto_fit_tempo: el.autoFitToggle.checked,
      strict_slot: el.strictSlotToggle.checked,
      max_tempo: Number(el.maxTempoSlider.value),
      video_id: state.videoAsset?.video_id || null,
      scale_srt_to_target: el.scaleSrtToggle.checked,
      mux_video: el.muxVideoToggle.checked && Boolean(state.videoAsset),
      bg_audio_volume: Number(el.bgAudioSlider.value) / 100.0,
    };

    const res = await fetch("/api/batch-jobs", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    const batch = await res.json();
    if (!res.ok) throw new Error(batch.detail || "Batch start failed");

    const es = new EventSource(`/api/batch-jobs/${batch.batch_id}/events`);
    state.batchEventSource = es;

    const applyBatchSnap = (snap) => {
      const pMap = new Map();
      for (const it of snap.items || []) {
        pMap.set(it.locale, { ...it, batch_id: snap.batch_id });
      }
      renderBatchRows(pMap);
      el.batchRunBtnText.textContent =
        snap.status === "done"
          ? "Generate All Selected Languages"
          : `Generating… ${snap.progress_pct}% (${snap.done_items}/${snap.total_items})`;
    };

    es.addEventListener("progress", (evt) => applyBatchSnap(JSON.parse(evt.data)));
    es.addEventListener("done", (evt) => {
      const snap = JSON.parse(evt.data);
      es.close();
      state.batchEventSource = null;
      el.batchSpinner.classList.add("hidden");
      el.batchRunBtn.disabled = false;
      el.batchDownloadZipBtn.href = `/api/batch-jobs/${snap.batch_id}/bundle`;
      el.batchDownloadZipBtn.classList.remove("hidden");
      applyBatchSnap(snap);
      refreshHealth();
      toast(`Batch ready! ${snap.done_items}/${snap.total_items} languages in ${fmtMs(snap.elapsed_ms)}.`);
    });
    es.addEventListener("error", () => {
      es.close();
      state.batchEventSource = null;
      el.batchSpinner.classList.add("hidden");
      el.batchRunBtnText.textContent = "Generate All Selected Languages";
      updateBatchSummary();
      toast("Batch stream ended with an error.");
    });
  } catch (err) {
    el.batchSpinner.classList.add("hidden");
    el.batchRunBtnText.textContent = "Generate All Selected Languages";
    updateBatchSummary();
    toast(`Batch error: ${err.message}`, 4500);
  }
});

// ---------- SRT Translator (1 SRT -> All Indian SRTs) ----------

function updateTranslateBtn() {
  const ready = Boolean(state.transSrtContent) && state.transSelectedLocales.size > 0;
  el.transRunBtn.disabled = !ready;
  el.transStatusLabel.textContent = !state.transSrtContent
    ? "Select a source SRT file"
    : `${state.transSelectedLocales.size} target language${state.transSelectedLocales.size === 1 ? "" : "s"} selected`;
}

function renderTranslateTargets() {
  if (!el.transTargetsGrid) return;
  el.transTargetsGrid.innerHTML = "";
  for (const lang of state.languages) {
    const loc = lang.locale;
    const isChecked = state.transSelectedLocales.has(loc);
    const lbl = document.createElement("label");
    lbl.className = `trans-lang-chip${isChecked ? " checked" : ""}`;
    const chk = document.createElement("input");
    chk.type = "checkbox";
    chk.checked = isChecked;
    chk.addEventListener("change", () => {
      if (chk.checked) state.transSelectedLocales.add(loc);
      else state.transSelectedLocales.delete(loc);
      lbl.classList.toggle("checked", chk.checked);
      updateTranslateBtn();
    });
    const txt = document.createElement("span");
    txt.textContent = `${lang.name} (${loc.split("-")[0]})`;
    lbl.append(chk, txt);
    el.transTargetsGrid.appendChild(lbl);
  }
  updateTranslateBtn();
}

function serializeCuesClient(cues) {
  const toTs = (ms) => {
    const v = Math.max(0, Math.round(ms));
    const h = Math.floor(v / 3600000);
    const m = Math.floor((v % 3600000) / 60000);
    const s = Math.floor((v % 60000) / 1000);
    const mil = v % 1000;
    return `${String(h).padStart(2, "0")}:${String(m).padStart(2, "0")}:${String(s).padStart(2, "0")},${String(mil).padStart(3, "0")}`;
  };
  return cues
    .map((c, i) => `${i + 1}\n${toTs(c.start_ms)} --> ${toTs(c.end_ms)}\n${c.text.trim()}`)
    .join("\n\n") + "\n";
}

el.transChooseBtn.addEventListener("click", () => el.transFileInput.click());
el.transPasteBtn.addEventListener("click", () => {
  state.pasteTarget = "translator";
  if (el.pasteModalTitle) el.pasteModalTitle.textContent = "Paste SRT or Script to Translate";
  el.pasteTextarea.value = state.transSrtContent || "";
  el.pasteModal.classList.remove("hidden");
  el.pasteTextarea.focus();
});
el.transFileInput.addEventListener("change", async (e) => {
  const f = e.target.files?.[0];
  if (!f) return;
  state.transFileName = f.name;
  state.transSrtContent = await f.text();
  el.transFileName.textContent = f.name;
  el.transFileName.classList.add("has-file");
  updateTranslateBtn();
  e.target.value = "";
});

el.transUseLoadedBtn.addEventListener("click", () => {
  if (!state.cues.length) return toast("Load an SRT file at the top first (or click Load Demo SRT).");
  state.transFileName = state.filename || "loaded_script.srt";
  state.transSrtContent = serializeCuesClient(state.cues);
  el.transFileName.textContent = `${state.transFileName} (${state.cues.length} cues)`;
  el.transFileName.classList.add("has-file");
  el.transSourceSelect.value = state.locale || "auto";
  updateTranslateBtn();
  toast(`Using loaded SRT (${state.cues.length} cues) for translation!`);
});

el.transSelectAllBtn.addEventListener("click", () => {
  for (const lang of state.languages) state.transSelectedLocales.add(lang.locale);
  renderTranslateTargets();
});
el.transClearTargetsBtn.addEventListener("click", () => {
  state.transSelectedLocales.clear();
  renderTranslateTargets();
});

el.transRunBtn.addEventListener("click", async () => {
  if (!state.transSrtContent || !state.transSelectedLocales.size) return;
  el.transRunBtn.disabled = true;
  el.transSpinner.classList.remove("hidden");
  el.transRunBtnText.textContent = "Translating…";
  el.transZipBtn.classList.add("hidden");
  el.transSendBatchBtn.classList.add("hidden");
  el.transResults.classList.add("hidden");
  el.transStatusLabel.textContent = `Translating into ${state.transSelectedLocales.size} language(s)…`;

  try {
    const terms = el.transTermsInput.value
      .split(",")
      .map((s) => s.trim())
      .filter(Boolean);
    const res = await fetch("/api/translate-srt", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        title: state.transFileName || "translated",
        srt_content: state.transSrtContent,
        source_locale: el.transSourceSelect.value,
        target_locales: Array.from(state.transSelectedLocales),
        preserve_terms: terms,
        normalize_zwnj: el.normalizeZwnjToggle.checked,
        video_id: state.videoAsset?.video_id || null,
        scale_to_video: Boolean(state.videoAsset),
      }),
    });
    const data = await res.json();
    if (!res.ok) throw new Error(data.detail || "Translation failed");

    state.lastTranslatedItems = data.items || [];
    el.transResults.innerHTML = "";
    for (const it of state.lastTranslatedItems) {
      const a = document.createElement("a");
      a.className = "trans-res-pill";
      a.href = it.download_url;
      a.setAttribute("download", it.filename);
      a.textContent = `↓ ${it.lang_name} (${it.cue_count} cues)`;
      el.transResults.appendChild(a);
    }
    el.transResults.classList.remove("hidden");
    el.transZipBtn.href = data.zip_url;
    el.transZipBtn.classList.remove("hidden");
    el.transSendBatchBtn.classList.remove("hidden");
    const lockInfo = data.video_locked_formatted
      ? ` · video-locked ${data.video_locked_formatted}`
      : "";
    el.transStatusLabel.textContent = `Done! ${data.items.length} SRTs translated in ${fmtMs(data.elapsed_ms)}${lockInfo}`;
    toast(`Translated into ${data.items.length} Indian SRTs in ${fmtMs(data.elapsed_ms)}${lockInfo}!`);
  } catch (err) {
    el.transStatusLabel.textContent = `Error: ${err.message}`;
    toast(`Translation error: ${err.message}`, 4500);
  } finally {
    el.transSpinner.classList.add("hidden");
    el.transRunBtnText.textContent = "Translate to Selected Languages";
    updateTranslateBtn();
  }
});

el.transSendBatchBtn.addEventListener("click", () => {
  if (!state.lastTranslatedItems.length) return;
  for (const it of state.lastTranslatedItems) {
    if (!state.batchItems[it.locale]) {
      const lv = getLocaleVoices(it.locale);
      state.batchItems[it.locale] = {
        locale: it.locale,
        voice: lv[0]?.id || "",
        dualVoice: false,
        fileName: "",
        srtContent: "",
      };
    }
    state.batchItems[it.locale].fileName = it.filename;
    state.batchItems[it.locale].srtContent = it.srt_content;
  }
  renderBatchRows();
  document.getElementById("batchCard")?.scrollIntoView({ behavior: "smooth", block: "start" });
  toast(`Loaded ${state.lastTranslatedItems.length} translated SRTs into Multi-Language Batch Studio!`);
});

// Init
syncSliderLabels();
syncEmbedState();
loadVoiceCatalog();
refreshHealth();
drawWaveform();

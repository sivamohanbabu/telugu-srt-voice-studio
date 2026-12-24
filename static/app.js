// SwaraSRT — Interactive Multilingual Indian SRT to Voice Studio

const state = {
  filename: "swarasrt_audio.srt",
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
  expTimerId: null,
  expStartedAt: 0,
  expName: "",
  expInlineBadge: null,
  expLog: [],
  vgenSrtContent: "",
  vgenSrtName: "",
  vgenAudioFile: null,
  vgenUseJobAudio: false,
  vgenScenes: [],
  vgenEventSource: null,
  lastVgenId: null,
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

  expStatusDot: document.getElementById("expStatusDot"),
  expName: document.getElementById("expName"),
  expTimerPill: document.getElementById("expTimerPill"),
  expTimerValue: document.getElementById("expTimerValue"),
  expLogToggleBtn: document.getElementById("expLogToggleBtn"),
  expLogCount: document.getElementById("expLogCount"),
  expResetBtn: document.getElementById("expResetBtn"),
  expLogPanel: document.getElementById("expLogPanel"),
  expLogClearBtn: document.getElementById("expLogClearBtn"),
  expLogBody: document.getElementById("expLogBody"),
  transTimerBadge: document.getElementById("transTimerBadge"),
  batchTimerBadge: document.getElementById("batchTimerBadge"),
  embedTimerBadge: document.getElementById("embedTimerBadge"),

  vgenTimerBadge: document.getElementById("vgenTimerBadge"),
  vgenSrtInput: document.getElementById("vgenSrtInput"),
  vgenSrtName: document.getElementById("vgenSrtName"),
  vgenSrtChooseBtn: document.getElementById("vgenSrtChooseBtn"),
  vgenPasteBtn: document.getElementById("vgenPasteBtn"),
  vgenUseLoadedSrtBtn: document.getElementById("vgenUseLoadedSrtBtn"),
  vgenAudioInput: document.getElementById("vgenAudioInput"),
  vgenAudioName: document.getElementById("vgenAudioName"),
  vgenAudioChooseBtn: document.getElementById("vgenAudioChooseBtn"),
  vgenUseJobAudioBtn: document.getElementById("vgenUseJobAudioBtn"),
  vgenAudioClearBtn: document.getElementById("vgenAudioClearBtn"),
  vgenProviderSelect: document.getElementById("vgenProviderSelect"),
  vgenResolutionSelect: document.getElementById("vgenResolutionSelect"),
  vgenFpsSelect: document.getElementById("vgenFpsSelect"),
  vgenScenesSelect: document.getElementById("vgenScenesSelect"),
  vgenMotionSelect: document.getElementById("vgenMotionSelect"),
  vgenBrandInput: document.getElementById("vgenBrandInput"),
  vgenBrandPosSelect: document.getElementById("vgenBrandPosSelect"),
  vgenBgColorInput: document.getElementById("vgenBgColorInput"),
  vgenBgSwatches: document.getElementById("vgenBgSwatches"),
  vgenHighlightColorInput: document.getElementById("vgenHighlightColorInput"),
  vgenHighlightStyleSelect: document.getElementById("vgenHighlightStyleSelect"),
  vgenHlSwatches: document.getElementById("vgenHlSwatches"),
  vgenTextColorInput: document.getElementById("vgenTextColorInput"),
  vgenTextColorHint: document.getElementById("vgenTextColorHint"),
  vgenBurnCaptionsToggle: document.getElementById("vgenBurnCaptionsToggle"),
  vgenStatusLabel: document.getElementById("vgenStatusLabel"),
  vgenPlanBtn: document.getElementById("vgenPlanBtn"),
  vgenRenderBtn: document.getElementById("vgenRenderBtn"),
  vgenSpinner: document.getElementById("vgenSpinner"),
  vgenRenderBtnText: document.getElementById("vgenRenderBtnText"),
  vgenProgressWrap: document.getElementById("vgenProgressWrap"),
  vgenProgressLabel: document.getElementById("vgenProgressLabel"),
  vgenProgressPct: document.getElementById("vgenProgressPct"),
  vgenProgressFill: document.getElementById("vgenProgressFill"),
  vgenScenesGrid: document.getElementById("vgenScenesGrid"),
  vgenResult: document.getElementById("vgenResult"),
  vgenFrameAuditPill: document.getElementById("vgenFrameAuditPill"),
  vgenResultMeta: document.getElementById("vgenResultMeta"),
  vgenDownloadBtn: document.getElementById("vgenDownloadBtn"),
  vgenGallery: document.getElementById("vgenGallery"),
  vgenPreviewVideo: document.getElementById("vgenPreviewVideo"),
  vgenThumbPanel: document.getElementById("vgenThumbPanel"),
  vgenThumbImg: document.getElementById("vgenThumbImg"),
  vgenThumbDownloadBtn: document.getElementById("vgenThumbDownloadBtn"),
  vgenThumbTitleInput: document.getElementById("vgenThumbTitleInput"),
  vgenThumbStyleSelect: document.getElementById("vgenThumbStyleSelect"),
  vgenThumbRegenBtn: document.getElementById("vgenThumbRegenBtn"),
  vgenPexelsKeyInput: document.getElementById("vgenPexelsKeyInput"),
  vgenPixabayKeyInput: document.getElementById("vgenPixabayKeyInput"),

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
  batchDownloadVideosZipBtn: document.getElementById("batchDownloadVideosZipBtn"),
  batchRunBtn: document.getElementById("batchRunBtn"),
  batchSpinner: document.getElementById("batchSpinner"),
  batchRunBtnText: document.getElementById("batchRunBtnText"),
  batchGenVideosBtn: document.getElementById("batchGenVideosBtn"),
  batchVidSpinner: document.getElementById("batchVidSpinner"),
  batchGenVideosBtnText: document.getElementById("batchGenVideosBtnText"),
  batchVideoInput: document.getElementById("batchVideoInput"),
  batchVideoName: document.getElementById("batchVideoName"),
  batchVideoChooseBtn: document.getElementById("batchVideoChooseBtn"),
  batchUseTopVideoBtn: document.getElementById("batchUseTopVideoBtn"),
  batchVideoClearBtn: document.getElementById("batchVideoClearBtn"),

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

// ---------- Live Experiment Timer & Benchmark Log ----------

const EXP_LOG_KEY = "swarasrt_exp_log_v1";

function loadExperimentLog() {
  try {
    const raw = localStorage.getItem(EXP_LOG_KEY);
    const parsed = raw ? JSON.parse(raw) : [];
    state.expLog = Array.isArray(parsed) ? parsed.slice(0, 25) : [];
  } catch {
    state.expLog = [];
  }
  renderExperimentLog();
}

function saveExperimentLog() {
  try {
    localStorage.setItem(EXP_LOG_KEY, JSON.stringify(state.expLog.slice(0, 25)));
  } catch {}
}

function renderExperimentLog() {
  if (!el.expLogBody || !el.expLogCount) return;
  el.expLogCount.textContent = String(state.expLog.length);
  if (!state.expLog.length) {
    el.expLogBody.innerHTML = `<tr class="exp-log-empty"><td colspan="9">No experiments recorded yet. Run any synthesis, translation, batch, or embed action to log full timing &amp; metrics.</td></tr>`;
    return;
  }
  el.expLogBody.innerHTML = "";
  for (const row of state.expLog) {
    const tr = document.createElement("tr");
    const statusCls = row.status === "ERROR" ? "exp-status-err" : "exp-status-ok";
    const cells = [
      row.time,
      row.name,
      row.cues,
      row.duration,
      row.ttfa,
      row.elapsed,
      row.cacheHit,
      row.size,
      row.status,
    ];
    cells.forEach((val, idx) => {
      const td = document.createElement("td");
      td.textContent = val;
      if (idx === 8) td.className = statusCls;
      tr.appendChild(td);
    });
    el.expLogBody.appendChild(tr);
  }
}

function fmtLiveTimer(ms) {
  if (!Number.isFinite(ms) || ms < 0) return "0.00s";
  const sec = ms / 1000;
  if (sec < 60) return `${sec.toFixed(2)}s`;
  const m = Math.floor(sec / 60);
  const r = sec - m * 60;
  return `${String(m).padStart(2, "0")}:${r.toFixed(1).padStart(4, "0")}`;
}

function startExperiment(name, inlineBadge = null, seed = {}) {
  if (state.expTimerId) {
    clearInterval(state.expTimerId);
    state.expTimerId = null;
  }
  state.expName = name;
  state.expStartedAt = performance.now();
  state.expInlineBadge = inlineBadge;

  el.expStatusDot.className = "dot dot-running";
  el.expName.textContent = name;
  el.expTimerPill.className = "exp-timer-pill running";
  el.expTimerValue.textContent = "0.00s";

  if (seed.cues !== undefined) el.kpiCues.textContent = String(seed.cues);
  if (seed.duration !== undefined) el.kpiDuration.textContent = seed.duration;
  el.kpiTtfa.textContent = seed.ttfa ?? "—";
  el.kpiElapsed.textContent = "0.00s";
  el.kpiCacheHit.textContent = seed.cacheHit ?? "—";
  el.kpiSize.textContent = seed.size ?? "—";

  if (inlineBadge) {
    inlineBadge.className = "card-timer-badge mono running";
    inlineBadge.textContent = "Timer: 0.00s";
  }

  state.expTimerId = setInterval(() => {
    const elapsed = performance.now() - state.expStartedAt;
    const label = fmtLiveTimer(elapsed);
    el.expTimerValue.textContent = label;
    el.kpiElapsed.textContent = label;
    if (state.expInlineBadge) {
      state.expInlineBadge.textContent = `Timer: ${label}`;
    }
  }, 50);
}

function finishExperiment(status, metrics = {}) {
  if (state.expTimerId) {
    clearInterval(state.expTimerId);
    state.expTimerId = null;
  }
  const clientElapsed = state.expStartedAt ? performance.now() - state.expStartedAt : 0;
  const elapsedMs = metrics.elapsedMs != null ? metrics.elapsedMs : clientElapsed;
  const elapsedLabel = fmtMs(elapsedMs);
  const ok = status === "done";

  el.expStatusDot.className = ok ? "dot dot-ok" : "dot dot-err";
  el.expName.textContent = `${state.expName || "Experiment"} (${ok ? "Done" : "Error"})`;
  el.expTimerPill.className = `exp-timer-pill ${ok ? "done" : "error"}`;
  el.expTimerValue.textContent = elapsedLabel;

  if (metrics.cues !== undefined) el.kpiCues.textContent = String(metrics.cues);
  if (metrics.duration !== undefined) el.kpiDuration.textContent = metrics.duration;
  if (metrics.ttfa !== undefined) el.kpiTtfa.textContent = metrics.ttfa;
  el.kpiElapsed.textContent = elapsedLabel;
  if (metrics.cacheHit !== undefined) el.kpiCacheHit.textContent = metrics.cacheHit;
  if (metrics.size !== undefined) el.kpiSize.textContent = metrics.size;

  const badge = metrics.inlineBadge || state.expInlineBadge;
  if (badge) {
    badge.className = `card-timer-badge mono ${ok ? "done" : "error"}`;
    badge.textContent = `Timer: ${elapsedLabel}`;
  }

  const now = new Date();
  const hh = String(now.getHours()).padStart(2, "0");
  const mm = String(now.getMinutes()).padStart(2, "0");
  const ss = String(now.getSeconds()).padStart(2, "0");
  state.expLog.unshift({
    time: `${hh}:${mm}:${ss}`,
    name: state.expName || "Experiment",
    cues: el.kpiCues.textContent,
    duration: el.kpiDuration.textContent,
    ttfa: el.kpiTtfa.textContent,
    elapsed: elapsedLabel,
    cacheHit: el.kpiCacheHit.textContent,
    size: el.kpiSize.textContent,
    status: ok ? "OK" : "ERROR",
  });
  state.expLog = state.expLog.slice(0, 25);
  saveExperimentLog();
  renderExperimentLog();
}

function resetExperimentTelemetry() {
  if (state.expTimerId) {
    clearInterval(state.expTimerId);
    state.expTimerId = null;
  }
  el.expStatusDot.className = "dot dot-idle";
  el.expName.textContent = "Idle — ready to measure";
  el.expTimerPill.className = "exp-timer-pill";
  el.expTimerValue.textContent = "0.00s";
  el.kpiCues.textContent = state.cues.length ? String(state.cues.length) : "0";
  el.kpiDuration.textContent = state.cues.length
    ? fmtMsPrecise(Math.max(...state.cues.map((c) => c.end_ms || 0)))
    : "00:00";
  el.kpiTtfa.textContent = "—";
  el.kpiElapsed.textContent = "—";
  el.kpiCacheHit.textContent = "—";
  el.kpiSize.textContent = "—";
  [el.transTimerBadge, el.batchTimerBadge, el.embedTimerBadge, el.vgenTimerBadge].forEach((b) => {
    if (!b) return;
    b.className = "card-timer-badge mono";
    b.textContent = "Timer: —";
  });
}

el.expLogToggleBtn?.addEventListener("click", () => {
  el.expLogPanel.classList.toggle("hidden");
});
el.expResetBtn?.addEventListener("click", () => {
  resetExperimentTelemetry();
  toast("Telemetry metrics reset.");
});
el.expLogClearBtn?.addEventListener("click", () => {
  state.expLog = [];
  saveExperimentLog();
  renderExperimentLog();
  toast("Experiment run log cleared.");
});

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

function getLanguageSyncProfile(locale = state.locale) {
  const lang = state.languages.find((l) => l.locale === locale);
  return (
    lang?.sync_profile || {
      base_rate_percent: 0,
      default_max_tempo: 1.25,
      min_tempo: 0.9,
      direction: locale === "ur-IN" ? "rtl" : "ltr",
      default_cue_text: "Enter a new subtitle sentence here.",
    }
  );
}

function detectLocaleFromContent(text) {
  if (!text) return null;
  const ranges = [
    ["te-IN", 0x0c00, 0x0c7f],
    ["gu-IN", 0x0a80, 0x0aff],
    ["kn-IN", 0x0c80, 0x0cff],
    ["ta-IN", 0x0b80, 0x0bff],
    ["ml-IN", 0x0d00, 0x0d7f],
    ["bn-IN", 0x0980, 0x09ff],
    ["ur-IN", 0x0600, 0x06ff],
  ];
  const counts = Object.fromEntries(ranges.map(([loc]) => [loc, 0]));
  let dev = 0;
  let latin = 0;
  const sample = text.slice(0, 4000);
  for (let i = 0; i < sample.length; i += 1) {
    const cp = sample.charCodeAt(i);
    if (cp >= 0x0900 && cp <= 0x097f) dev += 1;
    else if ((cp >= 0x41 && cp <= 0x5a) || (cp >= 0x61 && cp <= 0x7a)) latin += 1;
    else {
      for (const [loc, lo, hi] of ranges) {
        if (cp >= lo && cp <= hi) {
          counts[loc] += 1;
          break;
        }
      }
    }
  }
  let bestLoc = "en-IN";
  let bestCount = 0;
  for (const [loc, c] of Object.entries(counts)) {
    if (c > bestCount) {
      bestCount = c;
      bestLoc = loc;
    }
  }
  const mrRx = /(आहे|आहेत|नाही|तुम्ही|आम्ही|आणि|किंवा|झाले|मध्ये|करायचे|तुमची|तुमच्या)/;
  if (bestCount >= dev && bestCount >= 5) return bestLoc;
  if (dev >= 5) return mrRx.test(sample) ? "mr-IN" : "hi-IN";
  if (bestCount > 0 && bestCount >= latin * 0.2) return bestLoc;
  if (dev > 0 && dev >= latin * 0.2) return mrRx.test(sample) ? "mr-IN" : "hi-IN";
  if (latin >= 10) return "en-IN";
  return null;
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

  // Apply this language's calibrated max-tempo ceiling (independent per locale!)
  const prof = getLanguageSyncProfile(locale);
  if (el.maxTempoSlider && prof.default_max_tempo) {
    el.maxTempoSlider.value = String(prof.default_max_tempo);
    syncSliderLabels();
  }
  if (el.videoOverlayCaption) {
    el.videoOverlayCaption.setAttribute("dir", prof.direction || "ltr");
  }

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
  state.filename = data.filename || "subtitles.srt";
  state.cues = data.cues || [];
  // Auto-switch UI Language & Voice Profile when script language is detected
  const detectedLoc = data.detected_locale || detectLocaleFromContent(state.cues.slice(0, 15).map((c) => c.text).join(" "));
  if (detectedLoc && detectedLoc !== state.locale && getLocaleVoices(detectedLoc).length) {
    el.languageSelect.value = detectedLoc;
    applyLocale(detectedLoc);
  }
  el.loadedFileTitle.textContent = state.filename;
  el.loadedFileSub.textContent = `${data.summary.cue_count} cues · ${data.summary.total_words} words · ${data.summary.total_chars.toLocaleString()} chars · ${getLanguageName(state.locale)} (${state.locale})`;
  el.kpiCues.textContent = data.summary.cue_count;
  el.kpiDuration.textContent = data.summary.duration_precise || data.summary.duration_formatted;
  el.generateBtn.disabled = state.cues.length === 0;
  el.exportSrtBtn.disabled = state.cues.length === 0;
  el.removeSrtBtn.classList.toggle("hidden", state.cues.length === 0);
  renderCues();
  toast(`Loaded ${state.cues.length} ${getLanguageName(state.locale)} cues from ${state.filename}`);
}

el.removeSrtBtn.addEventListener("click", () => {
  state.filename = "swarasrt_audio.srt";
  state.cues = [];
  state.activeCueIdx = null;
  state.searchQuery = "";
  el.cueSearchInput.value = "";
  el.loadedFileTitle.innerHTML = "Drop your <code>.srt</code> file here (auto-detects all 10 Indian languages)";
  el.loadedFileSub.textContent =
    "Supports UTF-8 & UTF-16 SRT · Mixed Indic/Urdu + English preserved · Auto language detect";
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
    syncBatchVideoUI();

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
  syncBatchVideoUI();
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

  if (state.pasteTarget === "vgen") {
    state.vgenSrtName = "pasted_script.srt";
    state.vgenSrtContent = content;
    const isSrt = content.includes("-->");
    el.vgenSrtName.textContent = isSrt ? "pasted_script.srt (SRT)" : "pasted_script.srt (plain text)";
    el.vgenSrtName.classList.add("has-file");
    syncVgenButtons();
    closePasteModal();
    toast("Pasted script loaded into Video Generator!");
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
        <p>Click <strong>Load Demo SRT</strong> to load the sample SRT, or drop any Indian language or English SRT above.</p>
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
    ta.setAttribute("dir", "auto");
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
  const prof = getLanguageSyncProfile(state.locale);
  state.cues.push({
    index: nextIdx,
    start_ms: start,
    end_ms: start + 4000,
    text: prof.default_cue_text || "Enter a new subtitle sentence here.",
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
  const cueDurMs = Math.max(0, (cue.end_ms || 0) - (cue.start_ms || 0));
  startExperiment(`Cue #${cue.index} Stream`, null, {
    cues: 1,
    duration: fmtMsPrecise(cueDurMs),
  });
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
    const ttfa = Math.round(performance.now() - t0);
    const url = URL.createObjectURL(blob);
    el.cueAudio.src = url;
    await el.cueAudio.play();
    const latency = Math.round(performance.now() - t0);
    btn.textContent = `■ ${latency}ms`;
    finishExperiment("done", {
      cues: 1,
      duration: fmtMsPrecise(cueDurMs),
      ttfa: fmtMs(ttfa),
      elapsedMs: latency,
      cacheHit: "stream",
      size: fmtBytes(blob.size),
    });
    el.cueAudio.onended = () => {
      btn.classList.remove("playing");
      btn.textContent = "▶ Stream";
      URL.revokeObjectURL(url);
    };
    refreshHealth();
  } catch (err) {
    finishExperiment("error", { cues: 1, duration: fmtMsPrecise(cueDurMs) });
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
  const curDurMs = Math.max(...state.cues.map((c) => c.end_ms || 0), 0);
  const expLabel = `Audio Synth (${getLanguageName(state.locale)}${el.dualVoiceToggle.checked ? " F+M" : ""})`;
  startExperiment(expLabel, null, {
    cues: state.cues.length,
    duration: fmtMsPrecise(state.videoAsset?.duration_ms || curDurMs),
  });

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
    finishExperiment("error");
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
        ? `Muxing synced ${getLanguageName(state.locale)} voice into MP4 video…`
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

    finishExperiment("done", {
      ttfa: data.first_audio_ms ? fmtMs(data.first_audio_ms) : "—",
      elapsedMs: data.elapsed_ms,
      cacheHit: `${data.cache_hit_pct}%`,
      size: fmtBytes(data.total_bytes),
    });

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
    finishExperiment("error");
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
  startExperiment(`Embed Audio → MP4 (${el.embedFitModeSelect.value})`, el.embedTimerBadge, {
    cues: "—",
    duration: "probing…",
    ttfa: "—",
    cacheHit: "0% (mux)",
    size: fmtBytes(state.embedVideoFile.size + state.embedAudioFile.size),
  });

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
    el.embedResultMeta.textContent = `Video: ${data.video_duration_formatted} · Audio: ${data.audio_duration_formatted} · Output: ${data.output_duration_formatted} · ${fmtBytes(data.output_bytes)} · ${fmtMs(data.elapsed_ms)}${tempoInfo}`;
    el.embedDownloadBtn.href = data.download_url;
    el.embedDownloadBtn.setAttribute("download", data.filename);
    el.embedPreviewVideo.src = `${data.preview_url}?_=${Date.now()}`;
    el.embedResult.classList.remove("hidden");
    finishExperiment("done", {
      inlineBadge: el.embedTimerBadge,
      cues: "—",
      duration: data.output_duration_formatted,
      ttfa: "—",
      elapsedMs: data.elapsed_ms,
      cacheHit: "0% (mux)",
      size: fmtBytes(data.output_bytes),
    });
    toast(`Embedded MP4 ready in ${fmtMs(data.elapsed_ms)}: ${data.output_duration_formatted}!`);
  } catch (err) {
    finishExperiment("error", { inlineBadge: el.embedTimerBadge });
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

function syncBatchVideoUI() {
  if (!el.batchVideoName) return;
  if (state.videoAsset) {
    el.batchVideoName.textContent = `${state.videoAsset.filename} (${state.videoAsset.duration_formatted})`;
    el.batchVideoName.classList.add("has-file");
    el.batchVideoClearBtn?.classList.remove("hidden");
  } else {
    el.batchVideoName.textContent = "No video selected — upload 1 video to generate all dubbed MP4s";
    el.batchVideoName.classList.remove("has-file");
    el.batchVideoClearBtn?.classList.add("hidden");
  }
  updateBatchSummary();
}

function updateBatchSummary() {
  const ready = Object.values(state.batchItems).filter((it) => it && it.srtContent).length;
  const hasVid = Boolean(state.videoAsset?.video_id);
  el.batchReadyCount.textContent = `${ready} language${ready === 1 ? "" : "s"} ready${hasVid ? " · Video linked" : ""}`;
  el.batchRunBtn.disabled = ready === 0;
  if (el.batchGenVideosBtn) {
    el.batchGenVideosBtn.disabled = !(ready > 0 && hasVid);
  }
}

el.batchVideoChooseBtn?.addEventListener("click", () => el.batchVideoInput.click());
el.batchVideoInput?.addEventListener("change", (e) => {
  const f = e.target.files?.[0];
  if (f) uploadVideoFile(f);
  e.target.value = "";
});
el.batchUseTopVideoBtn?.addEventListener("click", () => {
  if (!state.videoAsset) return toast("Upload a video at the top first (or click Choose Video here).");
  syncBatchVideoUI();
  toast(`Linked video ${state.videoAsset.filename} (${state.videoAsset.duration_formatted}) for batch MP4 generation!`);
});
el.batchVideoClearBtn?.addEventListener("click", async () => {
  el.removeVideoBtn.click();
});

function renderBatchRows(progressMap = null) {
  if (!el.batchLangList) return;
  el.batchLangList.innerHTML = "";
  for (const lang of state.languages) {
    const loc = lang.locale;
    const locVoices = getLocaleVoices(loc);
    const prof = getLanguageSyncProfile(loc);
    if (!state.batchItems[loc]) {
      state.batchItems[loc] = {
        locale: loc,
        voice: locVoices[0]?.id || "",
        dualVoice: false,
        fileName: "",
        srtContent: "",
        mode: "timeline",
        ratePercent: prof.base_rate_percent || 0,
        maxTempo: prof.default_max_tempo || 1.25,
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

    // Per-language independent sync controls (tuning Gujarati NEVER affects Telugu or English!)
    const syncRow = document.createElement("div");
    syncRow.className = "batch-sync-row";

    const modeSel = document.createElement("select");
    modeSel.className = "batch-sync-sel";
    modeSel.title = `Sync mode for ${lang.name}`;
    for (const [val, lbl] of [["timeline", "SRT Sync"], ["continuous", "Flow"]]) {
      const o = document.createElement("option");
      o.value = val;
      o.textContent = lbl;
      modeSel.appendChild(o);
    }
    modeSel.value = item.mode || "timeline";
    modeSel.addEventListener("change", () => { item.mode = modeSel.value; });

    const rateLbl = document.createElement("label");
    rateLbl.className = "batch-rate-lbl";
    rateLbl.appendChild(document.createTextNode("Rate%"));
    const rateIn = document.createElement("input");
    rateIn.type = "number";
    rateIn.className = "batch-rate-input";
    rateIn.min = "-35";
    rateIn.max = "45";
    rateIn.step = "1";
    rateIn.value = String(item.ratePercent ?? 0);
    rateIn.title = `Speaking rate override for ${lang.name}`;
    rateIn.addEventListener("change", () => {
      const v = Math.max(-35, Math.min(45, Number(rateIn.value) || 0));
      item.ratePercent = v;
      rateIn.value = String(v);
    });
    rateLbl.appendChild(rateIn);

    const capLbl = document.createElement("label");
    capLbl.className = "batch-rate-lbl";
    capLbl.appendChild(document.createTextNode("Cap×"));
    const capIn = document.createElement("input");
    capIn.type = "number";
    capIn.className = "batch-rate-input";
    capIn.min = "1.05";
    capIn.max = "2.0";
    capIn.step = "0.02";
    capIn.value = String(Number(item.maxTempo ?? prof.default_max_tempo ?? 1.25).toFixed(2));
    capIn.title = `Max tempo cap for ${lang.name} (independent per language)`;
    capIn.addEventListener("change", () => {
      const v = Math.max(1.05, Math.min(2.0, Number(capIn.value) || prof.default_max_tempo || 1.25));
      item.maxTempo = v;
      capIn.value = v.toFixed(2);
    });
    capLbl.appendChild(capIn);

    const profTag = document.createElement("span");
    profTag.className = "batch-profile-tag";
    profTag.textContent = `${prof.natural_cps ? `${prof.natural_cps} c/s` : ""}`;
    syncRow.append(modeSel, rateLbl, capLbl, profTag);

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

    row.append(top, controls, syncRow);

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
      const sr = prog.sync_report;
      const syncMeta =
        prog.status === "done" && sr
          ? ` · ${sr.mode === "timeline" ? "Sync" : "Flow"} max ${sr.max_tempo_used}× / avg ${sr.avg_tempo_used}×${sr.silence_trimmed_ms > 500 ? ` · -${(sr.silence_trimmed_ms / 1000).toFixed(1)}s sil` : ""}${sr.cues_overflow ? ` · ${sr.cues_overflow} ovf` : ""}`
          : "";
      stTxt.textContent =
        prog.status === "done"
          ? `DONE · ${prog.completed_chunks}/${prog.total_chunks} · ${fmtMs(prog.elapsed_ms)}${syncMeta}`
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
        for (const vid of prog.muxed_voices || []) {
          const vm = getVoiceMeta(vid);
          const a = document.createElement("a");
          a.href = `/api/batch-jobs/${prog.batch_id}/item/${prog.item_id}/video?voice=${encodeURIComponent(vid)}`;
          a.textContent = `${vm.gender[0]} MP4`;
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
  let matchedByName = 0;
  let matchedByScript = 0;
  let unmatched = [];
  for (const f of files) {
    const content = await f.text();
    let loc = guessLocaleFromFilename(f.name);
    if (loc) {
      matchedByName += 1;
    } else {
      loc = detectLocaleFromContent(content);
      if (loc) matchedByScript += 1;
    }
    if (loc && state.batchItems[loc]) {
      state.batchItems[loc].fileName = f.name;
      state.batchItems[loc].srtContent = content;
    } else {
      unmatched.push(f.name);
    }
  }
  renderBatchRows();
  const total = matchedByName + matchedByScript;
  if (total) {
    const extra = matchedByScript ? ` (${matchedByScript} auto-detected by script)` : "";
    toast(`Loaded ${total} language SRT file(s)${extra}!`);
  }
  if (unmatched.length) {
    toast(`Couldn't detect language for: ${unmatched.join(", ")}. Upload in its row.`, 4500);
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
  el.batchDownloadVideosZipBtn?.classList.add("hidden");
  renderBatchRows();
  toast("Cleared all batch SRT files.");
});

async function runBatchJob(forceMuxVideos = false) {
  const activeItems = Object.values(state.batchItems).filter((it) => it && it.srtContent);
  if (!activeItems.length) return;
  if (forceMuxVideos && !state.videoAsset?.video_id) {
    return toast("Upload 1 shared video first to generate all dubbed MP4 videos.");
  }
  if (state.batchEventSource) {
    state.batchEventSource.close();
    state.batchEventSource = null;
  }

  const muxVideos = forceMuxVideos || (el.muxVideoToggle.checked && Boolean(state.videoAsset));
  el.batchRunBtn.disabled = true;
  if (el.batchGenVideosBtn) el.batchGenVideosBtn.disabled = true;
  el.batchSpinner.classList.toggle("hidden", forceMuxVideos);
  el.batchVidSpinner?.classList.toggle("hidden", !forceMuxVideos);
  if (forceMuxVideos) {
    el.batchGenVideosBtnText.textContent = "Generating Videos…";
  } else {
    el.batchRunBtnText.textContent = "Generating Audio…";
  }
  el.batchDownloadZipBtn.classList.add("hidden");
  el.batchDownloadVideosZipBtn?.classList.add("hidden");
  const label = forceMuxVideos
    ? `Batch Videos (${activeItems.length} lang${activeItems.length === 1 ? "" : "s"} → MP4 ZIP)`
    : `Multi-Language Batch (${activeItems.length} lang${activeItems.length === 1 ? "" : "s"})`;
  startExperiment(label, el.batchTimerBadge, {
    cues: "…",
    duration: state.videoAsset?.duration_formatted || "…",
  });

  try {
    const payload = {
      items: activeItems.map((it) => ({
        locale: it.locale,
        title: it.fileName || it.locale,
        voice: it.voice,
        dual_voice: Boolean(it.dualVoice),
        srt_content: it.srtContent,
        // Each language carries its OWN independent mode / rate% / max_tempo cap!
        // When generating dubbed videos with 1 shared video, always default to SRT Time-Synced ("timeline").
        mode: forceMuxVideos ? (it.mode || "timeline") : (it.mode || state.mode),
        rate_percent: Number(it.ratePercent ?? el.rateSlider.value),
        max_tempo: Number(it.maxTempo ?? getLanguageSyncProfile(it.locale).default_max_tempo ?? 1.25),
      })),
      mode: forceMuxVideos ? "timeline" : state.mode,
      rate_percent: Number(el.rateSlider.value),
      pitch_hz: Number(el.pitchSlider.value),
      volume_percent: Number(el.volumeSlider.value),
      global_concurrency: Number(el.batchConcurrencySelect.value),
      normalize_zwnj: el.normalizeZwnjToggle.checked,
      auto_fit_tempo: el.autoFitToggle.checked,
      strict_slot: el.strictSlotToggle.checked,
      max_tempo: null,
      video_id: state.videoAsset?.video_id || null,
      scale_srt_to_target: el.scaleSrtToggle.checked || forceMuxVideos,
      mux_video: muxVideos,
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

    const resetBtns = () => {
      el.batchSpinner.classList.add("hidden");
      el.batchVidSpinner?.classList.add("hidden");
      el.batchRunBtnText.textContent = "Generate All Audio";
      if (el.batchGenVideosBtnText) el.batchGenVideosBtnText.textContent = "Generate All Videos (ZIP)";
      updateBatchSummary();
    };

    const applyBatchSnap = (snap) => {
      const pMap = new Map();
      for (const it of snap.items || []) {
        pMap.set(it.locale, { ...it, batch_id: snap.batch_id });
      }
      renderBatchRows(pMap);
      if (snap.total_cues != null) el.kpiCues.textContent = String(snap.total_cues);
      if (snap.duration_formatted) el.kpiDuration.textContent = snap.duration_formatted;
      if (snap.first_audio_ms != null) el.kpiTtfa.textContent = fmtMs(snap.first_audio_ms);
      if (snap.completed_chunks > 0 && snap.cache_hit_pct != null) {
        el.kpiCacheHit.textContent = `${snap.cache_hit_pct}%`;
      }
      if (snap.total_bytes > 0) el.kpiSize.textContent = fmtBytes(snap.total_bytes);
      const pctTxt = `${snap.progress_pct}% (${snap.done_items}/${snap.total_items})`;
      if (snap.status !== "done") {
        if (forceMuxVideos && el.batchGenVideosBtnText) {
          el.batchGenVideosBtnText.textContent = `Muxing Videos… ${pctTxt}`;
        } else {
          el.batchRunBtnText.textContent = `Generating… ${pctTxt}`;
        }
      }
    };

    es.addEventListener("progress", (evt) => applyBatchSnap(JSON.parse(evt.data)));
    es.addEventListener("done", (evt) => {
      const snap = JSON.parse(evt.data);
      es.close();
      state.batchEventSource = null;
      resetBtns();
      el.batchDownloadZipBtn.href = `/api/batch-jobs/${snap.batch_id}/bundle`;
      el.batchDownloadZipBtn.classList.remove("hidden");
      if ((snap.video_count || 0) > 0 && el.batchDownloadVideosZipBtn) {
        el.batchDownloadVideosZipBtn.href = `/api/batch-jobs/${snap.batch_id}/bundle?videos_only=true`;
        el.batchDownloadVideosZipBtn.classList.remove("hidden");
      }
      applyBatchSnap(snap);
      finishExperiment("done", {
        inlineBadge: el.batchTimerBadge,
        cues: snap.total_cues ?? el.kpiCues.textContent,
        duration: snap.duration_formatted || el.kpiDuration.textContent,
        ttfa: snap.first_audio_ms != null ? fmtMs(snap.first_audio_ms) : "—",
        elapsedMs: snap.elapsed_ms,
        cacheHit: `${snap.cache_hit_pct ?? 0}%`,
        size: fmtBytes(snap.total_bytes),
      });
      refreshHealth();
      const vNote = (snap.video_count || 0) > 0 ? ` (${snap.video_count} MP4 video${snap.video_count === 1 ? "" : "s"} ready!)` : "";
      toast(`Batch ready! ${snap.done_items}/${snap.total_items} languages in ${fmtMs(snap.elapsed_ms)}${vNote}`);
    });
    es.addEventListener("error", () => {
      es.close();
      state.batchEventSource = null;
      finishExperiment("error", { inlineBadge: el.batchTimerBadge });
      resetBtns();
      toast("Batch stream ended with an error.");
    });
  } catch (err) {
    finishExperiment("error", { inlineBadge: el.batchTimerBadge });
    el.batchSpinner.classList.add("hidden");
    el.batchVidSpinner?.classList.add("hidden");
    el.batchRunBtnText.textContent = "Generate All Audio";
    if (el.batchGenVideosBtnText) el.batchGenVideosBtnText.textContent = "Generate All Videos (ZIP)";
    updateBatchSummary();
    toast(`Batch error: ${err.message}`, 4500);
  }
}

el.batchRunBtn.addEventListener("click", () => runBatchJob(false));
el.batchGenVideosBtn?.addEventListener("click", () => runBatchJob(true));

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
  const detTrans = detectLocaleFromContent(state.transSrtContent);
  if (detTrans && el.transSourceSelect) {
    el.transSourceSelect.value = detTrans;
  }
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
  startExperiment(
    `SRT Translate (→ ${state.transSelectedLocales.size} lang${state.transSelectedLocales.size === 1 ? "" : "s"})`,
    el.transTimerBadge,
    {
      cues: "…",
      duration: state.videoAsset?.duration_formatted || "…",
      ttfa: "—",
      cacheHit: "…",
      size: "…",
    }
  );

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
    const cueSummary = `${data.source_cues}×${data.items.length}`;
    const cacheStr = `${data.cache_hit_pct ?? 0}%`;
    const sizeStr = fmtBytes(data.total_output_bytes);
    finishExperiment("done", {
      inlineBadge: el.transTimerBadge,
      cues: cueSummary,
      duration: data.video_locked_formatted || data.source_duration_formatted || "—",
      ttfa: "—",
      elapsedMs: data.elapsed_ms,
      cacheHit: cacheStr,
      size: sizeStr,
    });
    el.transStatusLabel.textContent = `Done! ${data.items.length} SRTs (${data.total_translated_cues ?? data.source_cues * data.items.length} cues) · ${fmtMs(data.elapsed_ms)} · Cache ${cacheStr} · ${sizeStr}${lockInfo}`;
    toast(`Translated into ${data.items.length} Indian SRTs in ${fmtMs(data.elapsed_ms)}${lockInfo}!`);
  } catch (err) {
    finishExperiment("error", { inlineBadge: el.transTimerBadge });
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
      const pr = getLanguageSyncProfile(it.locale);
      state.batchItems[it.locale] = {
        locale: it.locale,
        voice: lv[0]?.id || "",
        dualVoice: false,
        fileName: "",
        srtContent: "",
        mode: "timeline",
        ratePercent: pr.base_rate_percent || 0,
        maxTempo: pr.default_max_tempo || 1.25,
      };
    }
    state.batchItems[it.locale].fileName = it.filename;
    state.batchItems[it.locale].srtContent = it.srt_content;
  }
  renderBatchRows();
  document.getElementById("batchCard")?.scrollIntoView({ behavior: "smooth", block: "start" });
  toast(`Loaded ${state.lastTranslatedItems.length} translated SRTs into Multi-Language Batch Studio!`);
});

// ---------- Free Script/SRT + Audio -> Exact-Frame Video Generator ----------

function syncVgenButtons() {
  const hasSrc = Boolean(state.vgenSrtContent.trim());
  el.vgenPlanBtn.disabled = !hasSrc;
  el.vgenRenderBtn.disabled = !hasSrc;
  if (!hasSrc) {
    el.vgenStatusLabel.textContent = "Select SRT/script to plan scenes";
  } else if (state.vgenScenes.length) {
    const tf = state.vgenScenes.reduce((acc, s) => acc + (s.frame_count || 0), 0);
    el.vgenStatusLabel.textContent = `${state.vgenScenes.length} scenes · ${tf} exact frames ready`;
  } else {
    el.vgenStatusLabel.textContent = "Ready — build plan or render directly";
  }
}

function renderVgenScenes() {
  if (!el.vgenScenesGrid) return;
  if (!state.vgenScenes.length) {
    el.vgenScenesGrid.classList.add("hidden");
    return;
  }
  el.vgenScenesGrid.innerHTML = "";
  for (const sc of state.vgenScenes) {
    const card = document.createElement("div");
    card.className = "vgen-scene-item";

    const head = document.createElement("div");
    head.className = "vgen-scene-head";
    head.innerHTML = `<strong>Clip ${sc.index}</strong><span class="mono">${sc.start_formatted} → ${sc.end_formatted} · ${sc.frame_count}f</span>`;

    const hlLbl = document.createElement("span");
    hlLbl.className = "vgen-field-label";
    hlLbl.textContent = "Animated Headline (no scene # in video)";
    const hl = document.createElement("input");
    hl.type = "text";
    hl.className = "vgen-scene-input";
    hl.value = sc.headline || (sc.keywords ? sc.keywords.replace(/\b\w/g, (m) => m.toUpperCase()) : "");
    hl.placeholder = "Headline shown & animated in video...";
    hl.addEventListener("input", () => {
      sc.headline = hl.value;
    });

    const txtLbl = document.createElement("span");
    txtLbl.className = "vgen-field-label";
    txtLbl.textContent = "Animated Script Text";
    const ex = document.createElement("input");
    ex.type = "text";
    ex.className = "vgen-scene-input";
    ex.value = sc.text || "";
    ex.placeholder = "Moving script text...";
    ex.addEventListener("input", () => {
      sc.text = ex.value;
    });

    const kwLbl = document.createElement("span");
    kwLbl.className = "vgen-field-label";
    kwLbl.textContent = "Photo Search Keywords";
    const kw = document.createElement("input");
    kw.type = "text";
    kw.className = "vgen-scene-input";
    kw.value = sc.keywords || "";
    kw.placeholder = "Image search keywords (English)...";
    kw.addEventListener("input", () => {
      sc.keywords = kw.value;
      sc.prompt = `clean editorial photograph, ${kw.value}, bright modern lighting, sharp focus, no text, no watermark`;
    });

    card.append(head, hlLbl, hl, txtLbl, ex, kwLbl, kw);

    // Per-clip interactive photo override controls (Swap from real HD search OR Upload your own!)
    const photoRow = document.createElement("div");
    photoRow.className = "vgen-clip-photo-row";

    const swapBtn = document.createElement("button");
    swapBtn.type = "button";
    swapBtn.className = "btn-secondary btn-sm";
    swapBtn.textContent = "⇄ Swap Photo";

    const upInput = document.createElement("input");
    upInput.type = "file";
    upInput.accept = ".jpg,.jpeg,.png,.webp,image/*";
    upInput.hidden = true;

    const upBtn = document.createElement("button");
    upBtn.type = "button";
    upBtn.className = "btn-ghost btn-sm";
    upBtn.textContent = "↑ Upload Photo";
    upBtn.addEventListener("click", () => upInput.click());

    const chosenTag = document.createElement("span");
    chosenTag.className = "vgen-clip-chosen";
    chosenTag.textContent = sc.custom_image_id
      ? "✓ Custom uploaded"
      : sc.selected_image_url
      ? "✓ Photo selected"
      : "";

    const pickerGrid = document.createElement("div");
    pickerGrid.className = "vgen-picker-grid hidden";

    upInput.addEventListener("change", async (e) => {
      const f = e.target.files?.[0];
      if (!f) return;
      upBtn.textContent = "Uploading…";
      try {
        const fd = new FormData();
        fd.append("file", f);
        const r = await fetch("/api/video-gen/upload-scene-image", { method: "POST", body: fd });
        const d = await r.json();
        if (!r.ok) throw new Error(d.detail || "Upload failed");
        sc.custom_image_id = d.image_id;
        sc.selected_image_url = "";
        chosenTag.textContent = `✓ ${d.filename}`;
        pickerGrid.classList.add("hidden");
        toast(`Custom photo set for Clip ${sc.index}!`);
      } catch (err) {
        toast(`Upload error: ${err.message}`, 4000);
      } finally {
        upBtn.textContent = "↑ Upload Photo";
        e.target.value = "";
      }
    });

    swapBtn.addEventListener("click", async () => {
      const q = (sc.keywords || sc.headline || "").trim();
      if (!q) return toast("Enter photo search keywords first.");
      swapBtn.disabled = true;
      swapBtn.textContent = "Searching…";
      try {
        const r = await fetch("/api/video-gen/search-photos", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            query: q,
            resolution: el.vgenResolutionSelect.value,
            pexels_key: el.vgenPexelsKeyInput?.value?.trim() || "",
            pixabay_key: el.vgenPixabayKeyInput?.value?.trim() || "",
            limit: 8,
          }),
        });
        const d = await r.json();
        if (!r.ok) throw new Error(d.detail || "Search failed");
        pickerGrid.innerHTML = "";
        if (!d.candidates?.length) {
          toast("No photos found — try simpler keywords or add a free Pexels key.");
          pickerGrid.classList.add("hidden");
        } else {
          for (const cand of d.candidates) {
            const btn = document.createElement("button");
            btn.type = "button";
            btn.className = `vgen-pick-item${sc.selected_image_url === cand.url ? " active" : ""}`;
            btn.title = cand.title || cand.source;
            btn.innerHTML = `<img src="${cand.thumb_url}" alt="${cand.source}" loading="lazy" /><div class="vgen-pick-src">${cand.source}</div>`;
            btn.addEventListener("click", () => {
              sc.selected_image_url = cand.url;
              sc.custom_image_id = "";
              chosenTag.textContent = `✓ ${cand.source} selected`;
              pickerGrid.querySelectorAll(".vgen-pick-item").forEach((b) => b.classList.toggle("active", b === btn));
              toast(`Selected ${cand.source} photo for Clip ${sc.index}!`);
            });
            pickerGrid.appendChild(btn);
          }
          pickerGrid.classList.remove("hidden");
        }
      } catch (err) {
        toast(`Photo search error: ${err.message}`, 4000);
      } finally {
        swapBtn.disabled = false;
        swapBtn.textContent = "⇄ Swap Photo";
      }
    });

    photoRow.append(upInput, swapBtn, upBtn, chosenTag);
    card.append(photoRow, pickerGrid);
    el.vgenScenesGrid.appendChild(card);
  }
  el.vgenScenesGrid.classList.remove("hidden");
  syncVgenButtons();
}

el.vgenSrtChooseBtn?.addEventListener("click", () => el.vgenSrtInput.click());
el.vgenSrtInput?.addEventListener("change", async (e) => {
  const f = e.target.files?.[0];
  if (!f) return;
  state.vgenSrtName = f.name;
  state.vgenSrtContent = await f.text();
  state.vgenScenes = [];
  el.vgenSrtName.textContent = f.name;
  el.vgenSrtName.classList.add("has-file");
  renderVgenScenes();
  syncVgenButtons();
  e.target.value = "";
});

el.vgenPasteBtn?.addEventListener("click", () => {
  state.pasteTarget = "vgen";
  if (el.pasteModalTitle) el.pasteModalTitle.textContent = "Paste SRT or Script for Video Generation";
  el.pasteTextarea.value = state.vgenSrtContent || "";
  el.pasteModal.classList.remove("hidden");
  el.pasteTextarea.focus();
});

el.vgenUseLoadedSrtBtn?.addEventListener("click", () => {
  if (!state.cues.length) return toast("Load an SRT file at the top first (or click Load Demo SRT).");
  state.vgenSrtName = state.filename || "loaded_script.srt";
  state.vgenSrtContent = serializeCuesClient(state.cues);
  state.vgenScenes = [];
  el.vgenSrtName.textContent = `${state.vgenSrtName} (${state.cues.length} cues)`;
  el.vgenSrtName.classList.add("has-file");
  renderVgenScenes();
  syncVgenButtons();
  toast(`Loaded ${state.cues.length} cues into Video Generator!`);
});

el.vgenAudioChooseBtn?.addEventListener("click", () => el.vgenAudioInput.click());
el.vgenAudioInput?.addEventListener("change", (e) => {
  const f = e.target.files?.[0];
  if (!f) return;
  state.vgenAudioFile = f;
  state.vgenUseJobAudio = false;
  el.vgenAudioName.textContent = f.name;
  el.vgenAudioName.classList.add("has-file");
  el.vgenAudioClearBtn.classList.remove("hidden");
  e.target.value = "";
});

el.vgenUseJobAudioBtn?.addEventListener("click", () => {
  if (!state.activeJobId) return toast("Generate an audio track first to reuse it.");
  state.vgenAudioFile = null;
  state.vgenUseJobAudio = true;
  el.vgenAudioName.textContent = `Active job (${state.activePlaybackVoice})`;
  el.vgenAudioName.classList.add("has-file");
  el.vgenAudioClearBtn.classList.remove("hidden");
  toast("Linked last generated audio track for exact frame locking!");
});

el.vgenAudioClearBtn?.addEventListener("click", () => {
  state.vgenAudioFile = null;
  state.vgenUseJobAudio = false;
  el.vgenAudioName.textContent = "Silent / SRT timing (optional)";
  el.vgenAudioName.classList.remove("has-file");
  el.vgenAudioClearBtn.classList.add("hidden");
});

async function buildVgenPlanInternal() {
  const payload = {
    srt_content: state.vgenSrtContent,
    num_scenes: Number(el.vgenScenesSelect.value),
    fps: Number(el.vgenFpsSelect.value),
    job_id: state.vgenUseJobAudio ? state.activeJobId : null,
    voice: state.vgenUseJobAudio ? state.activePlaybackVoice : null,
    normalize_zwnj: el.normalizeZwnjToggle.checked,
  };
  const res = await fetch("/api/video-gen/plan", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  const data = await res.json();
  if (!res.ok) throw new Error(data.detail || "Scene planning failed");
  state.vgenScenes = data.scenes || [];
  renderVgenScenes();
  return data;
}

// Color swatch helpers for YouTube-style video generator
el.vgenBgSwatches?.querySelectorAll(".swatch").forEach((btn) => {
  btn.addEventListener("click", () => {
    const bg = btn.dataset.bg;
    const txt = btn.dataset.txt;
    el.vgenBgColorInput.value = bg;
    if (txt) {
      el.vgenTextColorInput.value = txt;
      if (el.vgenTextColorHint) el.vgenTextColorHint.textContent = txt;
    }
    el.vgenBgSwatches.querySelectorAll(".swatch").forEach((s) => s.classList.toggle("active", s === btn));
  });
});
el.vgenHlSwatches?.querySelectorAll(".swatch").forEach((btn) => {
  btn.addEventListener("click", () => {
    el.vgenHighlightColorInput.value = btn.dataset.hl;
    el.vgenHlSwatches.querySelectorAll(".swatch").forEach((s) => s.classList.toggle("active", s === btn));
  });
});
el.vgenTextColorInput?.addEventListener("input", () => {
  if (el.vgenTextColorHint) el.vgenTextColorHint.textContent = el.vgenTextColorInput.value;
});
el.vgenBgColorInput?.addEventListener("input", () => {
  el.vgenBgSwatches?.querySelectorAll(".swatch").forEach((s) => s.classList.remove("active"));
});
el.vgenHighlightColorInput?.addEventListener("input", () => {
  el.vgenHlSwatches?.querySelectorAll(".swatch").forEach((s) => s.classList.remove("active"));
});

el.vgenPlanBtn?.addEventListener("click", async () => {
  if (!state.vgenSrtContent.trim()) return;
  el.vgenPlanBtn.disabled = true;
  el.vgenPlanBtn.textContent = "Planning…";
  try {
    const data = await buildVgenPlanInternal();
    toast(`Planned ${data.scene_count} exact-frame scenes (${data.total_frames} frames @ ${data.fps} fps)!`);
  } catch (err) {
    toast(`Plan error: ${err.message}`, 4500);
  } finally {
    el.vgenPlanBtn.textContent = "1. Build Scene Plan";
    syncVgenButtons();
  }
});

el.vgenRenderBtn?.addEventListener("click", async () => {
  if (!state.vgenSrtContent.trim()) return;
  if (state.vgenEventSource) {
    state.vgenEventSource.close();
    state.vgenEventSource = null;
  }

  el.vgenRenderBtn.disabled = true;
  el.vgenPlanBtn.disabled = true;
  el.vgenSpinner.classList.remove("hidden");
  el.vgenRenderBtnText.textContent = "Rendering…";
  el.vgenProgressWrap.classList.remove("hidden");
  el.vgenProgressFill.style.width = "0%";
  el.vgenProgressPct.textContent = "0%";
  el.vgenProgressLabel.textContent = "Planning scenes & fetching free visuals…";
  el.vgenResult.classList.add("hidden");
  el.vgenThumbPanel?.classList.add("hidden");

  startExperiment(
    `Video Gen (${el.vgenProviderSelect.value} · ${el.vgenResolutionSelect.value} @ ${el.vgenFpsSelect.value}fps)`,
    el.vgenTimerBadge,
    { cues: "…", duration: "…", ttfa: "—", cacheHit: "…", size: "…" }
  );

  try {
    if (!state.vgenScenes.length) {
      await buildVgenPlanInternal();
    }
    const fd = new FormData();
    fd.append("scenes_json", JSON.stringify(state.vgenScenes));
    fd.append("srt_content", state.vgenSrtContent || "");
    fd.append("title", state.vgenSrtName || "swarasrt_video");
    fd.append("provider", el.vgenProviderSelect.value);
    fd.append("pexels_key", el.vgenPexelsKeyInput?.value?.trim() || "");
    fd.append("pixabay_key", el.vgenPixabayKeyInput?.value?.trim() || "");
    fd.append("resolution", el.vgenResolutionSelect.value);
    fd.append("fps", el.vgenFpsSelect.value);
    fd.append("motion", el.vgenMotionSelect.value);
    fd.append("bg_color", el.vgenBgColorInput?.value || "#ffffff");
    fd.append("text_color", el.vgenTextColorInput?.value || "");
    fd.append("highlight_color", el.vgenHighlightColorInput?.value || "#2563eb");
    fd.append("highlight_style", el.vgenHighlightStyleSelect?.value || "karaoke");
    fd.append("brand_name", el.vgenBrandInput?.value?.trim() || "");
    fd.append("brand_position", el.vgenBrandPosSelect?.value || "top_right");
    fd.append("burn_captions", el.vgenBurnCaptionsToggle.checked ? "true" : "false");
    fd.append("normalize_zwnj", el.normalizeZwnjToggle.checked ? "true" : "false");
    if (state.vgenAudioFile) {
      fd.append("audio", state.vgenAudioFile);
    } else if (state.vgenUseJobAudio && state.activeJobId) {
      fd.append("job_id", state.activeJobId);
      fd.append("voice", state.activePlaybackVoice || "");
    }

    const res = await fetch("/api/video-gen/render", { method: "POST", body: fd });
    const started = await res.json();
    if (!res.ok) throw new Error(started.detail || "Video render failed to start");

    state.lastVgenId = started.vgen_id;
    el.kpiCues.textContent = `${started.total_scenes} sc / ${started.total_frames}f`;
    const es = new EventSource(`/api/video-gen/${started.vgen_id}/events`);
    state.vgenEventSource = es;

    es.addEventListener("progress", (evt) => {
      const snap = JSON.parse(evt.data);
      el.vgenProgressFill.style.width = `${snap.progress_pct || 0}%`;
      el.vgenProgressPct.textContent = `${snap.progress_pct || 0}%`;
      const stageMap = {
        images: `Fetching/generating scene images (${snap.done_scenes}/${snap.total_scenes})…`,
        rendering: `Encoding exact-frame clips (${snap.done_scenes}/${snap.total_scenes})…`,
        muxing: "Concatenating clips & locking exact audio sync…",
      };
      el.vgenProgressLabel.textContent = stageMap[snap.stage] || "Working…";
      if (snap.first_image_ms) el.kpiTtfa.textContent = fmtMs(snap.first_image_ms);
      if (snap.total_scenes && snap.done_scenes > 0) {
        el.kpiCacheHit.textContent = `${Math.round((snap.cache_hits / snap.done_scenes) * 100)}%`;
      }
    });

    es.addEventListener("done", (evt) => {
      const snap = JSON.parse(evt.data);
      es.close();
      state.vgenEventSource = null;
      const rep = snap.report;
      el.vgenProgressFill.style.width = "100%";
      el.vgenProgressPct.textContent = "100%";
      el.vgenProgressLabel.textContent = `Done · ${rep.actual_frames} frames @ ${rep.fps} fps in ${fmtMs(rep.elapsed_ms)}`;

      const drift = rep.frame_drift || 0;
      el.vgenFrameAuditPill.textContent =
        Math.abs(drift) <= 1 ? `EXACT FRAMES · ${rep.actual_frames}/${rep.target_frames}` : `FRAMES · ${rep.actual_frames}/${rep.target_frames}`;
      const provStr = Object.entries(rep.providers_summary || {})
        .map(([k, v]) => `${k}:${v}`)
        .join(" ");
      const syncTag = rep.speech_aligned ? " · audio-locked" : " · cue-locked";
      el.vgenResultMeta.textContent = `${rep.width}×${rep.height} @ ${rep.fps}fps · ${rep.output_duration_formatted} · Δ ${drift >= 0 ? "+" : ""}${drift}f · ${rep.word_states || 0} words${syncTag} · ${fmtBytes(rep.output_bytes)} · ${fmtMs(rep.elapsed_ms)} [${provStr}]`;
      el.vgenDownloadBtn.href = rep.download_url;
      el.vgenDownloadBtn.setAttribute("download", rep.filename);
      el.vgenPreviewVideo.src = `${rep.preview_url}?_=${Date.now()}`;

      if (rep.thumbnail_url && el.vgenThumbPanel) {
        el.vgenThumbImg.src = `${rep.thumbnail_url}?_=${Date.now()}`;
        el.vgenThumbDownloadBtn.href = rep.thumbnail_download_url;
        el.vgenThumbDownloadBtn.setAttribute("download", rep.thumb_filename || "thumbnail.jpg");
        el.vgenThumbTitleInput.value = rep.thumbnail_title || "";
        el.vgenThumbStyleSelect.value = rep.thumbnail_style || "split";
        el.vgenThumbPanel.classList.remove("hidden");
      }

      el.vgenGallery.innerHTML = "";
      for (const sc of rep.scenes || []) {
        const th = document.createElement("div");
        th.className = "vgen-thumb";
        th.innerHTML = `<img src="${sc.image_url}" alt="Scene ${sc.index}" /><div class="vgen-thumb-cap">S${sc.index} · ${sc.frame_count}f · ${sc.provider_used || "img"}</div>`;
        el.vgenGallery.appendChild(th);
      }
      el.vgenGallery.classList.remove("hidden");
      el.vgenResult.classList.remove("hidden");

      finishExperiment("done", {
        inlineBadge: el.vgenTimerBadge,
        cues: `${rep.scenes.length} sc (${rep.actual_frames}f)`,
        duration: rep.output_duration_formatted,
        ttfa: fmtMs(rep.first_image_ms),
        elapsedMs: rep.elapsed_ms,
        cacheHit: `${rep.cache_hit_pct}%`,
        size: fmtBytes(rep.output_bytes),
      });
      el.vgenSpinner.classList.add("hidden");
      el.vgenRenderBtnText.textContent = "2. Generate Images & Render MP4";
      syncVgenButtons();
      toast(`Generated ${rep.output_duration_formatted} MP4 (${rep.actual_frames} exact frames) in ${fmtMs(rep.elapsed_ms)}!`);
    });

    es.addEventListener("error", (evt) => {
      es.close();
      state.vgenEventSource = null;
      finishExperiment("error", { inlineBadge: el.vgenTimerBadge });
      let msg = "Video generation failed.";
      try {
        msg = JSON.parse(evt.data)?.error || msg;
      } catch {}
      el.vgenProgressLabel.textContent = `Error: ${msg}`;
      el.vgenSpinner.classList.add("hidden");
      el.vgenRenderBtnText.textContent = "2. Generate Images & Render MP4";
      syncVgenButtons();
      toast(`Video gen error: ${msg}`, 5000);
    });
  } catch (err) {
    finishExperiment("error", { inlineBadge: el.vgenTimerBadge });
    el.vgenProgressLabel.textContent = `Error: ${err.message}`;
    el.vgenSpinner.classList.add("hidden");
    el.vgenRenderBtnText.textContent = "2. Generate Images & Render MP4";
    syncVgenButtons();
    toast(`Video gen error: ${err.message}`, 5000);
  }
});

el.vgenThumbRegenBtn?.addEventListener("click", async () => {
  if (!state.lastVgenId) return toast("Generate a video first.");
  el.vgenThumbRegenBtn.disabled = true;
  el.vgenThumbRegenBtn.textContent = "Updating…";
  try {
    const res = await fetch(`/api/video-gen/${state.lastVgenId}/thumbnail`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        title: el.vgenThumbTitleInput.value.trim(),
        style: el.vgenThumbStyleSelect.value,
        bg_color: el.vgenBgColorInput?.value || "#ffffff",
        text_color: el.vgenTextColorInput?.value || "",
        highlight_color: el.vgenHighlightColorInput?.value || "#facc15",
        brand_name: el.vgenBrandInput?.value?.trim() || "",
      }),
    });
    const data = await res.json();
    if (!res.ok) throw new Error(data.detail || "Thumbnail update failed");
    el.vgenThumbImg.src = `${data.thumbnail_url}?_=${Date.now()}`;
    toast("Thumbnail updated!");
  } catch (err) {
    toast(`Thumbnail error: ${err.message}`, 4000);
  } finally {
    el.vgenThumbRegenBtn.disabled = false;
    el.vgenThumbRegenBtn.textContent = "Regenerate Thumbnail";
  }
});

// Persist optional free stock photo keys locally in browser
try {
  if (el.vgenPexelsKeyInput) {
    el.vgenPexelsKeyInput.value = localStorage.getItem("swarasrt_pexels_key") || "";
    el.vgenPexelsKeyInput.addEventListener("input", () => {
      localStorage.setItem("swarasrt_pexels_key", el.vgenPexelsKeyInput.value.trim());
    });
  }
  if (el.vgenPixabayKeyInput) {
    el.vgenPixabayKeyInput.value = localStorage.getItem("swarasrt_pixabay_key") || "";
    el.vgenPixabayKeyInput.addEventListener("input", () => {
      localStorage.setItem("swarasrt_pixabay_key", el.vgenPixabayKeyInput.value.trim());
    });
  }
} catch {}

// Init
loadExperimentLog();
syncSliderLabels();
syncEmbedState();
syncVgenButtons();
loadVoiceCatalog();
refreshHealth();
drawWaveform();

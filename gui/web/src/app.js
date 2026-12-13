const api = () => window.pywebview.api;

// Progress weight of each entry status, per job kind; the maximum = finished.
const STAGE_WEIGHTS = {
  processing: { pending: 0, downloading: 1, recognizing: 2, ready: 3, not_recognized: 3, error: 3 },
  saving: { pending: 0, saving: 1, saved: 2, error: 2 },
};
const REVIEWABLE = ["ready", "not_recognized"];

function app() {
  return {
    screen: "menu",
    mode: "download", // "download" (YouTube) or "reformat" (local files)
    url: "",
    error: null,
    entries: [], // playlist selection
    job: null, // snapshot of the backend job being shown
    reviewEntries: [],
    pollHandle: null,
    settings: { output_folder: "", naming_pattern: "", language: "en" },
    patternWords: {},
    saved: false,
    lang: "en",
    appVersion: "",
    update: { available: false, version: "", checking: false, state: "idle", progress: 0, error: null, message: "" },

    async init() {
      // A link or file dropped onto the window would navigate away from the app.
      ["dragover", "drop"].forEach((type) => window.addEventListener(type, (event) => event.preventDefault()));
      window.addEventListener("mousemove", (event) => {
        document.documentElement.style.setProperty("--mx", `${(event.clientX / window.innerWidth) * 100}%`);
        document.documentElement.style.setProperty("--my", `${(event.clientY / window.innerHeight) * 100}%`);
      });
      this._scheduleEmberFlare();

      const info = await api().get_app_info();
      this.appVersion = info.version;
      this.patternWords = info.pattern_words;
      this.settings = info.settings;
      this._setLanguage(info.settings.language);
      if (info.can_update) this.checkForUpdate(true);
    },

    t(key) {
      return (TRANSLATIONS[this.lang] || TRANSLATIONS.en)[key] ?? TRANSLATIONS.en[key] ?? key;
    },

    _setLanguage(language) {
      this.lang = language;
      document.documentElement.lang = language;
    },

    // ----- Screens ---------------------------------------------------------

    reset() {
      clearInterval(this.pollHandle);
      this.screen = this.mode === "reformat" ? "menu" : "input";
      this.mode = "download";
      this.url = "";
      this.error = null;
      this.entries = [];
      this.job = null;
      this.reviewEntries = [];
    },

    async goToMenu() {
      if (this.job && !this.job.finished) {
        if (!confirm(this.t("cancel_confirm"))) return;
        await api().cancel_job();
      }
      this.reset();
      this.screen = "menu";
    },

    // ----- YouTube download -----------------------------------------------

    async analyze() {
      this.error = null;
      const previousScreen = this.entries.length ? "select" : "input";
      this.screen = "analyzing";
      try {
        const result = await api().resolve_url(this.url);
        if (result.error) throw result.error;
        const known = new Set(this.entries.map((entry) => entry.id));
        const added = result.entries.filter((entry) => !known.has(entry.id));
        this.entries = [...this.entries, ...added.map((entry) => ({ ...entry, selected: true }))];
        this.url = "";
        this.screen = "select";
      } catch (error) {
        this.error = this.t("error_prefix") + error;
        this.screen = previousScreen;
      }
    },

    get selectedCount() {
      return this.entries.filter((entry) => entry.selected).length;
    },

    selectAll(value) {
      this.entries.forEach((entry) => (entry.selected = value));
    },

    removeUnselected() {
      this.entries = this.entries.filter((entry) => entry.selected);
    },

    startDownload() {
      this.mode = "download";
      this._startJob(api().start_download(this.entries.filter((entry) => entry.selected)));
    },

    // ----- Reformat local files ---------------------------------------------

    startReformat(source) {
      this.mode = "reformat";
      this._startJob(api().start_reformat(source));
    },

    // ----- Review & save ------------------------------------------------------

    get failedEntries() {
      return (this.job?.entries || []).filter((entry) => entry.status === "error");
    },

    startSaving() {
      const edits = this.reviewEntries.map(({ id, title, artist }) => ({ id, title, artist }));
      this._startJob(api().start_saving(edits));
    },

    // ----- Jobs (processing / saving) -------------------------------------------

    async _startJob(request) {
      this.error = null;
      const result = await request;
      if (result.error_code === "busy") {
        this.error = this.t("job_busy");
        return;
      }
      if (!result.started) return; // e.g. the file dialog was cancelled
      this.job = result;
      this.screen = "progress";
      this._poll();
    },

    _poll() {
      clearInterval(this.pollHandle);
      this.pollHandle = setInterval(async () => {
        const job = await api().get_job();
        if (!job || job.kind !== this.job?.kind) return;
        this.job = job;
        if (!job.finished) return;

        clearInterval(this.pollHandle);
        if (job.kind === "processing") {
          this.reviewEntries = job.entries.filter((entry) => REVIEWABLE.includes(entry.status));
          if (job.error_code === "youtube_changed") this.checkForUpdate(true);
          this.screen = "review";
        } else {
          this.screen = "done";
        }
      }, 500);
    },

    get progressPercent() {
      if (!this.job?.entries.length) return 0;
      const weights = STAGE_WEIGHTS[this.job.kind];
      const finished = Math.max(...Object.values(weights));
      const done = this.job.entries.reduce((sum, entry) => sum + (weights[entry.status] ?? 0), 0);
      return Math.round((done / (this.job.entries.length * finished)) * 100);
    },

    statusClass(status) {
      if (status === "ready" || status === "saved") return "text-gold";
      if (status === "error" || status === "not_recognized") return "text-accent";
      return "text-ink-dim";
    },

    // ----- Configuration ------------------------------------------------------

    async openConfig() {
      this.settings = await api().get_settings();
      this.saved = false;
      this.screen = "config";
    },

    changeLanguage(language) {
      this.settings.naming_pattern = this._translatePattern(this.settings.naming_pattern, this.lang, language);
      this._setLanguage(language);
    },

    get languages() {
      return Object.keys(TRANSLATIONS);
    },

    get patternWordList() {
      return Object.values(this.patternWords[this.lang] || {});
    },

    get defaultPattern() {
      const words = this.patternWords[this.lang] || {};
      return `${words.artist} - ${words.title}`;
    },

    _translatePattern(pattern, fromLanguage, toLanguage) {
      const fromWords = this.patternWords[fromLanguage];
      const toWords = this.patternWords[toLanguage];
      if (!pattern || !fromWords || !toWords) return pattern;
      return Object.keys(fromWords).reduce(
        (result, role) => result.replace(new RegExp(`\\b${fromWords[role]}\\b`, "g"), toWords[role]),
        pattern
      );
    },

    async pickOutputFolder() {
      this.settings = await api().pick_output_folder();
    },

    async saveSettings() {
      this.settings = await api().save_settings(this.settings.naming_pattern, this.lang);
      this.saved = true;
      setTimeout(() => (this.saved = false), 2000);
    },

    // ----- Self-update ----------------------------------------------------------

    async checkForUpdate(silent) {
      this.update.checking = true;
      if (!silent) this.update.message = this.t("update_checking");
      try {
        const result = await api().check_for_update();
        this.update.available = !!result.available;
        this.update.version = result.version || "";
        if (silent) return;
        if (result.error) this.update.message = this.t("update_check_failed") + result.error;
        else if (result.available) this.update.message = `${this.t("update_available")} v${result.version}`;
        else this.update.message = this.t("update_up_to_date");
      } finally {
        this.update.checking = false;
      }
    },

    openReleasePage() {
      api().open_release_page();
    },

    async startUpdate() {
      this.update.error = null;
      const result = await api().start_update();
      if (result.error_code) {
        this.update.error = this.t(`update_error_${result.error_code}`);
        return;
      }
      this.update.state = "downloading";
      const handle = setInterval(async () => {
        const state = await api().get_update_state();
        this.update.state = state.state;
        this.update.progress = state.progress;
        if (state.state === "error") {
          this.update.error = this.t("update_failed") + state.error;
          clearInterval(handle);
        }
      }, 400);
    },

    quit() {
      api().quit_app();
    },

    // ----- Ambient ember flares (decoration) -------------------------------------

    _scheduleEmberFlare() {
      setTimeout(() => {
        this._spawnEmberFlare();
        this._scheduleEmberFlare();
      }, 8000 + Math.random() * 12000);
    },

    _spawnEmberFlare() {
      const gradientId = `ember-gradient-${Math.random().toString(36).slice(2)}`;
      const flare = document.createElement("div");
      flare.className = "ember-flare";
      flare.style.left = `${Math.random() * 80}vw`;
      flare.style.top = `${Math.random() * 80}vh`;
      flare.innerHTML = `<svg viewBox="0 0 64 110" width="100%" height="100%">
        <defs>
          <linearGradient id="${gradientId}" x1="0" y1="1" x2="0" y2="0">
            <stop offset="0%" stop-color="#7a1420"/>
            <stop offset="55%" stop-color="#c31f2e"/>
            <stop offset="100%" stop-color="#cba24e"/>
          </linearGradient>
        </defs>
        <ellipse cx="16" cy="90" rx="15" ry="11" transform="rotate(-18 16 90)" fill="url(#${gradientId})"/>
        <rect x="27" y="8" width="7" height="82" fill="url(#${gradientId})"/>
        <path fill="url(#${gradientId})" d="M34 8 C54 14 62 32 56 48 C50 36 38 30 34 38 Z"/>
      </svg>`;
      document.body.appendChild(flare);
      flare.addEventListener("animationend", () => flare.remove());
    },
  };
}

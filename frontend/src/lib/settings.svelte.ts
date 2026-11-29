import { api, type Settings } from "./api";

const DEFAULTS: Settings = {
  theme: "auto",
  fontSize: 19,
  playbackRate: 1,
  autoScroll: true,
  highlightWords: true,
  readCaptions: false,
  exportDir: "",
};

class SettingsStore {
  value: Settings = $state({ ...DEFAULTS });
  private timer: ReturnType<typeof setTimeout> | null = null;

  async load() {
    try {
      this.value = { ...DEFAULTS, ...(await api.settings()) };
    } catch { /* se usan los valores por defecto */ }
    this.applyTheme();
  }

  update(patch: Partial<Settings>) {
    this.value = { ...this.value, ...patch };
    if ("theme" in patch) this.applyTheme();
    if (this.timer) clearTimeout(this.timer);
    this.timer = setTimeout(() => api.saveSettings(this.value).catch(() => {}), 400);
  }

  applyTheme() {
    const t = this.value.theme;
    const dark = window.matchMedia("(prefers-color-scheme: dark)").matches;
    document.documentElement.dataset.theme = t === "auto" ? (dark ? "dark" : "light") : t;
  }
}

export const settings = new SettingsStore();

window.matchMedia("(prefers-color-scheme: dark)").addEventListener("change", () => settings.applyTheme());

/** Mensajes breves en pantalla. */
class Toasts {
  items: { id: number; text: string; kind: "info" | "error" }[] = $state([]);
  private n = 0;
  show(text: string, kind: "info" | "error" = "info", ms = 4500) {
    const id = ++this.n;
    this.items = [...this.items, { id, text, kind }];
    setTimeout(() => this.dismiss(id), ms);
  }
  dismiss(id: number) {
    this.items = this.items.filter((t) => t.id !== id);
  }
}

export const toasts = new Toasts();

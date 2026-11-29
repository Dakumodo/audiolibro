export type BlockType = "paragraph" | "heading" | "image" | "caption";

export interface SentenceSpan { start: number; end: number }
export interface SourceRef { page?: number | null; bbox?: number[] | null; href?: string | null; anchor?: string | null }
export interface Block {
  id: string; type: BlockType; text: string; sentences: SentenceSpan[]; skipped: boolean;
  image?: string | null; link?: string | null; source: SourceRef;
}
export interface Chapter { id: string; title: string; level: number; skipped: boolean; blocks: Block[] }
export interface Book {
  id: string; title: string; author: string; language: string; format: "pdf" | "epub";
  cover?: string | null; page_count: number; page_sizes: number[][]; warnings: string[]; chapters: Chapter[];
}
export interface BookSummary {
  id: string; title: string; author: string; format: string; cover: string | null; language: string;
  chapters: number; added_at: number; last_opened: number; pct: number; source_name: string;
}
export interface Mark { o: number; d: number; s: number; e: number }
export interface TTSResult { audio: string; marks: Mark[]; duration: number; cached: boolean; prefetch: number }
export interface Voice {
  id: string; name: string; locale: string; language: string; localeName: string; gender: string;
  multilingual: boolean; personalities: string[]; friendly: string;
}
export interface VoiceSettings { voice: string; rate: number; pitch: number }
export interface Settings {
  theme: "auto" | "light" | "dark" | "sepia"; fontSize: number; playbackRate: number; autoScroll: boolean;
  highlightWords: boolean; readCaptions: boolean; exportDir: string;
}
export interface Progress { book_id?: string; block_id?: string; position?: number; pct?: number }
export interface ExportJob {
  id: string; book_id: string; status: "pending" | "running" | "done" | "error" | "cancelled"; phase: string;
  done: number; total: number; percent: number; error: string; files: string[]; out_dir: string; created: number;
}

export class ApiError extends Error {
  constructor(public status: number, message: string) { super(message); }
}

async function req<T>(method: string, url: string, body?: unknown, signal?: AbortSignal): Promise<T> {
  const init: RequestInit = { method, signal };
  if (body instanceof FormData) init.body = body;
  else if (body !== undefined) {
    init.body = JSON.stringify(body);
    init.headers = { "Content-Type": "application/json" };
  }
  let res: Response;
  try {
    res = await fetch(url, init);
  } catch (e) {
    if ((e as Error).name === "AbortError") throw e;
    throw new ApiError(0, "No se pudo conectar con la aplicación local.");
  }
  if (!res.ok) {
    let msg = res.statusText;
    try { msg = (await res.json()).detail ?? msg; } catch { /* sin cuerpo JSON */ }
    throw new ApiError(res.status, typeof msg === "string" ? msg : JSON.stringify(msg));
  }
  return res.json() as Promise<T>;
}

export const api = {
  books: () => req<BookSummary[]>("GET", "/api/books"),
  book: (id: string) => req<Book>("GET", `/api/books/${id}`),
  upload: (file: File) => {
    const fd = new FormData();
    fd.append("file", file);
    return req<{ id: string; title: string }>("POST", "/api/books", fd);
  },
  patchBook: (id: string, patch: { title?: string; chapters?: Record<string, object>; blocks?: Record<string, object> }) =>
    req<Book>("PATCH", `/api/books/${id}`, patch),
  reextract: (id: string) => req<Book>("POST", `/api/books/${id}/reextract`),
  deleteBook: (id: string) => req<{ ok: boolean }>("DELETE", `/api/books/${id}`),
  coverUrl: (id: string) => `/api/books/${id}/cover`,
  imageUrl: (id: string, name: string) => `/api/books/${id}/images/${encodeURIComponent(name)}`,
  pageUrl: (id: string, page: number, zoom = 1.5) => `/api/books/${id}/page/${page}.png?zoom=${zoom}`,

  progress: (id: string) => req<Progress>("GET", `/api/progress/${id}`),
  saveProgress: (id: string, block_id: string, position: number) =>
    req<{ ok: boolean; pct: number }>("PUT", `/api/progress/${id}`, { block_id, position }),

  settings: () => req<Settings>("GET", "/api/settings"),
  saveSettings: (s: Partial<Settings>) => req<Settings>("PUT", "/api/settings", s),

  voices: (refresh = false) => req<Voice[]>("GET", `/api/voices${refresh ? "?refresh=true" : ""}`),
  bookVoice: (id: string) => req<VoiceSettings>("GET", `/api/books/${id}/voice`),
  saveBookVoice: (id: string, v: VoiceSettings) => req<VoiceSettings>("PUT", `/api/books/${id}/voice`, v),
  cachedStatus: (id: string, v: VoiceSettings) => req<Record<string, number>>("POST", `/api/books/${id}/cached`, v),

  tts: (book_id: string, block_id: string, v: VoiceSettings, signal?: AbortSignal) =>
    req<TTSResult>("POST", "/api/tts/block", { book_id, block_id, ...v }, signal),
  preview: (v: VoiceSettings) => req<{ audio: string }>("POST", "/api/tts/preview", v),

  startExport: (body: {
    book_id: string; chapter_ids: string[]; voice: string; rate: number; pitch: number;
    mp3: boolean; subtitles: boolean; m4b: boolean; zip: boolean; out_dir: string;
  }) => req<ExportJob>("POST", "/api/exports", body),
  exports: (bookId?: string) => req<ExportJob[]>("GET", `/api/exports${bookId ? `?book_id=${bookId}` : ""}`),
  cancelExport: (id: string) => req<{ cancelled: boolean }>("DELETE", `/api/exports/${id}`),
  openExportFolder: (id: string) => req<{ ok: boolean }>("POST", `/api/exports/${id}/open`),
  exportFileUrl: (id: string, path: string) => `/api/exports/${id}/file?path=${encodeURIComponent(path)}`,
  exportEvents: (id: string) => new EventSource(`/api/exports/${id}/events`),
};

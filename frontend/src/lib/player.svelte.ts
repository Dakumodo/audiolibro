import { api, ApiError, type Block, type Book, type Mark, type TTSResult, type VoiceSettings } from "./api";

const PREFETCH = 3;
const SAVE_EVERY_MS = 4000;

interface StartOpts { charOffset?: number; timeMs?: number; autoplay?: boolean }

/** Reproductor: cola de bloques, síntesis con precarga, sincronización palabra a palabra. */
export class Player {
  book: Book | null = $state.raw(null);
  queue: string[] = $state.raw([]);
  index = $state(-1);
  playing = $state(false);
  loading = $state(false);
  error: string | null = $state(null);
  marks: Mark[] = $state.raw([]);
  wordIdx = $state(-1);
  voice: VoiceSettings = $state({ voice: "", rate: 0, pitch: 0 });
  rate = $state(1);
  time = $state(0);
  duration = $state(0);
  sleepAt: number | null = $state(null);
  sleepEndOfChapter = $state(false);
  finished = $state(false);

  readCaptions = false;
  onSave: ((pct: number) => void) | null = null;

  private audio: HTMLAudioElement;
  private results = new Map<string, Promise<TTSResult>>();
  private blocks = new Map<string, { block: Block; chapterId: string }>();
  private loadedBlock: string | null = null;
  private token = 0;
  private raf = 0;
  private lastSave = 0;
  private pendingTimeMs: number | null = null;

  constructor() {
    this.audio = new Audio();
    this.audio.preload = "auto";
    (this.audio as HTMLAudioElement & { preservesPitch: boolean }).preservesPitch = true;
    this.audio.addEventListener("ended", () => this.onEnded());
    this.audio.addEventListener("error", () => {
      if (this.audio.src && this.playing) this.fail("No se pudo reproducir el audio de este párrafo.");
    });
    this.audio.addEventListener("loadedmetadata", () => (this.duration = this.audio.duration * 1000));
    this.setupMediaSession();
  }

  // ------------------------------------------------------------------ estado derivado
  get currentBlockId(): string | null { return this.queue[this.index] ?? null; }
  get currentBlock(): Block | null {
    const id = this.currentBlockId;
    return id ? this.blocks.get(id)?.block ?? null : null;
  }
  get currentChapterId(): string | null {
    const id = this.currentBlockId;
    return id ? this.blocks.get(id)?.chapterId ?? null : null;
  }
  get wordRange(): { s: number; e: number } | null {
    const m = this.marks[this.wordIdx];
    return m ? { s: m.s, e: m.e } : null;
  }
  get sentenceIdx(): number {
    const b = this.currentBlock;
    const w = this.wordRange;
    if (!b || !w) return -1;
    return b.sentences.findIndex((s) => s.start <= w.s && w.s < s.end);
  }
  chapterOf(blockId: string): string | null { return this.blocks.get(blockId)?.chapterId ?? null; }
  inQueue(blockId: string): boolean { return this.queue.includes(blockId); }

  // ------------------------------------------------------------------ carga
  load(book: Book, voice: VoiceSettings, readCaptions: boolean, resume?: { block_id?: string; position?: number }) {
    this.stop();
    this.book = book;
    this.voice = { ...voice };
    this.readCaptions = readCaptions;
    this.results.clear();
    this.rebuild(book);
    this.index = -1;
    this.finished = false;
    if (resume?.block_id) {
      const i = this.queue.indexOf(resume.block_id);
      if (i >= 0) {
        this.index = i;
        this.pendingTimeMs = (resume.position ?? 0) * 1000;
      }
    }
    if (this.index < 0 && this.queue.length) this.index = 0;
    this.updateMediaMetadata();
  }

  /** Recalcula la cola (tras omitir/incluir bloques o capítulos) conservando la posición. */
  rebuild(book: Book) {
    const current = this.currentBlockId;
    this.book = book;
    this.blocks.clear();
    const q: string[] = [];
    for (const ch of book.chapters) {
      for (const b of ch.blocks) {
        this.blocks.set(b.id, { block: b, chapterId: ch.id });
        if (ch.skipped || b.skipped || !b.text.trim()) continue;
        if (b.type === "image") continue;
        if (b.type === "caption" && !this.readCaptions) continue;
        q.push(b.id);
      }
    }
    this.queue = q;
    if (current) {
      const i = q.indexOf(current);
      if (i >= 0) this.index = i;
      else {
        // el bloque actual quedó omitido: siguiente bloque legible del libro
        const order = book.chapters.flatMap((c) => c.blocks.map((b) => b.id));
        const pos = order.indexOf(current);
        const next = order.slice(pos + 1).find((id) => q.includes(id));
        this.index = next ? q.indexOf(next) : Math.min(this.index, q.length - 1);
        if (this.playing) void this.startBlock(this.index);
      }
    }
  }

  // ------------------------------------------------------------------ control
  async play() {
    if (!this.queue.length) return;
    this.error = null;
    this.finished = false;
    if (this.index < 0) this.index = 0;
    this.playing = true;
    if (this.loadedBlock === this.currentBlockId && this.audio.src && !this.audio.ended) {
      try { await this.audio.play(); } catch (e) { this.fail(String(e)); return; }
      this.loop();
    } else {
      const t = this.pendingTimeMs;
      this.pendingTimeMs = null;
      await this.startBlock(this.index, t ? { timeMs: t } : {});
    }
  }

  pause() {
    this.playing = false;
    this.audio.pause();
    cancelAnimationFrame(this.raf);
    this.save(true);
  }

  toggle() { this.playing ? this.pause() : void this.play(); }

  stop() {
    this.token++;
    this.playing = false;
    this.loading = false;
    this.audio.pause();
    this.audio.removeAttribute("src");
    this.audio.load();
    this.loadedBlock = null;
    this.marks = [];
    this.wordIdx = -1;
    cancelAnimationFrame(this.raf);
  }

  async playFrom(blockId: string, charOffset = 0) {
    let i = this.queue.indexOf(blockId);
    if (i < 0) {
      // bloque no legible (imagen/omitido): el siguiente legible
      const order = this.book?.chapters.flatMap((c) => c.blocks.map((b) => b.id)) ?? [];
      const next = order.slice(order.indexOf(blockId) + 1).find((id) => this.queue.includes(id));
      if (!next) return;
      i = this.queue.indexOf(next);
      charOffset = 0;
    }
    this.playing = true;
    this.finished = false;
    await this.startBlock(i, { charOffset });
  }

  next() { this.jump(this.index + 1); }
  prev() {
    if (this.audio.currentTime > 3 && this.loadedBlock === this.currentBlockId) {
      this.audio.currentTime = 0;
      return;
    }
    this.jump(this.index - 1);
  }

  nextChapter() {
    const ch = this.currentChapterId;
    const i = this.queue.findIndex((id, k) => k > this.index && this.chapterOf(id) !== ch);
    if (i >= 0) this.jump(i);
  }

  prevChapter() {
    const ch = this.currentChapterId;
    const start = this.queue.findIndex((id) => this.chapterOf(id) === ch);
    if (this.index > start) return this.jump(start);
    const prevCh = start > 0 ? this.chapterOf(this.queue[start - 1]) : null;
    if (!prevCh) return this.jump(0);
    this.jump(this.queue.findIndex((id) => this.chapterOf(id) === prevCh));
  }

  /** Lleva la lectura a un bloque (o al siguiente legible). Sigue sonando si estaba sonando. */
  goToBlock(blockId: string) {
    let i = this.queue.indexOf(blockId);
    if (i < 0) {
      const order = this.book?.chapters.flatMap((c) => c.blocks.map((b) => b.id)) ?? [];
      const next = order.slice(order.indexOf(blockId) + 1).find((id) => this.queue.includes(id));
      if (!next) return;
      i = this.queue.indexOf(next);
    }
    this.jump(i);
  }

  goToChapter(chapterId: string, autoplay = this.playing) {
    const i = this.queue.findIndex((id) => this.chapterOf(id) === chapterId);
    if (i >= 0) this.jump(i, autoplay);
  }

  seekBy(seconds: number) {
    if (this.loadedBlock !== this.currentBlockId) return;
    const t = this.audio.currentTime + seconds;
    if (t < 0) {
      if (this.index > 0) this.jump(this.index - 1);
      else this.audio.currentTime = 0;
    } else if (t > this.audio.duration) this.jump(this.index + 1);
    else this.audio.currentTime = t;
  }

  setRate(r: number) {
    this.rate = r;
    this.audio.playbackRate = r;
  }

  setVoice(v: VoiceSettings) {
    const changed = v.voice !== this.voice.voice || v.rate !== this.voice.rate || v.pitch !== this.voice.pitch;
    this.voice = { ...v };
    if (!changed) return;
    this.results.clear();
    const char = this.wordRange?.s ?? 0;
    if (this.playing) void this.startBlock(this.index, { charOffset: char });
    else {
      this.loadedBlock = null;
      this.audio.removeAttribute("src");
    }
  }

  setSleep(minutes: number | "chapter" | null) {
    this.sleepEndOfChapter = minutes === "chapter";
    this.sleepAt = typeof minutes === "number" ? Date.now() + minutes * 60_000 : null;
  }

  private jump(i: number, autoplay = this.playing) {
    if (i < 0 || i >= this.queue.length) return;
    if (autoplay) {
      this.playing = true;
      void this.startBlock(i);
    } else {
      this.token++;
      this.index = i;
      this.loadedBlock = null;
      this.pendingTimeMs = null;
      this.marks = [];
      this.wordIdx = -1;
      this.audio.pause();
      this.save(true);
    }
  }

  // ------------------------------------------------------------------ núcleo
  private fetchResult(blockId: string): Promise<TTSResult> {
    let p = this.results.get(blockId);
    if (!p) {
      const book = this.book!;
      p = api.tts(book.id, blockId, this.voice);
      p.catch(() => this.results.delete(blockId));
      this.results.set(blockId, p);
    }
    return p;
  }

  private prefetch() {
    for (let k = 1; k <= PREFETCH; k++) {
      const id = this.queue[this.index + k];
      if (id) this.fetchResult(id).catch(() => {});
    }
  }

  private async startBlock(i: number, opts: StartOpts = {}) {
    const my = ++this.token;
    this.index = i;
    const id = this.queue[i];
    if (!id) return;
    this.loading = true;
    this.error = null;
    this.wordIdx = -1;
    this.marks = [];
    this.audio.pause();
    let r: TTSResult;
    try {
      r = await this.fetchResult(id);
    } catch (e) {
      if (my !== this.token) return;
      this.fail(e instanceof ApiError ? e.message : String(e));
      return;
    }
    if (my !== this.token) return;
    this.marks = r.marks;
    this.loadedBlock = id;
    this.audio.src = r.audio;
    this.audio.playbackRate = this.rate;
    let start = 0;
    if (opts.timeMs) start = opts.timeMs;
    else if (opts.charOffset) {
      const m = r.marks.find((mk) => mk.s >= opts.charOffset!) ?? r.marks[r.marks.length - 1];
      if (m) start = Math.max(0, m.o - 80);
    }
    if (start) this.audio.currentTime = start / 1000;
    this.prefetch();
    if (!this.playing && opts.autoplay !== true) {
      this.loading = false;
      return;
    }
    try {
      await this.audio.play();
    } catch (e) {
      if (my !== this.token) return;
      if ((e as Error).name === "AbortError") return;
      this.fail(`No se pudo reproducir: ${(e as Error).message}`);
      return;
    }
    if (my !== this.token) return;
    this.loading = false;
    this.playing = true;
    this.save(true);
    this.updateMediaMetadata();
    this.loop();
  }

  private onEnded() {
    if (!this.playing) return;
    const nextIdx = this.index + 1;
    if (nextIdx >= this.queue.length) {
      this.playing = false;
      this.finished = true;
      this.save(true);
      return;
    }
    if (this.sleepEndOfChapter && this.chapterOf(this.queue[nextIdx]) !== this.currentChapterId) {
      this.sleepEndOfChapter = false;
      this.jump(nextIdx, false);
      this.playing = false;
      return;
    }
    void this.startBlock(nextIdx);
  }

  private loop() {
    cancelAnimationFrame(this.raf);
    const tick = () => {
      if (!this.playing) return;
      const t = this.audio.currentTime * 1000;
      this.time = t;
      const idx = findMark(this.marks, t);
      if (idx !== this.wordIdx) this.wordIdx = idx;
      if (this.sleepAt && Date.now() >= this.sleepAt) {
        this.sleepAt = null;
        this.pause();
        return;
      }
      this.save(false);
      this.raf = requestAnimationFrame(tick);
    };
    this.raf = requestAnimationFrame(tick);
  }

  private save(force: boolean) {
    const id = this.currentBlockId;
    if (!this.book || !id) return;
    const now = Date.now();
    if (!force && now - this.lastSave < SAVE_EVERY_MS) return;
    this.lastSave = now;
    const pos = this.loadedBlock === id ? this.audio.currentTime : 0;
    api.saveProgress(this.book.id, id, pos).then((r) => this.onSave?.(r.pct)).catch(() => {});
  }

  private fail(msg: string) {
    this.loading = false;
    this.playing = false;
    this.error = msg;
    this.audio.pause();
    cancelAnimationFrame(this.raf);
  }

  // ------------------------------------------------------------------ teclas multimedia
  private setupMediaSession() {
    const ms = navigator.mediaSession;
    if (!ms) return;
    ms.setActionHandler("play", () => void this.play());
    ms.setActionHandler("pause", () => this.pause());
    ms.setActionHandler("nexttrack", () => this.next());
    ms.setActionHandler("previoustrack", () => this.prev());
    ms.setActionHandler("seekforward", () => this.seekBy(10));
    ms.setActionHandler("seekbackward", () => this.seekBy(-10));
  }

  private updateMediaMetadata() {
    if (!navigator.mediaSession || !this.book) return;
    const ch = this.book.chapters.find((c) => c.id === this.currentChapterId);
    navigator.mediaSession.metadata = new MediaMetadata({
      title: ch?.title ?? this.book.title,
      artist: this.book.author,
      album: this.book.title,
      artwork: this.book.cover ? [{ src: api.coverUrl(this.book.id) }] : [],
    });
  }
}

function findMark(marks: Mark[], t: number): number {
  let lo = 0, hi = marks.length - 1, ans = -1;
  while (lo <= hi) {
    const mid = (lo + hi) >> 1;
    if (marks[mid].o <= t) { ans = mid; lo = mid + 1; } else hi = mid - 1;
  }
  return ans;
}

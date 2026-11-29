<script lang="ts">
  import { onDestroy, onMount, tick } from "svelte";
  import { api, type Block, type Book, type VoiceSettings } from "../lib/api";
  import { Player } from "../lib/player.svelte";
  import { settings, toasts } from "../lib/settings.svelte";
  import BlockView from "./BlockView.svelte";
  import ChapterSidebar from "./ChapterSidebar.svelte";
  import ExportPanel from "./ExportPanel.svelte";
  import Icon from "./Icon.svelte";
  import PageViewer from "./PageViewer.svelte";
  import PlayerBar from "./PlayerBar.svelte";
  import SettingsDialog from "./SettingsDialog.svelte";
  import VoicePicker from "./VoicePicker.svelte";

  let { bookId, onclose }: { bookId: string; onclose: () => void } = $props();

  const player = new Player();
  let book = $state.raw<Book | null>(null);
  let voice: VoiceSettings = $state({ voice: "", rate: 0, pitch: 0 });
  let error = $state("");
  let viewId: string | null = $state(null);
  let following = $state(true);
  let sidebar = $state(window.innerWidth > 900);
  let scroller: HTMLElement | undefined = $state();
  let showVoice = $state(false);
  let showExport: { chapter: string | null } | null = $state(null);
  let showSettings = $state(false);
  let pageView: { page: number; bbox: number[] | null } | null = $state(null);
  let lightbox: { src: string; alt: string } | null = $state(null);
  let resumeNote = $state("");
  let programmaticScroll = 0;
  let lastCh: string | null = null;

  onMount(async () => {
    try {
      const [b, v, prog] = await Promise.all([api.book(bookId), api.bookVoice(bookId), api.progress(bookId)]);
      book = b;
      voice = v;
      player.setRate(settings.value.playbackRate || 1);
      player.load(b, v, settings.value.readCaptions, prog);
      viewId = player.currentChapterId ?? b.chapters.find((c) => !c.skipped)?.id ?? b.chapters[0]?.id ?? null;
      if (prog.block_id && player.currentBlockId === prog.block_id && (prog.pct ?? 0) > 0) {
        const ch = b.chapters.find((c) => c.id === viewId);
        resumeNote = `Continúas en «${ch?.title ?? ""}». Pulsa reproducir para seguir escuchando.`;
      }
      for (const w of b.warnings) toasts.show(w, "error", 8000);
      await tick();
      scrollToCurrent(false);
    } catch (e) {
      error = (e as Error).message;
    }
  });

  onDestroy(() => player.stop());

  const viewChapter = $derived(book?.chapters.find((c) => c.id === viewId) ?? null);
  const viewIndex = $derived(book && viewId ? book.chapters.findIndex((c) => c.id === viewId) : -1);
  const playingChapter = $derived(book?.chapters.find((c) => c.id === player.currentChapterId) ?? null);
  const passed = $derived.by(() => {
    const s = new Set<string>();
    if (!book || !player.currentChapterId) return s;
    for (const c of book.chapters) {
      if (c.id === player.currentChapterId) break;
      s.add(c.id);
    }
    return s;
  });
  const voiceName = $derived(voice.voice ? voice.voice.split("-").slice(2).join("-").replace("Neural", "") : "Voz");

  // seguir la lectura: cambia de capítulo y desplaza hasta el párrafo
  $effect(() => {
    const ch = player.currentChapterId;
    const id = player.currentBlockId;
    void player.sentenceIdx;
    if (!ch || !id) return;
    const chapterChanged = ch !== lastCh;
    lastCh = ch;
    if (chapterChanged && following && viewId !== ch) viewId = ch;
    if (!following || !settings.value.autoScroll) return;
    tick().then(() => scrollToCurrent(true));
  });

  function scrollToCurrent(smooth: boolean) {
    if (!scroller) return;
    const id = player.currentBlockId;
    if (!id) return;
    const el = scroller.querySelector(`[data-block="${id}"]`) as HTMLElement | null;
    if (!el) return;
    const target = (el.querySelector(".sent") as HTMLElement | null) ?? el;
    const r = target.getBoundingClientRect();
    const sr = scroller.getBoundingClientRect();
    const margin = sr.height * 0.22;
    if (r.top >= sr.top + margin && r.bottom <= sr.bottom - margin) return;
    programmaticScroll = Date.now();
    target.scrollIntoView({ block: "center", behavior: smooth ? "smooth" : "instant" });
  }

  function userScrolled() {
    if (Date.now() - programmaticScroll < 900) return;
    if (player.playing && following) following = false;
  }

  function backToReading() {
    following = true;
    if (player.currentChapterId) viewId = player.currentChapterId;
    tick().then(() => scrollToCurrent(true));
  }

  function selectChapter(id: string) {
    viewId = id;
    if (scroller) scroller.scrollTop = 0;
    if (player.playing) following = id === player.currentChapterId;
    else player.goToChapter(id, false);
    if (window.innerWidth <= 900) sidebar = false;
  }

  function playFrom(block: Block, charOffset: number) {
    following = true;
    resumeNote = "";
    void player.playFrom(block.id, charOffset);
  }

  async function patch(p: Parameters<typeof api.patchBook>[1]) {
    try {
      const b = await api.patchBook(bookId, p);
      book = b;
      player.rebuild(b);
    } catch (e) {
      toasts.show((e as Error).message, "error");
    }
  }

  function toggleBlock(b: Block) { patch({ blocks: { [b.id]: { skipped: !b.skipped } } }); }
  function toggleChapter(id: string) {
    const c = book?.chapters.find((x) => x.id === id);
    if (c) patch({ chapters: { [id]: { skipped: !c.skipped } } });
  }

  async function saveVoice(v: VoiceSettings) {
    showVoice = false;
    voice = v;
    player.setVoice(v);
    try { await api.saveBookVoice(bookId, v); } catch { /* no crítico */ }
  }

  async function goToLink(blockId: string) {
    const ch = player.chapterOf(blockId);
    if (!ch) return;
    resumeNote = "";
    following = true;
    player.goToBlock(blockId);
    viewId = ch;
    await tick();
    const el = scroller?.querySelector(`[data-block="${blockId}"]`) as HTMLElement | null;
    if (el) {
      programmaticScroll = Date.now();
      el.scrollIntoView({ block: "start" });
    } else if (scroller) scroller.scrollTop = 0;
  }

  function gotoView(delta: number) {
    if (!book) return;
    const c = book.chapters[viewIndex + delta];
    if (c) selectChapter(c.id);
  }

  function onKey(e: KeyboardEvent) {
    const t = e.target as HTMLElement;
    if (t.closest("input, textarea, select, [role=dialog]") || showVoice || showExport || showSettings || pageView || lightbox) return;
    if (e.key === " " || e.code === "Space") { e.preventDefault(); player.toggle(); }
    else if (e.key === "ArrowRight" && e.shiftKey) { e.preventDefault(); player.nextChapter(); }
    else if (e.key === "ArrowLeft" && e.shiftKey) { e.preventDefault(); player.prevChapter(); }
    else if (e.key === "ArrowRight" && !e.altKey) { e.preventDefault(); player.next(); }
    else if (e.key === "ArrowLeft" && !e.altKey) { e.preventDefault(); player.prev(); }
    else if (e.key === "+" || e.key === "=") player.setRate(Math.min(3, +(player.rate + 0.1).toFixed(2)));
    else if (e.key === "-") player.setRate(Math.max(0.5, +(player.rate - 0.1).toFixed(2)));
  }
</script>

<svelte:window onkeydown={onKey} />

<div class="reader" style:--fs={`${settings.value.fontSize}px`}>
  <header class="top">
    <button class="icon-btn" title="Biblioteca" onclick={onclose}><Icon name="back" /></button>
    <button class="icon-btn" class:active={sidebar} title="Capítulos" onclick={() => (sidebar = !sidebar)}><Icon name="list" /></button>
    <div class="titles">
      <div class="bt">{book?.title ?? "Cargando…"}</div>
      {#if book?.author}<div class="muted small">{book.author}</div>{/if}
    </div>
    <button class="icon-btn" title="Voz" onclick={() => (showVoice = true)}><Icon name="voice" /></button>
    <button class="icon-btn" title="Descargar audio" onclick={() => (showExport = { chapter: null })} disabled={!book}><Icon name="download" /></button>
    <button class="icon-btn" title="Ajustes" onclick={() => (showSettings = true)}><Icon name="settings" /></button>
  </header>

  <div class="body">
    {#if sidebar && book}
      <aside><ChapterSidebar chapters={book.chapters} {viewId} playingId={player.currentChapterId} {passed}
        onselect={selectChapter} onrename={(id, title) => patch({ chapters: { [id]: { title } } })}
        ontoggle={toggleChapter} onexport={(id) => (showExport = { chapter: id })} /></aside>
    {/if}

    <main class="scroll" bind:this={scroller} onwheel={userScrolled} ontouchmove={userScrolled} onscroll={() => { if (Date.now() - programmaticScroll > 900 && player.playing && following) userScrolled(); }}>
      {#if error}
        <div class="center"><p class="err">{error}</p><button class="btn" onclick={onclose}>Volver a la biblioteca</button></div>
      {:else if !book}
        <div class="center muted">Abriendo libro…</div>
      {:else if viewChapter}
        <article class="text-col">
          {#if resumeNote && !player.playing}
            <div class="note"><Icon name="book" size={18} /><span>{resumeNote}</span><button class="icon-btn" onclick={() => (resumeNote = "")} aria-label="Cerrar"><Icon name="close" size={16} /></button></div>
          {/if}
          {#if viewChapter.skipped}
            <div class="note warn">
              <Icon name="eyeOff" size={18} />
              <span>Esta sección se omite al leer (parece índice, créditos o notas).</span>
              <button class="btn small" onclick={() => toggleChapter(viewChapter.id)}>Incluirla</button>
            </div>
          {/if}
          <p class="chapter-label">{viewChapter.title}</p>
          {#each viewChapter.blocks as b (b.id)}
            <BlockView
              block={b}
              bookId={book.id}
              current={b.id === player.currentBlockId}
              active={b.id === player.currentBlockId && player.marks.length > 0}
              playable={player.inQueue(b.id)}
              wordRange={b.id === player.currentBlockId ? player.wordRange : null}
              sentenceIdx={b.id === player.currentBlockId ? player.sentenceIdx : -1}
              highlightWords={settings.value.highlightWords}
              hasPages={book.format === "pdf"}
              onplay={(c) => playFrom(b, c)}
              ontoggle={() => toggleBlock(b)}
              onpage={() => (pageView = { page: b.source.page ?? 0, bbox: b.source.bbox ?? null })}
              onimage={(src, alt) => (lightbox = { src, alt })}
              onlink={goToLink}
            />
          {/each}
          <nav class="chapter-nav">
            <button class="btn ghost" disabled={viewIndex <= 0} onclick={() => gotoView(-1)}><Icon name="back" size={18} /> Anterior</button>
            <button class="btn ghost" disabled={viewIndex >= book.chapters.length - 1} onclick={() => gotoView(1)}>Siguiente <span style="transform: scaleX(-1); display: inline-grid"><Icon name="back" size={18} /></span></button>
          </nav>
        </article>
      {/if}
    </main>

    {#if (!following || viewId !== player.currentChapterId) && player.currentBlockId && (player.playing || viewId !== player.currentChapterId)}
      <button class="follow" onclick={backToReading}><Icon name="follow" size={18} /> Volver a la lectura</button>
    {/if}
  </div>

  {#if book}
    <PlayerBar {player} chapterTitle={playingChapter?.title ?? ""} {voiceName} onvoice={() => (showVoice = true)} />
  {/if}
</div>

{#if showVoice && book}
  <VoicePicker current={voice} language={book.language} onsave={saveVoice} onclose={() => (showVoice = false)} />
{/if}
{#if showExport && book}
  <ExportPanel {book} {voice} initialChapter={showExport.chapter} onclose={() => (showExport = null)} />
{/if}
{#if showSettings}
  <SettingsDialog onclose={() => (showSettings = false)} />
{/if}
{#if pageView && book}
  <PageViewer {book} page={pageView.page} bbox={pageView.bbox} onclose={() => (pageView = null)} />
{/if}
{#if lightbox}
  <div class="lightbox" role="presentation" onclick={() => (lightbox = null)}>
    <img src={lightbox.src} alt={lightbox.alt} />
    {#if lightbox.alt}<p>{lightbox.alt}</p>{/if}
  </div>
{/if}

<style>
  .reader { height: 100%; display: flex; flex-direction: column; }
  .top { display: flex; align-items: center; gap: 4px; padding: 8px 10px; border-bottom: 1px solid var(--border); background: var(--surface); }
  .titles { flex: 1; min-width: 0; padding: 0 8px; }
  .bt { font-weight: 600; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
  .titles .small { white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
  .body { flex: 1; min-height: 0; display: flex; position: relative; }
  aside { width: 280px; flex: none; border-right: 1px solid var(--border); background: var(--surface); }
  main { flex: 1; min-width: 0; }
  .text-col {
    max-width: 44em; margin: 0 auto; padding: 32px clamp(20px, 5vw, 64px) 120px;
    font-family: var(--reader-font); font-size: var(--fs); line-height: 1.7;
  }
  .chapter-label { font-family: var(--ui-font); font-size: 12px; text-transform: uppercase; letter-spacing: 0.08em; color: var(--text-3); margin: 0 0 8px; }
  .note { display: flex; align-items: center; gap: 10px; font-family: var(--ui-font); font-size: 14px; padding: 10px 12px; border-radius: 10px; background: var(--hl-sentence); margin-bottom: 20px; }
  .note span { flex: 1; }
  .note.warn { background: var(--surface-2); }
  .btn.small { height: 28px; padding: 0 10px; }
  .chapter-nav { display: flex; justify-content: space-between; margin-top: 48px; font-family: var(--ui-font); font-size: 14px; }
  .center { display: grid; place-items: center; gap: 12px; height: 100%; text-align: center; padding: 24px; }
  .err { color: var(--danger); }
  .follow {
    position: absolute; bottom: 16px; left: 50%; transform: translateX(-50%);
    display: inline-flex; align-items: center; gap: 8px; padding: 9px 16px; border-radius: 22px;
    background: var(--text); color: var(--bg); box-shadow: var(--shadow-lg); font-weight: 500; z-index: 10;
  }
  .lightbox { position: fixed; inset: 0; background: rgba(0, 0, 0, 0.85); display: grid; place-items: center; align-content: center; gap: 12px; z-index: 80; padding: 24px; cursor: zoom-out; }
  .lightbox img { max-width: 100%; max-height: 86vh; border-radius: 6px; }
  .lightbox p { color: #eee; margin: 0; text-align: center; }
  @media (max-width: 900px) {
    aside { position: absolute; inset: 0 auto 0 0; z-index: 20; box-shadow: var(--shadow-lg); width: min(300px, 85vw); }
  }
</style>

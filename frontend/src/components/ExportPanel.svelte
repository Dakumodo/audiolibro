<script lang="ts">
  import { onDestroy, onMount } from "svelte";
  import { api, type Book, type ExportJob, type VoiceSettings } from "../lib/api";
  import { settings, toasts } from "../lib/settings.svelte";
  import Icon from "./Icon.svelte";
  import Modal from "./Modal.svelte";

  let { book, voice, onclose, initialChapter = null }:
    { book: Book; voice: VoiceSettings; onclose: () => void; initialChapter?: string | null } = $props();

  const readable = $derived(book.chapters.filter((c) => c.blocks.some((b) => b.type !== "image" && b.text)));
  let chosen: Record<string, boolean> = $state({});
  let mp3 = $state(true);
  let subtitles = $state(true);
  let m4b = $state(false);
  let zip = $state(false);
  let outDir = $state("");
  let jobs: ExportJob[] = $state([]);
  let cached: Record<string, number> = $state({});
  const sources = new Map<string, EventSource>();

  onMount(async () => {
    for (const c of readable) chosen[c.id] = initialChapter ? c.id === initialChapter : !c.skipped;
    outDir = settings.value.exportDir;
    try {
      jobs = await api.exports(book.id);
      for (const j of jobs) if (j.status === "running" || j.status === "pending") follow(j.id);
      cached = await api.cachedStatus(book.id, voice);
    } catch { /* opcional */ }
  });
  onDestroy(() => sources.forEach((s) => s.close()));

  const selectedIds = $derived(readable.filter((c) => chosen[c.id]).map((c) => c.id));
  const chars = $derived(
    readable.filter((c) => chosen[c.id]).reduce((n, c) => n + c.blocks.reduce((m, b) => m + (b.skipped || b.type === "image" ? 0 : b.text.length), 0), 0)
  );

  function follow(id: string) {
    if (sources.has(id)) return;
    const es = api.exportEvents(id);
    sources.set(id, es);
    es.onmessage = (ev) => {
      const j = JSON.parse(ev.data) as ExportJob;
      jobs = jobs.some((x) => x.id === j.id) ? jobs.map((x) => (x.id === j.id ? j : x)) : [j, ...jobs];
      if (["done", "error", "cancelled"].includes(j.status)) {
        es.close();
        sources.delete(id);
        if (j.status === "done") toasts.show("Exportación terminada");
        if (j.status === "error") toasts.show(`Error al exportar: ${j.error}`, "error", 9000);
      }
    };
    es.onerror = () => { es.close(); sources.delete(id); };
  }

  async function start() {
    if (!selectedIds.length) return;
    if (outDir !== settings.value.exportDir) settings.update({ exportDir: outDir });
    try {
      const j = await api.startExport({ book_id: book.id, chapter_ids: selectedIds, ...voice, mp3, subtitles, m4b, zip, out_dir: outDir });
      jobs = [j, ...jobs];
      follow(j.id);
    } catch (e) {
      toasts.show((e as Error).message, "error");
    }
  }

  function setAll(v: boolean) {
    for (const c of readable) chosen[c.id] = v && !c.skipped;
  }

  const fname = (p: string) => p.split(/[\\/]/).pop();
  const fmtHours = (n: number) => {
    const min = n / 15 / 60;
    return min < 60 ? `${Math.max(1, Math.round(min))} min` : `${(min / 60).toFixed(1)} h`;
  };
</script>

<Modal title="Descargar audio" {onclose} width={640}>
  <section>
    <div class="head">
      <h3>Capítulos</h3>
      <div>
        <button class="btn ghost small" onclick={() => setAll(true)}>Todos</button>
        <button class="btn ghost small" onclick={() => setAll(false)}>Ninguno</button>
      </div>
    </div>
    <div class="chapters scroll">
      {#each readable as c (c.id)}
        <label class="ch" class:skipped={c.skipped} style:padding-left={`${10 + (c.level - 1) * 16}px`}>
          <input type="checkbox" bind:checked={chosen[c.id]} />
          <span class="t">{c.title}</span>
          {#if cached[c.id] === 1}<span class="cached" title="Ya generado: no necesita conexión"><Icon name="check" size={14} /></span>{/if}
          {#if c.skipped}<span class="muted small">omitido</span>{/if}
        </label>
      {/each}
    </div>
    <p class="muted small">{selectedIds.length} capítulos · ≈ {fmtHours(chars)} de audio · voz {voice.voice}</p>
  </section>

  <section>
    <h3>Formatos</h3>
    <div class="formats">
      <label class="opt"><input type="checkbox" bind:checked={mp3} /><div><strong>MP3 por capítulo</strong><span class="muted small">Con portada y etiquetas</span></div></label>
      <label class="opt"><input type="checkbox" bind:checked={subtitles} /><div><strong>Subtítulos VTT / LRC</strong><span class="muted small">Texto sincronizado con el audio</span></div></label>
      <label class="opt"><input type="checkbox" bind:checked={m4b} /><div><strong>Audiolibro M4B</strong><span class="muted small">Un solo archivo con capítulos</span></div></label>
      <label class="opt"><input type="checkbox" bind:checked={zip} /><div><strong>ZIP</strong><span class="muted small">Todo empaquetado</span></div></label>
    </div>
  </section>

  <label class="field">
    <span>Carpeta de destino</span>
    <input class="input" bind:value={outDir} />
  </label>

  {#if jobs.length}
    <section>
      <h3>Exportaciones</h3>
      {#each jobs as j (j.id)}
        <div class="job">
          <div class="row">
            <strong class="phase">{j.phase}</strong>
            <span class="muted small">{j.percent}%</span>
          </div>
          <div class="bar"><span style:width={`${j.percent}%`} class:err={j.status === "error"}></span></div>
          {#if j.status === "error"}<p class="err-text small">{j.error}</p>{/if}
          <div class="row">
            {#if j.status === "running" || j.status === "pending"}
              <button class="btn ghost small" onclick={() => api.cancelExport(j.id)}>Cancelar</button>
            {/if}
            {#if j.status === "done"}
              <button class="btn small" onclick={() => api.openExportFolder(j.id)}><Icon name="folder" size={16} /> Abrir carpeta</button>
              <details>
                <summary class="muted small">{j.files.length} archivos</summary>
                <ul>
                  {#each j.files as f}<li><a href={api.exportFileUrl(j.id, f)} download>{fname(f)}</a></li>{/each}
                </ul>
              </details>
            {/if}
          </div>
        </div>
      {/each}
    </section>
  {/if}

  {#snippet footer()}
    <button class="btn ghost" onclick={onclose}>Cerrar</button>
    <button class="btn primary" disabled={!selectedIds.length || !(mp3 || m4b || zip)} onclick={start}>
      <Icon name="download" size={18} /> Generar
    </button>
  {/snippet}
</Modal>

<style>
  section { margin-bottom: 20px; }
  label.field { margin-bottom: 20px; }
  h3 { font-size: 13px; text-transform: uppercase; letter-spacing: 0.04em; color: var(--text-2); margin: 0 0 8px; }
  .head { display: flex; justify-content: space-between; align-items: center; }
  .btn.small { height: 28px; padding: 0 10px; font-size: 13px; }
  .chapters { max-height: 220px; border: 1px solid var(--border); border-radius: var(--radius); }
  .ch { display: flex; align-items: center; gap: 10px; padding: 7px 10px; border-bottom: 1px solid var(--border); cursor: pointer; }
  .ch:last-child { border-bottom: 0; }
  .ch .t { flex: 1; min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .ch.skipped .t { color: var(--text-3); }
  .cached { color: var(--accent); display: inline-grid; }
  .formats { display: grid; grid-template-columns: 1fr 1fr; gap: 8px; }
  .opt { display: flex; gap: 10px; align-items: flex-start; padding: 10px; border: 1px solid var(--border); border-radius: var(--radius); cursor: pointer; }
  .opt input { margin-top: 2px; }
  .opt div { display: grid; }
  .job { padding: 10px 12px; border: 1px solid var(--border); border-radius: var(--radius); margin-bottom: 8px; display: grid; gap: 8px; }
  .row { display: flex; align-items: center; justify-content: space-between; gap: 8px; flex-wrap: wrap; }
  .phase { font-weight: 500; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; flex: 1; min-width: 0; }
  .bar { height: 6px; background: var(--surface-3); border-radius: 3px; overflow: hidden; }
  .bar span { display: block; height: 100%; background: var(--accent); transition: width 0.3s; }
  .bar span.err { background: var(--danger); }
  .err-text { color: var(--danger); margin: 0; }
  details ul { margin: 6px 0 0; padding-left: 18px; max-height: 140px; overflow: auto; }
  details a { color: var(--accent); }
  p { margin: 8px 0 0; }
  @media (max-width: 560px) { .formats { grid-template-columns: 1fr; } }
</style>

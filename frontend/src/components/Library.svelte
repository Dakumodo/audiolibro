<script lang="ts">
  import { onMount } from "svelte";
  import { api, type BookSummary } from "../lib/api";
  import { toasts } from "../lib/settings.svelte";
  import Icon from "./Icon.svelte";
  import SettingsDialog from "./SettingsDialog.svelte";

  let { onopen }: { onopen: (id: string) => void } = $props();

  let books: BookSummary[] = $state([]);
  let loading = $state(true);
  let uploading: string[] = $state([]);
  let dragging = $state(false);
  let fileInput: HTMLInputElement;
  let showSettings = $state(false);
  let confirmDelete: BookSummary | null = $state(null);

  async function refresh() {
    try {
      books = await api.books();
    } catch (e) {
      toasts.show((e as Error).message, "error");
    } finally {
      loading = false;
    }
  }

  onMount(refresh);

  async function handleFiles(files: FileList | File[] | null) {
    if (!files) return;
    const list = Array.from(files).filter((f) => /\.(epub|pdf)$/i.test(f.name));
    if (!list.length) {
      toasts.show("Solo se aceptan archivos .epub o .pdf", "error");
      return;
    }
    let lastId: string | null = null;
    for (const f of list) {
      uploading = [...uploading, f.name];
      try {
        const r = await api.upload(f);
        lastId = r.id;
        toasts.show(`«${r.title}» añadido a la biblioteca`);
      } catch (e) {
        toasts.show(`${f.name}: ${(e as Error).message}`, "error", 8000);
      } finally {
        uploading = uploading.filter((n) => n !== f.name);
      }
    }
    await refresh();
    if (list.length === 1 && lastId) onopen(lastId);
  }

  async function remove(b: BookSummary) {
    confirmDelete = null;
    await api.deleteBook(b.id);
    toasts.show(`«${b.title}» eliminado`);
    refresh();
  }
</script>

<svelte:window
  ondragover={(e) => { e.preventDefault(); dragging = true; }}
  ondragleave={(e) => { if (!e.relatedTarget) dragging = false; }}
  ondrop={(e) => { e.preventDefault(); dragging = false; handleFiles(e.dataTransfer?.files ?? null); }}
/>

<div class="page scroll">
  <header>
    <div class="brand">
      <span class="logo"><Icon name="book" size={22} /></span>
      <div>
        <h1>Audiolibro</h1>
        <p class="muted small">Tus EPUB y PDF leídos en voz alta</p>
      </div>
    </div>
    <div class="actions">
      <button class="icon-btn" title="Ajustes" onclick={() => (showSettings = true)}><Icon name="settings" /></button>
      <button class="btn primary" onclick={() => fileInput.click()}><Icon name="upload" size={18} /> Añadir libro</button>
    </div>
    <input bind:this={fileInput} type="file" accept=".epub,.pdf" multiple hidden
      onchange={(e) => { handleFiles(e.currentTarget.files); e.currentTarget.value = ""; }} />
  </header>

  {#if uploading.length}
    <div class="processing">
      <span class="spinner"></span>
      Procesando {uploading.join(", ")}… (extrayendo texto y capítulos)
    </div>
  {/if}

  {#if !loading && !books.length}
    <button class="empty" onclick={() => fileInput.click()}>
      <Icon name="upload" size={36} />
      <strong>Arrastra aquí un libro EPUB o PDF</strong>
      <span class="muted">o haz clic para elegirlo. Todo se procesa en tu equipo: solo el texto que se lee se envía al servicio de voz.</span>
    </button>
  {:else}
    <div class="grid">
      {#each books as b (b.id)}
        <article class="card">
          <button class="cover" onclick={() => onopen(b.id)} aria-label={`Abrir ${b.title}`}>
            {#if b.cover}
              <img src={api.coverUrl(b.id)} alt="" loading="lazy" />
            {:else}
              <div class="placeholder"><span>{b.title}</span></div>
            {/if}
            <span class="badge">{b.format.toUpperCase()}</span>
          </button>
          <div class="meta">
            <button class="title" onclick={() => onopen(b.id)} title={b.title}>{b.title}</button>
            <div class="muted small author">{b.author || "Autor desconocido"}</div>
            <div class="bar" title={`${b.pct}% escuchado`}><span style:width={`${b.pct}%`}></span></div>
            <div class="row">
              <span class="muted small">{b.pct > 0 ? `${Math.round(b.pct)}%` : "Sin empezar"} · {b.chapters} cap.</span>
              <button class="icon-btn del" title="Eliminar de la biblioteca" onclick={() => (confirmDelete = b)}><Icon name="trash" size={16} /></button>
            </div>
          </div>
        </article>
      {/each}
    </div>
  {/if}

  {#if dragging}
    <div class="drop"><div><Icon name="upload" size={40} /><p>Suelta para añadir a la biblioteca</p></div></div>
  {/if}
</div>

{#if confirmDelete}
  <div class="modal-bg" role="presentation" onclick={() => (confirmDelete = null)}>
    <div class="confirm" role="dialog" aria-modal="true" tabindex="-1" onclick={(e) => e.stopPropagation()} onkeydown={(e) => e.key === "Escape" && (confirmDelete = null)}>
      <h3>¿Eliminar «{confirmDelete.title}»?</h3>
      <p class="muted">Se borran el libro procesado y su progreso. El archivo original en tu equipo no se toca.</p>
      <div class="row end">
        <button class="btn ghost" onclick={() => (confirmDelete = null)}>Cancelar</button>
        <button class="btn primary" onclick={() => remove(confirmDelete!)}>Eliminar</button>
      </div>
    </div>
  </div>
{/if}

{#if showSettings}
  <SettingsDialog onclose={() => (showSettings = false)} />
{/if}

<style>
  .page { height: 100%; padding: 28px clamp(16px, 4vw, 48px) 48px; }
  header { display: flex; align-items: center; justify-content: space-between; gap: 16px; margin-bottom: 28px; flex-wrap: wrap; }
  .brand { display: flex; align-items: center; gap: 12px; }
  .logo { display: grid; place-items: center; width: 42px; height: 42px; border-radius: 12px; background: var(--accent); color: var(--accent-contrast); }
  h1 { font-size: 22px; margin: 0; letter-spacing: -0.01em; }
  header p { margin: 0; }
  .actions { display: flex; gap: 8px; align-items: center; }
  .processing { display: flex; align-items: center; gap: 10px; padding: 12px 14px; background: var(--surface); border: 1px solid var(--border); border-radius: var(--radius); margin-bottom: 20px; }
  .spinner { width: 16px; height: 16px; border: 2px solid var(--surface-3); border-top-color: var(--accent); border-radius: 50%; animation: spin 0.8s linear infinite; }
  @keyframes spin { to { transform: rotate(360deg); } }
  .empty {
    display: grid; justify-items: center; gap: 10px; text-align: center; width: 100%;
    padding: 72px 24px; border: 2px dashed var(--border); border-radius: 16px; color: var(--text-2); background: var(--surface);
  }
  .empty strong { color: var(--text); font-size: 16px; }
  .empty span { max-width: 460px; }
  .grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(170px, 1fr)); gap: 24px 20px; }
  .card { display: grid; gap: 10px; }
  .cover { position: relative; aspect-ratio: 2 / 3; border-radius: 8px; overflow: hidden; background: var(--surface-2); box-shadow: var(--shadow); transition: transform 0.15s; }
  .cover:hover { transform: translateY(-2px); }
  .cover img { width: 100%; height: 100%; object-fit: cover; display: block; }
  .placeholder { height: 100%; display: grid; place-items: center; padding: 16px; background: linear-gradient(150deg, var(--accent), var(--accent-strong)); color: var(--accent-contrast); font-family: var(--reader-font); font-size: 17px; text-align: center; }
  .badge { position: absolute; top: 8px; left: 8px; font-size: 10px; font-weight: 700; padding: 2px 6px; border-radius: 4px; background: rgba(0, 0, 0, 0.55); color: #fff; letter-spacing: 0.05em; }
  .meta { display: grid; gap: 4px; min-width: 0; }
  .title { font-weight: 600; text-align: left; overflow: hidden; display: -webkit-box; -webkit-line-clamp: 2; line-clamp: 2; -webkit-box-orient: vertical; }
  .author { white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
  .bar { height: 4px; border-radius: 2px; background: var(--surface-3); overflow: hidden; margin-top: 4px; }
  .bar span { display: block; height: 100%; background: var(--accent); }
  .row { display: flex; align-items: center; justify-content: space-between; gap: 8px; }
  .row.end { justify-content: flex-end; }
  .del { width: 28px; height: 28px; opacity: 0.6; }
  .del:hover { opacity: 1; color: var(--danger); }
  .drop { position: fixed; inset: 0; background: color-mix(in srgb, var(--accent) 18%, transparent); backdrop-filter: blur(2px); display: grid; place-items: center; z-index: 50; pointer-events: none; }
  .drop > div { background: var(--surface); padding: 32px 48px; border-radius: 16px; text-align: center; box-shadow: var(--shadow-lg); color: var(--accent); }
  .drop p { color: var(--text); font-weight: 600; margin: 8px 0 0; }
  .modal-bg { position: fixed; inset: 0; background: rgba(0, 0, 0, 0.4); display: grid; place-items: center; z-index: 60; padding: 16px; }
  .confirm { background: var(--surface); border-radius: 14px; padding: 22px; width: min(420px, 100%); box-shadow: var(--shadow-lg); }
  .confirm h3 { margin: 0 0 8px; }
</style>

<script lang="ts">
  import type { Chapter } from "../lib/api";
  import Icon from "./Icon.svelte";

  let { chapters, viewId, playingId, passed, onselect, onrename, ontoggle, onexport }: {
    chapters: Chapter[]; viewId: string | null; playingId: string | null; passed: Set<string>;
    onselect: (id: string) => void; onrename: (id: string, title: string) => void; ontoggle: (id: string) => void;
    onexport: (id: string) => void;
  } = $props();

  let menuFor: string | null = $state(null);
  let editing: string | null = $state(null);
  let draft = $state("");

  function startEdit(c: Chapter) {
    menuFor = null;
    editing = c.id;
    draft = c.title;
  }
  function commit() {
    if (editing && draft.trim()) onrename(editing, draft.trim());
    editing = null;
  }
  function focusSelect(el: HTMLInputElement) {
    el.focus();
    el.select();
  }
</script>

<nav class="scroll" aria-label="Capítulos">
  {#each chapters as c (c.id)}
    <div class="item" class:view={c.id === viewId} class:skipped={c.skipped} style:padding-left={`${8 + (c.level - 1) * 14}px`}>
      {#if editing === c.id}
        <input class="input" bind:value={draft} use:focusSelect onblur={commit}
          onkeydown={(e) => { if (e.key === "Enter") commit(); if (e.key === "Escape") editing = null; }} />
      {:else}
        <button class="title" onclick={() => onselect(c.id)} ondblclick={() => startEdit(c)} title={c.title}>
          <span class="state">
            {#if c.id === playingId}<Icon name="voice" size={14} />
            {:else if passed.has(c.id)}<Icon name="check" size={14} />{/if}
          </span>
          <span class="t">{c.title}</span>
        </button>
        <button class="icon-btn more" aria-label="Opciones del capítulo" onclick={() => (menuFor = menuFor === c.id ? null : c.id)}><Icon name="more" size={16} /></button>
        {#if menuFor === c.id}
          <!-- svelte-ignore a11y_no_static_element_interactions -->
          <div class="menu" onmouseleave={() => (menuFor = null)}>
            <button onclick={() => startEdit(c)}>Renombrar</button>
            <button onclick={() => { menuFor = null; ontoggle(c.id); }}>{c.skipped ? "Incluir en la lectura" : "Omitir capítulo"}</button>
            <button onclick={() => { menuFor = null; onexport(c.id); }}>Descargar este capítulo</button>
          </div>
        {/if}
      {/if}
    </div>
  {/each}
</nav>

<style>
  nav { height: 100%; padding: 10px 8px 24px; }
  .item { position: relative; display: flex; align-items: center; border-radius: 8px; margin-bottom: 1px; }
  .item:hover { background: var(--surface-2); }
  .item.view { background: var(--surface-3); }
  .title { flex: 1; min-width: 0; display: flex; align-items: center; gap: 6px; text-align: left; padding: 7px 4px; }
  .state { width: 14px; flex: none; color: var(--accent); display: inline-grid; }
  .t { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .skipped .t { color: var(--text-3); text-decoration: line-through; }
  .more { width: 28px; height: 28px; opacity: 0; flex: none; }
  .item:hover .more, .more:focus-visible { opacity: 1; }
  .menu { position: absolute; right: 4px; top: 32px; z-index: 30; background: var(--surface); border: 1px solid var(--border); border-radius: 10px; box-shadow: var(--shadow-lg); padding: 4px; min-width: 200px; }
  .menu button { display: block; width: 100%; text-align: left; padding: 8px 10px; border-radius: 6px; }
  .menu button:hover { background: var(--surface-2); }
  .input { height: 30px; margin: 2px 0; }
</style>

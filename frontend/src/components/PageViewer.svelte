<script lang="ts">
  import { api, type Book } from "../lib/api";
  import Icon from "./Icon.svelte";

  let { book, page: initialPage, bbox = null, onclose }:
    { book: Book; page: number; bbox?: number[] | null; onclose: () => void } = $props();

  let page = $state(0);
  let highlight: number[] | null = $state(null);
  let loaded = $state(false);
  let wrap: HTMLDivElement;

  $effect.pre(() => {
    page = initialPage;
    highlight = bbox;
  });

  const size = $derived(book.page_sizes[page] ?? [595, 842]);

  function go(delta: number) {
    const p = page + delta;
    if (p < 0 || p >= book.page_count) return;
    page = p;
    highlight = null;
    loaded = false;
  }

  $effect(() => {
    if (loaded && highlight && wrap) {
      const el = wrap.querySelector(".hl") as HTMLElement | null;
      el?.scrollIntoView({ block: "center" });
    }
  });
</script>

<svelte:window onkeydown={(e) => {
  if (e.key === "Escape") onclose();
  else if (e.key === "ArrowRight" || e.key === "PageDown") { e.preventDefault(); go(1); }
  else if (e.key === "ArrowLeft" || e.key === "PageUp") { e.preventDefault(); go(-1); }
}} />

<div class="bg" role="presentation" onclick={onclose}>
  <div class="viewer" role="dialog" aria-modal="true" aria-label="Página original" tabindex="-1" onclick={(e) => e.stopPropagation()} onkeydown={() => {}}>
    <header>
      <button class="icon-btn" onclick={() => go(-1)} disabled={page <= 0} aria-label="Página anterior"><Icon name="back" /></button>
      <span>Página {page + 1} de {book.page_count}</span>
      <button class="icon-btn" onclick={() => go(1)} disabled={page >= book.page_count - 1} aria-label="Página siguiente" style="transform: scaleX(-1)"><Icon name="back" /></button>
      <span class="spacer"></span>
      <button class="icon-btn" onclick={onclose} aria-label="Cerrar"><Icon name="close" /></button>
    </header>
    <div class="scroll canvas" bind:this={wrap}>
      <div class="page" style:aspect-ratio={`${size[0]} / ${size[1]}`}>
        {#key page}
          <img src={api.pageUrl(book.id, page, 2)} alt={`Página ${page + 1}`} onload={() => (loaded = true)} />
        {/key}
        {#if highlight}
          <div class="hl" style:left={`${(highlight[0] / size[0]) * 100}%`} style:top={`${(highlight[1] / size[1]) * 100}%`}
            style:width={`${((highlight[2] - highlight[0]) / size[0]) * 100}%`} style:height={`${((highlight[3] - highlight[1]) / size[1]) * 100}%`}></div>
        {/if}
      </div>
    </div>
  </div>
</div>

<style>
  .bg { position: fixed; inset: 0; background: rgba(0, 0, 0, 0.6); display: grid; place-items: center; z-index: 70; padding: 16px; }
  .viewer { background: var(--surface); border-radius: 14px; width: min(900px, 100%); height: min(94vh, 1200px); display: flex; flex-direction: column; overflow: hidden; box-shadow: var(--shadow-lg); outline: none; }
  header { display: flex; align-items: center; gap: 6px; padding: 8px 10px; border-bottom: 1px solid var(--border); }
  .spacer { flex: 1; }
  .canvas { flex: 1; background: var(--surface-2); padding: 20px; }
  .page { position: relative; width: 100%; max-width: 760px; margin: 0 auto; background: #fff; box-shadow: var(--shadow); }
  .page img { width: 100%; height: 100%; display: block; }
  .hl { position: absolute; background: rgba(250, 204, 21, 0.28); outline: 2px solid rgba(234, 179, 8, 0.85); border-radius: 3px; margin: -3px; padding: 3px; box-sizing: content-box; }
</style>

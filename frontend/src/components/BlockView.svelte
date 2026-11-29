<script lang="ts">
  import { api, type Block } from "../lib/api";
  import Icon from "./Icon.svelte";

  let {
    block, bookId, active, current, playable, wordRange, sentenceIdx, highlightWords, hasPages,
    onplay, ontoggle, onpage, onimage, onlink,
  }: {
    block: Block; bookId: string; active: boolean; current: boolean; playable: boolean;
    wordRange: { s: number; e: number } | null; sentenceIdx: number; highlightWords: boolean; hasPages: boolean;
    onplay: (charOffset: number) => void; ontoggle: () => void; onpage: () => void; onimage: (src: string, alt: string) => void;
    onlink: (blockId: string) => void;
  } = $props();

  let menuOpen = $state(false);

  type Seg = { text: string; start: number; cls: string };

  const segments: Seg[] = $derived.by(() => {
    const t = block.text;
    if (!active) return [{ text: t, start: 0, cls: "" }];
    const out: Seg[] = [];
    let pos = 0;
    block.sentences.forEach((s, i) => {
      if (s.start > pos) out.push({ text: t.slice(pos, s.start), start: pos, cls: "" });
      const isCur = i === sentenceIdx;
      if (isCur && highlightWords && wordRange && wordRange.s >= s.start && wordRange.e <= s.end && wordRange.e > wordRange.s) {
        if (wordRange.s > s.start) out.push({ text: t.slice(s.start, wordRange.s), start: s.start, cls: "sent" });
        out.push({ text: t.slice(wordRange.s, wordRange.e), start: wordRange.s, cls: "sent word" });
        if (s.end > wordRange.e) out.push({ text: t.slice(wordRange.e, s.end), start: wordRange.e, cls: "sent" });
      } else {
        out.push({ text: t.slice(s.start, s.end), start: s.start, cls: isCur ? "sent" : "" });
      }
      pos = s.end;
    });
    if (pos < t.length) out.push({ text: t.slice(pos), start: pos, cls: "" });
    return out;
  });

  function charAt(e: MouseEvent): number {
    const d = document as Document & {
      caretPositionFromPoint?: (x: number, y: number) => { offsetNode: Node; offset: number } | null;
      caretRangeFromPoint?: (x: number, y: number) => Range | null;
    };
    let node: Node | null = null;
    let off = 0;
    if (d.caretPositionFromPoint) {
      const p = d.caretPositionFromPoint(e.clientX, e.clientY);
      node = p?.offsetNode ?? null;
      off = p?.offset ?? 0;
    } else if (d.caretRangeFromPoint) {
      const r = d.caretRangeFromPoint(e.clientX, e.clientY);
      node = r?.startContainer ?? null;
      off = r?.startOffset ?? 0;
    }
    const span = (node?.nodeType === 3 ? node.parentElement : (node as HTMLElement | null))?.closest("[data-start]") as HTMLElement | null;
    if (!span) return 0;
    return Number(span.dataset.start) + off;
  }

  function click(e: MouseEvent) {
    if (!playable) return;
    const sel = window.getSelection();
    if (sel && !sel.isCollapsed) return; // el usuario está seleccionando texto
    const c = charAt(e);
    const s = block.sentences.find((x) => x.start <= c && c < x.end);
    onplay(s ? s.start : 0);
  }
</script>

{#if block.link && block.type !== "image"}
  <div class="toc" data-block={block.id}>
    <button class="toc-link" onclick={() => onlink(block.link!)} title="Ir a este capítulo">
      <span>{block.text.replace(/\s*(_{3,}|\.{4,}|…{2,}|(\s\.){3,}|-{4,})\s*\d{1,4}\s*$/, "")}</span>
      <Icon name="next" size={14} />
    </button>
  </div>
{:else if block.type === "image"}
  <figure class="img" data-block={block.id}>
    <button onclick={() => onimage(api.imageUrl(bookId, block.image!), block.text)} aria-label="Ampliar ilustración">
      <img src={api.imageUrl(bookId, block.image!)} alt={block.text || "Ilustración"} loading="lazy" />
    </button>
    {#if hasPages && block.source.page != null}
      <button class="pagelink small" onclick={onpage}><Icon name="page" size={14} /> Ver en la página {block.source.page + 1}</button>
    {/if}
  </figure>
{:else}
  <div class="block {block.type}" class:active={current} class:skipped={block.skipped} class:playable data-block={block.id}>
    <!-- svelte-ignore a11y_click_events_have_key_events -->
    <!-- svelte-ignore a11y_no_static_element_interactions -->
    <div class="text" onclick={click}>
      {#each segments as seg}<span data-start={seg.start} class={seg.cls}>{seg.text}</span>{/each}
    </div>
    <div class="tools" class:open={menuOpen}>
      <button class="icon-btn" aria-label="Opciones del párrafo" onclick={() => (menuOpen = !menuOpen)}><Icon name="more" size={18} /></button>
      {#if menuOpen}
        <!-- svelte-ignore a11y_no_static_element_interactions -->
        <div class="menu" onmouseleave={() => (menuOpen = false)}>
          {#if playable}
            <button onclick={() => { menuOpen = false; onplay(0); }}><Icon name="play" size={16} /> Leer desde aquí</button>
          {/if}
          <button onclick={() => { menuOpen = false; ontoggle(); }}>
            <Icon name={block.skipped ? "eye" : "eyeOff"} size={16} /> {block.skipped ? "Incluir en la lectura" : "No leer este párrafo"}
          </button>
          {#if hasPages && block.source.page != null}
            <button onclick={() => { menuOpen = false; onpage(); }}><Icon name="page" size={16} /> Ver en la página original</button>
          {/if}
        </div>
      {/if}
    </div>
  </div>
{/if}

<style>
  .block { position: relative; margin: 0 -14px; padding: 2px 14px; border-radius: 8px; transition: background 0.2s; }
  .block.active { background: var(--hl-block); }
  .text { white-space: normal; }
  .playable .text { cursor: pointer; }
  .paragraph .text { text-indent: 1.4em; margin: 0 0 0.55em; text-align: justify; hyphens: auto; }
  .heading .text { font-weight: 700; font-size: 1.25em; line-height: 1.3; margin: 1.4em 0 0.7em; text-align: left; text-indent: 0; }
  .caption .text { font-style: italic; font-size: 0.88em; color: var(--text-2); text-align: center; margin: -0.4em 0 1em; }
  .toc { margin: 0 0 0.25em; }
  .toc-link { display: flex; align-items: center; justify-content: space-between; gap: 12px; width: 100%; text-align: left;
    padding: 6px 10px; margin: 0 -10px; border-radius: 8px; color: var(--accent); font-family: var(--ui-font); font-size: 0.82em; font-weight: 600; letter-spacing: 0.01em; }
  .toc-link:hover { background: var(--hl-sentence); }
  .skipped .text { color: var(--text-3); text-decoration: line-through; text-decoration-color: color-mix(in srgb, var(--text-3) 50%, transparent); }
  .sent { background: var(--hl-sentence); border-radius: 3px; box-decoration-break: clone; -webkit-box-decoration-break: clone; }
  .word { background: var(--hl-word); }
  .tools { position: absolute; right: -40px; top: 0; opacity: 0; transition: opacity 0.15s; }
  .block:hover .tools, .tools.open, .tools:focus-within { opacity: 1; }
  .menu { position: absolute; right: 0; top: 34px; z-index: 20; background: var(--surface); border: 1px solid var(--border); border-radius: 10px; box-shadow: var(--shadow-lg); padding: 4px; min-width: 230px; font-family: var(--ui-font); font-size: 14px; }
  .menu button { display: flex; align-items: center; gap: 10px; width: 100%; padding: 8px 10px; border-radius: 6px; text-align: left; }
  .menu button:hover { background: var(--surface-2); }
  .img { margin: 1.2em 0; text-align: center; }
  .img > button:first-child { display: block; margin: 0 auto; max-width: 100%; }
  .img img { max-width: 100%; max-height: 70vh; border-radius: 6px; box-shadow: var(--shadow); display: block; margin: 0 auto; }
  .pagelink { display: inline-flex; align-items: center; gap: 6px; margin-top: 8px; color: var(--text-3); font-family: var(--ui-font); }
  .pagelink:hover { color: var(--accent); }
  @media (max-width: 900px) { .tools { right: 0; top: -30px; } }
</style>

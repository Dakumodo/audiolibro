<script lang="ts">
  import type { Snippet } from "svelte";
  import { onMount } from "svelte";
  import Icon from "./Icon.svelte";

  let { title, onclose, width = 560, children, footer }:
    { title: string; onclose: () => void; width?: number; children: Snippet; footer?: Snippet } = $props();

  let dialog: HTMLDivElement;
  onMount(() => dialog?.focus());
</script>

<div class="bg" role="presentation" onclick={onclose}>
  <div
    class="modal"
    style:width={`min(${width}px, 100%)`}
    role="dialog"
    aria-modal="true"
    aria-label={title}
    tabindex="-1"
    bind:this={dialog}
    onclick={(e) => e.stopPropagation()}
    onkeydown={(e) => { if (e.key === "Escape") { e.stopPropagation(); onclose(); } }}
  >
    <header>
      <h2>{title}</h2>
      <button class="icon-btn" onclick={onclose} aria-label="Cerrar"><Icon name="close" /></button>
    </header>
    <div class="body scroll">{@render children()}</div>
    {#if footer}<footer>{@render footer()}</footer>{/if}
  </div>
</div>

<style>
  .bg { position: fixed; inset: 0; background: rgba(0, 0, 0, 0.42); display: grid; place-items: center; z-index: 60; padding: 16px; animation: fade 0.12s; }
  .modal { background: var(--surface); border-radius: 14px; box-shadow: var(--shadow-lg); display: flex; flex-direction: column; max-height: min(86vh, 900px); outline: none; }
  header { display: flex; align-items: center; justify-content: space-between; padding: 14px 14px 10px 20px; border-bottom: 1px solid var(--border); }
  h2 { font-size: 16px; margin: 0; }
  .body { padding: 18px 20px; flex: 1; min-height: 0; }
  footer { display: flex; justify-content: flex-end; gap: 8px; padding: 12px 20px; border-top: 1px solid var(--border); }
  @keyframes fade { from { opacity: 0; } }
</style>

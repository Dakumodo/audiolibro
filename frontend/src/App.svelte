<script lang="ts">
  import { onMount } from "svelte";
  import Library from "./components/Library.svelte";
  import Reader from "./components/Reader.svelte";
  import { settings, toasts } from "./lib/settings.svelte";

  let openBookId: string | null = $state(null);
  let ready = $state(false);

  onMount(async () => {
    await settings.load();
    const fromHash = location.hash.match(/^#\/libro\/(\w+)/);
    if (fromHash) openBookId = fromHash[1];
    ready = true;
  });

  function open(id: string) {
    openBookId = id;
    history.pushState(null, "", `#/libro/${id}`);
  }
  function close() {
    openBookId = null;
    history.pushState(null, "", "#/");
  }
</script>

<svelte:window
  onpopstate={() => {
    const m = location.hash.match(/^#\/libro\/(\w+)/);
    openBookId = m ? m[1] : null;
  }}
/>

{#if ready}
  {#if openBookId}
    {#key openBookId}
      <Reader bookId={openBookId} onclose={close} />
    {/key}
  {:else}
    <Library onopen={open} />
  {/if}
{/if}

<div class="toasts" aria-live="polite">
  {#each toasts.items as t (t.id)}
    <button class="toast" class:error={t.kind === "error"} onclick={() => toasts.dismiss(t.id)}>{t.text}</button>
  {/each}
</div>

<style>
  .toasts {
    position: fixed;
    left: 50%;
    bottom: 96px;
    transform: translateX(-50%);
    display: grid;
    gap: 8px;
    z-index: 100;
    width: min(520px, calc(100vw - 32px));
  }
  .toast {
    background: var(--text);
    color: var(--bg);
    padding: 10px 14px;
    border-radius: 10px;
    box-shadow: var(--shadow-lg);
    text-align: left;
    animation: up 0.18s ease-out;
  }
  .toast.error { background: var(--danger); color: #fff; }
  @keyframes up { from { transform: translateY(8px); opacity: 0; } }
</style>

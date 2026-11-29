<script lang="ts">
  import { settings } from "../lib/settings.svelte";
  import type { Settings } from "../lib/api";
  import Modal from "./Modal.svelte";

  let { onclose }: { onclose: () => void } = $props();
  const s = $derived(settings.value);
  const themes: { id: Settings["theme"]; label: string }[] = [
    { id: "auto", label: "Automático" },
    { id: "light", label: "Claro" },
    { id: "sepia", label: "Sepia" },
    { id: "dark", label: "Oscuro" },
  ];
</script>

<Modal title="Ajustes" {onclose} width={480}>
  <div class="grid">
    <div class="field">
      <span>Tema</span>
      <div class="seg">
        {#each themes as t}
          <button class:on={s.theme === t.id} onclick={() => settings.update({ theme: t.id })}>{t.label}</button>
        {/each}
      </div>
    </div>

    <label class="field">
      <span>Tamaño del texto · {s.fontSize}px</span>
      <input type="range" min="14" max="30" step="1" value={s.fontSize}
        oninput={(e) => settings.update({ fontSize: +e.currentTarget.value })} />
    </label>

    <label class="check">
      <input type="checkbox" checked={s.autoScroll} onchange={(e) => settings.update({ autoScroll: e.currentTarget.checked })} />
      <div><strong>Seguir la lectura</strong><p class="muted small">Desplaza el texto automáticamente hasta el párrafo que suena.</p></div>
    </label>

    <label class="check">
      <input type="checkbox" checked={s.highlightWords} onchange={(e) => settings.update({ highlightWords: e.currentTarget.checked })} />
      <div><strong>Resaltar palabra a palabra</strong><p class="muted small">Si se desactiva, se resalta solo la frase actual.</p></div>
    </label>

    <label class="check">
      <input type="checkbox" checked={s.readCaptions} onchange={(e) => settings.update({ readCaptions: e.currentTarget.checked })} />
      <div><strong>Leer pies de ilustración</strong><p class="muted small">Lee en voz alta los textos que acompañan a las imágenes. Se aplica al volver a abrir el libro.</p></div>
    </label>

    <label class="field">
      <span>Carpeta de exportación</span>
      <input class="input" value={s.exportDir} onchange={(e) => settings.update({ exportDir: e.currentTarget.value })} />
      <p class="muted small">Ahí se guardan los MP3, M4B y ZIP. Cada libro se guarda en su propia subcarpeta.</p>
    </label>
  </div>
</Modal>

<style>
  .grid { display: grid; gap: 20px; }
  .seg { display: grid; grid-template-columns: repeat(4, 1fr); background: var(--surface-2); border-radius: 9px; padding: 3px; gap: 3px; }
  .seg button { height: 32px; border-radius: 7px; font-weight: 500; color: var(--text-2); }
  .seg button.on { background: var(--surface); color: var(--text); box-shadow: var(--shadow); }
  .check { display: flex; gap: 12px; align-items: flex-start; cursor: pointer; }
  .check input { margin-top: 3px; flex: none; }
  .check p { margin: 2px 0 0; }
  p { margin: 0; }
</style>

<script lang="ts">
  import { onDestroy, onMount } from "svelte";
  import { api, type Voice, type VoiceSettings } from "../lib/api";
  import Icon from "./Icon.svelte";
  import Modal from "./Modal.svelte";

  let { current, language, onsave, onclose }:
    { current: VoiceSettings; language: string; onsave: (v: VoiceSettings) => void; onclose: () => void } = $props();

  let voices: Voice[] = $state([]);
  let error = $state("");
  let loading = $state(true);
  let lang = $state("");
  let query = $state("");
  let gender = $state("");
  let selected = $state("");
  let rate = $state(0);
  let pitch = $state(0);
  let previewing = $state("");
  const audio = new Audio();

  onMount(async () => {
    selected = current.voice;
    rate = current.rate;
    pitch = current.pitch;
    lang = language || current.voice.split("-")[0] || "es";
    try {
      voices = await api.voices();
    } catch (e) {
      error = (e as Error).message;
    } finally {
      loading = false;
    }
  });
  onDestroy(() => audio.pause());

  const languages = $derived.by(() => {
    const names = new Map<string, string>();
    let dn: Intl.DisplayNames | null = null;
    try { dn = new Intl.DisplayNames(["es"], { type: "language" }); } catch { /* sin soporte */ }
    for (const v of voices) {
      if (names.has(v.language)) continue;
      const n = dn?.of(v.language) ?? v.localeName.replace(/\s*\(.*\)/, "");
      names.set(v.language, n.charAt(0).toUpperCase() + n.slice(1));
    }
    return [...names.entries()].sort((a, b) => a[1].localeCompare(b[1]));
  });

  const filtered = $derived.by(() => {
    const q = query.trim().toLowerCase();
    return voices.filter((v) =>
      (!lang || v.language === lang || (v.multilingual && lang !== "")) &&
      (!gender || v.gender === gender) &&
      (!q || `${v.name} ${v.localeName} ${v.id}`.toLowerCase().includes(q)));
  });

  const sorted = $derived(
    [...filtered].sort((a, b) => Number(b.id === current.voice) - Number(a.id === current.voice) || Number(b.language === lang) - Number(a.language === lang) || a.locale.localeCompare(b.locale) || a.name.localeCompare(b.name))
  );

  async function preview(v: Voice) {
    if (previewing === v.id) {
      audio.pause();
      previewing = "";
      return;
    }
    previewing = v.id;
    try {
      const r = await api.preview({ voice: v.id, rate, pitch });
      if (previewing !== v.id) return;
      audio.src = r.audio;
      audio.onended = () => (previewing = "");
      await audio.play();
    } catch (e) {
      previewing = "";
      error = (e as Error).message;
    }
  }
</script>

<Modal title="Voz de lectura" {onclose} width={640}>
  <div class="controls">
    <select class="input" bind:value={lang}>
      <option value="">Todos los idiomas</option>
      {#each languages as [code, name]}<option value={code}>{name}</option>{/each}
    </select>
    <select class="input" bind:value={gender}>
      <option value="">Cualquier voz</option>
      <option value="Female">Femenina</option>
      <option value="Male">Masculina</option>
    </select>
    <input class="input" placeholder="Buscar…" bind:value={query} />
  </div>

  {#if error}<p class="error">{error}</p>{/if}

  <div class="list scroll">
    {#if loading}
      <p class="muted">Cargando voces…</p>
    {:else if !sorted.length}
      <p class="muted">No hay voces con esos filtros.</p>
    {/if}
    {#each sorted as v (v.id)}
      <div class="voice" class:sel={selected === v.id}>
        <label>
          <input type="radio" name="voice" value={v.id} bind:group={selected} />
          <div>
            <strong>{v.name}</strong>
            {#if v.multilingual}<span class="tag">Multilingüe</span>{/if}
            <div class="muted small">{v.localeName} · {v.gender === "Female" ? "Femenina" : "Masculina"}{v.personalities.length ? ` · ${v.personalities.join(", ")}` : ""}</div>
          </div>
        </label>
        <button class="icon-btn" title="Escuchar muestra" onclick={() => preview(v)}>
          <Icon name={previewing === v.id ? "pause" : "play"} size={18} />
        </button>
      </div>
    {/each}
  </div>

  <div class="sliders">
    <label class="field">
      <span>Velocidad de la voz · {rate > 0 ? "+" : ""}{rate}%</span>
      <input type="range" min="-50" max="100" step="5" bind:value={rate} />
    </label>
    <label class="field">
      <span>Tono · {pitch > 0 ? "+" : ""}{pitch} Hz</span>
      <input type="range" min="-30" max="30" step="2" bind:value={pitch} />
    </label>
  </div>
  <p class="muted small">La velocidad de la voz cambia cómo se genera el audio. Para acelerar sin volver a generar nada, usa la velocidad del reproductor (1×, 1.25×…).</p>

  {#snippet footer()}
    <button class="btn ghost" onclick={onclose}>Cancelar</button>
    <button class="btn primary" disabled={!selected} onclick={() => onsave({ voice: selected, rate, pitch })}>Usar esta voz</button>
  {/snippet}
</Modal>

<style>
  .controls { display: grid; grid-template-columns: 1.3fr 1fr 1.2fr; gap: 8px; margin-bottom: 12px; }
  .list { max-height: 340px; border: 1px solid var(--border); border-radius: var(--radius); }
  .voice { display: flex; align-items: center; justify-content: space-between; padding: 8px 8px 8px 12px; border-bottom: 1px solid var(--border); }
  .voice:last-child { border-bottom: 0; }
  .voice.sel { background: var(--hl-sentence); }
  .voice label { display: flex; gap: 12px; align-items: center; cursor: pointer; flex: 1; min-width: 0; }
  .tag { font-size: 10px; font-weight: 600; padding: 1px 6px; border-radius: 10px; background: var(--surface-3); color: var(--text-2); margin-left: 6px; vertical-align: 1px; }
  .sliders { display: grid; grid-template-columns: 1fr 1fr; gap: 16px; margin: 18px 0 8px; }
  .error { color: var(--danger); }
  p { margin: 8px 0 0; }
  @media (max-width: 560px) { .controls, .sliders { grid-template-columns: 1fr; } }
</style>

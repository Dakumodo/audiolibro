<script lang="ts">
  import type { Player } from "../lib/player.svelte";
  import { settings } from "../lib/settings.svelte";
  import Icon from "./Icon.svelte";

  let { player, chapterTitle, voiceName, onvoice }:
    { player: Player; chapterTitle: string; voiceName: string; onvoice: () => void } = $props();

  const rates = [0.75, 0.9, 1, 1.1, 1.25, 1.5, 1.75, 2, 2.5, 3];
  let sleepMenu = $state(false);
  let now = $state(Date.now());

  $effect(() => {
    if (!player.sleepAt) return;
    const t = setInterval(() => (now = Date.now()), 1000);
    return () => clearInterval(t);
  });

  // progreso dentro del capítulo actual: párrafo i de n, más la fracción del párrafo
  const chapterProgress = $derived.by(() => {
    const ch = player.currentChapterId;
    if (!ch) return { pos: 0, n: 0, frac: 0, start: 0 };
    const ids = player.queue;
    let start = -1, n = 0;
    for (let k = 0; k < ids.length; k++) {
      if (player.chapterOf(ids[k]) === ch) { if (start < 0) start = k; n++; }
      else if (start >= 0) break;
    }
    const pos = player.index - start;
    const within = player.duration ? Math.min(1, player.time / player.duration) : 0;
    return { pos, n, start, frac: n ? (pos + within) / n : 0 };
  });

  function seekBar(e: MouseEvent) {
    const el = e.currentTarget as HTMLElement;
    const r = el.getBoundingClientRect();
    const f = (e.clientX - r.left) / r.width;
    const { start, n } = chapterProgress;
    if (!n) return;
    const target = player.queue[start + Math.min(n - 1, Math.floor(f * n))];
    if (target) void player.playFrom(target);
  }

  function setRate(r: number) {
    player.setRate(r);
    settings.update({ playbackRate: r });
  }

  const sleepLabel = $derived.by(() => {
    if (player.sleepEndOfChapter) return "fin del cap.";
    if (!player.sleepAt) return "";
    const s = Math.max(0, Math.round((player.sleepAt - now) / 1000));
    return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;
  });
</script>

<div class="player">
  {#if player.error}
    <div class="error">
      <span>{player.error}</span>
      <button class="btn small" onclick={() => player.play()}>Reintentar</button>
    </div>
  {/if}
  <!-- svelte-ignore a11y_click_events_have_key_events -->
  <div class="progress" role="slider" tabindex="-1" aria-label="Progreso del capítulo" aria-valuenow={Math.round(chapterProgress.frac * 100)} onclick={seekBar}>
    <span style:width={`${chapterProgress.frac * 100}%`}></span>
  </div>
  <div class="row">
    <div class="info">
      <div class="ch" title={chapterTitle}>{chapterTitle || "—"}</div>
      <div class="muted small">
        {#if player.finished}Fin del libro
        {:else if chapterProgress.n}Párrafo {chapterProgress.pos + 1} de {chapterProgress.n}{/if}
      </div>
    </div>

    <div class="controls">
      <button class="icon-btn hide-sm" title="Capítulo anterior (Shift+←)" onclick={() => player.prevChapter()}><Icon name="chapterPrev" /></button>
      <button class="icon-btn hide-sm" title="Retroceder 10 s" onclick={() => player.seekBy(-10)}><Icon name="back10" /></button>
      <button class="icon-btn" title="Párrafo anterior (←)" onclick={() => player.prev()}><Icon name="prev" /></button>
      <button class="play" title={player.playing ? "Pausa (espacio)" : "Reproducir (espacio)"} onclick={() => player.toggle()} disabled={!player.queue.length}>
        {#if player.loading}<span class="spin"></span>
        {:else}<Icon name={player.playing ? "pause" : "play"} size={26} />{/if}
      </button>
      <button class="icon-btn" title="Párrafo siguiente (→)" onclick={() => player.next()}><Icon name="next" /></button>
      <button class="icon-btn hide-sm" title="Avanzar 10 s" onclick={() => player.seekBy(10)}><Icon name="fwd10" /></button>
      <button class="icon-btn hide-sm" title="Capítulo siguiente (Shift+→)" onclick={() => player.nextChapter()}><Icon name="chapterNext" /></button>
    </div>

    <div class="extras">
      <select class="rate" title="Velocidad de reproducción" value={player.rate} onchange={(e) => setRate(+e.currentTarget.value)}>
        {#each rates as r}<option value={r}>{r}×</option>{/each}
      </select>
      <div class="sleep">
        <button class="icon-btn" class:active={!!sleepLabel} title="Temporizador de apagado" onclick={() => (sleepMenu = !sleepMenu)}>
          <Icon name="timer" />
        </button>
        {#if sleepLabel}<span class="small sl">{sleepLabel}</span>{/if}
        {#if sleepMenu}
          <!-- svelte-ignore a11y_no_static_element_interactions -->
          <div class="menu" onmouseleave={() => (sleepMenu = false)}>
            {#each [15, 30, 45, 60, 90] as m}
              <button onclick={() => { player.setSleep(m); sleepMenu = false; }}>{m} minutos</button>
            {/each}
            <button onclick={() => { player.setSleep("chapter"); sleepMenu = false; }}>Al terminar el capítulo</button>
            {#if sleepLabel}<button onclick={() => { player.setSleep(null); sleepMenu = false; }}>Desactivar</button>{/if}
          </div>
        {/if}
      </div>
      <button class="voice" title="Cambiar voz" onclick={onvoice}><Icon name="voice" size={18} /><span>{voiceName}</span></button>
    </div>
  </div>
</div>

<style>
  .player { background: var(--surface); border-top: 1px solid var(--border); position: relative; }
  .error { display: flex; align-items: center; justify-content: space-between; gap: 12px; padding: 8px 16px; background: color-mix(in srgb, var(--danger) 12%, var(--surface)); color: var(--danger); }
  .btn.small { height: 28px; padding: 0 10px; }
  .progress { height: 5px; background: var(--surface-3); cursor: pointer; position: relative; }
  .progress:hover { height: 7px; margin-top: -2px; }
  .progress span { display: block; height: 100%; background: var(--accent); transition: width 0.25s linear; }
  .row { display: grid; grid-template-columns: 1fr auto 1fr; align-items: center; gap: 12px; padding: 10px 16px; }
  .info { min-width: 0; }
  .ch { font-weight: 600; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
  .controls { display: flex; align-items: center; gap: 4px; }
  .play { width: 50px; height: 50px; border-radius: 50%; background: var(--accent); color: var(--accent-contrast); display: grid; place-items: center; margin: 0 6px; box-shadow: var(--shadow); }
  .play:hover:not(:disabled) { background: var(--accent-strong); }
  .spin { width: 22px; height: 22px; border: 3px solid color-mix(in srgb, var(--accent-contrast) 35%, transparent); border-top-color: var(--accent-contrast); border-radius: 50%; animation: spin 0.8s linear infinite; }
  @keyframes spin { to { transform: rotate(360deg); } }
  .extras { display: flex; align-items: center; justify-content: flex-end; gap: 6px; min-width: 0; }
  .rate { height: 32px; border-radius: 8px; border: 1px solid var(--border); background: var(--surface-2); padding: 0 6px; font-weight: 600; }
  .sleep { position: relative; display: flex; align-items: center; }
  .sl { color: var(--accent); font-variant-numeric: tabular-nums; margin-left: -4px; }
  .menu { position: absolute; bottom: 44px; right: 0; background: var(--surface); border: 1px solid var(--border); border-radius: 10px; box-shadow: var(--shadow-lg); padding: 4px; min-width: 200px; z-index: 40; }
  .menu button { display: block; width: 100%; text-align: left; padding: 8px 10px; border-radius: 6px; }
  .menu button:hover { background: var(--surface-2); }
  .voice { display: inline-flex; align-items: center; gap: 6px; height: 32px; padding: 0 10px; border-radius: 8px; border: 1px solid var(--border); background: var(--surface-2); max-width: 180px; }
  .voice span { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  @media (max-width: 760px) {
    .row { grid-template-columns: 1fr auto; }
    .info { display: none; }
    .hide-sm { display: none; }
    .voice span { display: none; }
  }
</style>

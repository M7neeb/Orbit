<script lang="ts">
  // The 3D view behind every screen.
  import { onMount } from 'svelte';
  import { chat } from '../lib/chat.svelte';
  import { brain } from '../lib/brain/brain.svelte';
  import { Scene, type Frame } from '../lib/brain/scene';

  let { frame, low = false }: { frame: Frame; low?: boolean } = $props();
  let canvas: HTMLCanvasElement, over: HTMLCanvasElement;
  let scene = $state.raw<Scene | null>(null);

  onMount(() => {
    let gone = false;
    void fetch('/static/next/data/cortex.bin').then((r) => {
      if (!r.ok) throw new Error('cortex.bin');
      return r.arrayBuffer();
    }).then((points) => {
      if (gone) return;
      const made = new Scene(canvas, over, new Int16Array(points), { onReport: (r) => { brain.report = r; }, onPick: (id) => { brain.picked = id; }, onEnter: (id) => { brain.open = id; brain.making = false; }, onMoved: (away) => { brain.away = away; } });
      brain.noDrawing = !made.supported;
      brain.scene = scene = made;
      (window as unknown as { orbitScene: Scene }).orbitScene = made;
    }).catch(() => { brain.noDrawing = true; });
    return () => { gone = true; scene?.destroy(); brain.scene = null; };
  });

  $effect(() => scene?.setFrame(frame));
  $effect(() => scene?.setLow(low));
  $effect(() => { if (brain.data) scene?.setData(brain.data); });
  $effect(() => scene?.show(Object.fromEntries((brain.data?.groups ?? []).map((g) => [g.id, !brain.hidden[g.id]]))));
  $effect(() => scene?.enter(brain.many ? brain.open : null));
  $effect(() => {
    const live = chat.live, last = chat.lastAnswer;
    scene?.setWork({ searching: live?.phase === 'searching', working: live !== null, used: (live ? live.used : last?.used ?? []).map((u) => u.id) });
  });
</script>

<canvas class="gl" bind:this={canvas} aria-label="3D view of everything ORBIT holds. Drag to turn, scroll or pinch to zoom in where you point, and then drag to move along. The arrow keys move it too. Tap a dot to see what it is." tabindex="0"></canvas>
<canvas class="over" bind:this={over} aria-hidden="true"></canvas>

<style>
  canvas { position: fixed; inset: 0; width: 100%; height: 100%; }
  .gl { touch-action: none; cursor: grab; }
  .gl:focus { outline: 0; }
  .gl:focus-visible { outline: 1px solid var(--mute); outline-offset: -3px; }
  .gl:active { cursor: grabbing; }
  .over { pointer-events: none; }
</style>

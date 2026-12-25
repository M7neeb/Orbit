<script lang="ts">
  import { render } from '../lib/markdown';
  let { text, live = false }: { text: string; live?: boolean } = $props();
  let shown = $state('');
  let last = 0, timer = 0;

  // A long answer is drawn again at most ten times a second while it is being written.
  $effect(() => {
    const now = text;
    const rest = live ? 100 - (performance.now() - last) : 0;
    const draw = () => { last = performance.now(); shown = render(now); timer = 0; };
    if (rest <= 0) draw();
    else timer = window.setTimeout(draw, rest);
    return () => clearTimeout(timer);
  });

  function code(box: HTMLElement) {
    shown;
    if (!live) box.querySelectorAll('pre').forEach((pre) => {
      if (pre.querySelector('button')) return;
      const button = document.createElement('button');
      button.type = 'button';
      button.textContent = 'Copy';
      button.onclick = async () => {
        try {
          await navigator.clipboard.writeText(pre.querySelector('code')?.textContent ?? '');
          button.textContent = 'Copied';
        } catch { button.textContent = 'Copying is blocked'; }
        setTimeout(() => { button.textContent = 'Copy'; }, 1500);
      };
      pre.append(button);
    });
  }
</script>

<div class="text" {@attach code}>{@html shown}</div>

<style>
  .text { font-size: 16px; line-height: 1.62; overflow-wrap: anywhere; max-width: 70ch; }
  .text :global(> *) { margin: 0 0 .85em; }
  .text :global(> *:last-child) { margin-bottom: 0; }
  .text :global(:is(h1, h2, h3, h4, h5, h6)) { font-size: 18px; font-weight: 600; line-height: 1.3; margin-top: 1.3em; }
  .text :global(> :first-child) { margin-top: 0; }
  .text :global(:is(ul, ol)) { padding-left: 1.3em; }
  .text :global(li) { margin: .25em 0; }
  .text :global(a) { color: inherit; text-underline-offset: 3px; }
  .text :global(code) { font: .88em/1.6 ui-monospace, 'Cascadia Mono', Consolas, monospace; background: #171b20; padding: .1em .35em; }
  .text :global(pre) { position: relative; background: #0c0f12; border: 1px solid var(--line); padding: 14px 16px; overflow-x: auto; }
  .text :global(pre code) { background: none; padding: 0; overflow-wrap: normal; }
  .text :global(pre button) { position: absolute; top: 6px; right: 8px; padding: 4px 8px; background: #0c0f12; color: var(--mute); font-size: 13px; }
  .text :global(pre button:hover) { color: var(--ink); }
  .text :global(blockquote) { color: var(--soft); padding-left: 1.3em; font-style: italic; }
  .text :global(table) { display: block; overflow-x: auto; border-collapse: collapse; }
  .text :global(:is(th, td)) { text-align: left; padding: 7px 16px 7px 0; border-bottom: 1px solid var(--line); }
  .text :global(hr) { border: 0; border-top: 1px solid var(--line); }
</style>

<script lang="ts">
  import { paint } from '../lib/highlight';
  import { render } from '../lib/markdown';
  /** `ontick` makes the boxes of a checklist work; it gets the line of the text. */
  let { text, live = false, ontick }: { text: string; live?: boolean; ontick?: (line: number) => void } = $props();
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

  let again: string | null = null;
  function ticks(box: HTMLElement) {
    shown;
    if (!ontick) return;
    const set = (input: HTMLInputElement) => { again = input.value; ontick(+input.value); };
    box.querySelectorAll<HTMLInputElement>('input[value]').forEach((input) => {
      const words = document.createRange();
      words.selectNodeContents(input.parentElement!);
      const inner = input.closest('li')?.querySelector('ul, ol');
      if (inner && input.parentElement!.contains(inner)) words.setEndBefore(inner);
      input.setAttribute('aria-label', words.toString().trim() || 'Empty point');
      input.disabled = false;
      input.onchange = () => set(input);
      // The text was drawn anew: the keyboard stays where it was.
      if (input.value === again) { input.focus({ preventScroll: true }); again = null; }
    });
    // The words beside a box tick it too.
    const click = (e: MouseEvent) => {
      const on = e.target as Element, input = on.closest('li')?.querySelector<HTMLInputElement>(':scope > input[value], :scope > p > input[value]');
      if (!input || on.closest('a, button, input') || getSelection()?.toString()) return;
      e.preventDefault();
      set(input);
    };
    box.addEventListener('click', click);
    return () => box.removeEventListener('click', click);
  }

  function code(box: HTMLElement) {
    shown;
    if (!live) box.querySelectorAll('pre').forEach((pre) => {
      if (pre.querySelector('button')) return;
      const inner = pre.querySelector('code');
      if (inner && inner.textContent!.length < 40_000) inner.innerHTML = paint(inner.textContent!);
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

<div class={['text', { ticks: ontick }]} {@attach code} {@attach ticks}>{@html shown}</div>

<style>
  .text { font-size: 16px; line-height: 1.62; overflow-wrap: anywhere; max-width: 70ch; }
  .text :global(pre i) { font-style: normal; }
  .text :global(pre .c) { color: #7d8892; }
  .text :global(pre .s) { color: #a9e8c6; }
  .text :global(pre .n) { color: #ffd08a; }
  .text :global(pre .k) { color: #8fc1ff; }
  .text :global(pre .f) { color: #f0d9ff; }
  .text :global(> *) { margin: 0 0 .85em; }
  .text :global(> *:last-child) { margin-bottom: 0; }
  .text :global(:is(h1, h2, h3, h4, h5, h6)) { font-size: 18px; font-weight: 600; line-height: 1.3; margin-top: 1.3em; }
  .text :global(> :first-child) { margin-top: 0; }
  .text :global(:is(ul, ol)) { padding-left: 1.3em; }
  .text :global(li) { margin: .25em 0; }
  .text :global(li:has(> input, > p > input)) { list-style: none; position: relative; }
  .text :global(li:has(> input:checked, > p > input:checked)) { color: var(--mute); }
  .text :global(li li:has(> input:not(:checked), > p > input:not(:checked))) { color: var(--ink); }
  .text :global(input) { appearance: none; position: absolute; left: -1.5em; top: .2em; width: 18px; height: 18px; border: 1.5px solid var(--edge); background: center / 13px no-repeat; }
  .text :global(input:checked) { border-color: var(--mute); background-image: url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24' fill='none' stroke='%23f4f6f8' stroke-width='3'%3E%3Cpath d='M4 12.5l5.5 5.5L20 6.5'/%3E%3C/svg%3E"); }
  .text :global(:is(ul, ol):has(> li > input, > li > p > input)) { padding-left: 1.75em; }
  .ticks :global(input) { cursor: pointer; }
  .ticks :global(input::before) { content: ''; position: absolute; inset: -9px; }
  .ticks :global(input:hover) { border-color: #fff; }
  .ticks :global(li:has(> input, > p > input)) { cursor: pointer; }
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

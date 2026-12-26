<script lang="ts" module>
  const paths = {
    brain: 'M9 4a3 3 0 0 0-3 3 3.5 3.5 0 0 0-2 6 3.5 3.5 0 0 0 3 5 3 3 0 0 0 5 1V6a2.5 2.5 0 0 0-3-2zM15 4a3 3 0 0 1 3 3 3.5 3.5 0 0 1 2 6 3.5 3.5 0 0 1-3 5 3 3 0 0 1-5 1',
    chat: 'M4 5h16v11H9l-5 4z',
    list: 'M4 7h16M4 12h16M4 17h10',
    plus: 'M12 5v14M5 12h14',
    close: 'M6 6l12 12M18 6L6 18',
    done: 'M5 12.5l4.5 4.5L19 7.5',
    ask: 'M9 9.2a3 3 0 1 1 4.4 2.6c-.9.5-1.4 1.1-1.4 2.2M12 17.5v.1',
    down: 'M12 5v14M6 13l6 6 6-6',
    left: 'M14.5 6l-6 6 6 6',
    right: 'M9.5 6l6 6-6 6',
    calendar: 'M4 6h16v14H4zM4 10.5h16M8.5 3.5v4M15.5 3.5v4',
    tasks: 'M4 6.5l1.6 1.6L8.5 5M4 16.5l1.6 1.6 2.9-3.1M12.5 7H20M12.5 17H20',
    notes: 'M6 3.5h8.5L19 8v12.5H6zM14 3.5V8.5h5M9 12.5h7M9 16h5',
    more: 'M5.5 12h.1M12 12h.1M18.5 12h.1',
  };
  export type IconName = keyof typeof paths;
</script>
<script lang="ts">
  let { name }: { name: IconName } = $props();
</script>
<svg class="i" viewBox="0 0 24 24" aria-hidden="true"><path d={paths[name]} /></svg>

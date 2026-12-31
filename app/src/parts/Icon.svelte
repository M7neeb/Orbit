<script lang="ts" module>
  const paths = {
    brain: 'M9 4a3 3 0 0 0-3 3 3.5 3.5 0 0 0-2 6 3.5 3.5 0 0 0 3 5 3 3 0 0 0 5 1V6a2.5 2.5 0 0 0-3-2zM15 4a3 3 0 0 1 3 3 3.5 3.5 0 0 1 2 6 3.5 3.5 0 0 1-3 5 3 3 0 0 1-5 1',
    chat: 'M4 5h16v11H9l-5 4z',
    list: 'M4 7h16M4 12h16M4 17h10',
    plus: 'M12 5v14M5 12h14',
    photo: 'M4 5.5h16v13H4zM4.5 16l4.7-4.7 4 4 2.4-2.4 4 4M15.6 9.2h.1',
    code: 'M8.5 7.5L4 12l4.5 4.5M15.5 7.5L20 12l-4.5 4.5M13.4 5l-2.8 14',
    speak: 'M4 10v4h3.5L12 17.5v-11L7.5 10zM15.5 9.2a4 4 0 0 1 0 5.6M18 6.8a7.4 7.4 0 0 1 0 10.4',
    pin: 'M9 4h6l-.8 5.2 3.3 3.3H6.5l3.3-3.3zM12 12.5V20',
    close: 'M6 6l12 12M18 6L6 18',
    done: 'M5 12.5l4.5 4.5L19 7.5',
    ask: 'M9 9.2a3 3 0 1 1 4.4 2.6c-.9.5-1.4 1.1-1.4 2.2M12 17.5v.1',
    down: 'M12 5v14M6 13l6 6 6-6',
    left: 'M14.5 6l-6 6 6 6',
    right: 'M9.5 6l6 6-6 6',
    calendar: 'M4 6h16v14H4zM4 10.5h16M8.5 3.5v4M15.5 3.5v4',
    tasks: 'M4 6.5l1.6 1.6L8.5 5M4 16.5l1.6 1.6 2.9-3.1M12.5 7H20M12.5 17H20',
    notes: 'M6 3.5h8.5L19 8v12.5H6zM14 3.5V8.5h5M9 12.5h7M9 16h5',
    mail: 'M3.5 6h17v12.5h-17zM3.5 7l8.5 6.5L20.5 7',
    web: 'M12 3.5a8.5 8.5 0 1 0 0 17 8.5 8.5 0 0 0 0-17zM3.5 12h17M12 3.5c3 2.6 3.6 5.4 3.6 8.5s-.6 5.9-3.6 8.5c-3-2.6-3.6-5.4-3.6-8.5s.6-5.9 3.6-8.5z',
    memory: 'M6 4h12v16l-6-4.5L6 20z',
    pc: 'M3.5 5h17v11h-17zM8.5 20h7M12 16v4',
    search: 'M10.5 4.5a6 6 0 1 0 0 12 6 6 0 0 0 0-12zM15 15l5 5',
    share: 'M12 14.5V3.5M8 7l4-4 4 4M6 11H5v9.5h14V11h-1',
    again: 'M19.5 12a7.5 7.5 0 1 1-2.2-5.3M19.5 3.5v4.4h-4.4',
    settings: 'M4 7h9M17 7h3M4 17h3M11 17h9M15 4.5v5M9 14.5v5',
    heading: 'M6 5v14M18 5v14M6 12h12',
    bold: 'M7.5 5h5.8a3.4 3.4 0 0 1 0 6.8H7.5zM7.5 11.8h6.7a3.6 3.6 0 0 1 0 7.2H7.5z',
    points: 'M5 7h.1M5 12h.1M5 17h.1M9.5 7H20M9.5 12H20M9.5 17H20',
    more: 'M5.5 12h.1M12 12h.1M18.5 12h.1',
  };
  export type IconName = keyof typeof paths;
</script>
<script lang="ts">
  let { name }: { name: IconName } = $props();
</script>
<svg class="i" viewBox="0 0 24 24" aria-hidden="true"><path d={paths[name]} /></svg>

<script lang="ts">
  import { device } from './lib/device.svelte';
  import { push } from './lib/push.svelte';
  import Gate from './screens/Gate.svelte';
  import Shell from './Shell.svelte';

  $effect(() => { if (device.remote) void push.register().catch(() => {}); });

  let welcome = $state(false);
  const known = $derived(!device.away || (device.remote !== null && (!device.remote || device.paired)));
</script>

{#if !known || welcome}<Gate {welcome} onpaired={() => { welcome = push.state === 'default'; device.paired = true; }} ondone={() => { welcome = false; }} />{:else}<Shell />{/if}

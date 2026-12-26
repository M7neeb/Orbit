<script lang="ts">
  import { device } from '../lib/device.svelte';
  import Switch from '../parts/Switch.svelte';
</script>

<p class="quiet">This is saved on this device only.</p>
<Switch label="Low detail" what="Fewer lines and dots of light, drawn less often. For a weak graphics card or a phone that gets warm." on={device.low} onset={(on) => device.setLow(on)} />

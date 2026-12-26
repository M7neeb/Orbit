<script lang="ts">
  import { tick } from 'svelte';
  import { brain } from '../lib/brain/brain.svelte';
  import { brains } from '../lib/brains.svelte';
  import { device } from '../lib/device.svelte';
  let name = $state('');
  async function make(e: SubmitEvent) {
    e.preventDefault();
    if (!name.trim() || !(await brains.edit('/api/minds', { name: name.trim() }))) return;
    const made = Math.max(...brains.data!.minds.map((m) => m.id));
    await brain.load();
    await tick();
    brain.enter(`m${made}`);
  }
</script>

<h2>New brain</h2>
{#if device.remote}<p class="quiet">New brains are made at the PC.</p>
{:else}
  <p class="quiet">Give it a name. Then choose the projects, repos and notes that belong in it.</p>
  <!-- svelte-ignore a11y_autofocus -->
  <form class="quick" onsubmit={make}><input class="in" bind:value={name} aria-label="Name of the new brain" placeholder="Work, School, Game" maxlength="40" autocomplete="off" autofocus><button class="b main" disabled={brains.busy || !name.trim()}>Create</button></form>
  {#if brains.problem}<p class="bad" role="alert">{brains.problem}</p>{/if}
{/if}

<style>h2 { font-size: 22px; font-weight: 500; padding-right: 40px; }</style>

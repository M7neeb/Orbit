import { createHash } from 'node:crypto';
import { renameSync } from 'node:fs';
import { svelte } from '@sveltejs/vite-plugin-svelte';
import { defineConfig, type Plugin } from 'vite';

// The built files keep fixed names so the installer can list them; the hash in the address makes browsers load new ones.
function fingerprint(): Plugin {
  return {
    name: 'fingerprint', enforce: 'post',
    generateBundle(_options, bundle) {
      const html = bundle['index.html'];
      if (html?.type !== 'asset') return;
      let text = String(html.source);
      for (const [name, file] of Object.entries(bundle)) {
        if (name === 'index.html') continue;
        const hash = createHash('sha256').update(file.type === 'chunk' ? file.code : file.source).digest('hex').slice(0, 10);
        text = text.replaceAll(`/static/next/${name}"`, `/static/next/${name}?v=${hash}"`);
      }
      html.source = text;
    },
    // The page itself stays where the installer, the updater and the desktop window have always found it.
    writeBundle: { order: 'post', handler: ({ dir }) => renameSync(`${dir}/index.html`, `${dir}/../index.html`) },
  };
}

export default defineConfig({
  base: '/static/next/',
  plugins: [svelte(), fingerprint()],
  build: {
    outDir: '../payload/Anwendung/frontend/next', emptyOutDir: true, target: 'es2022', assetsInlineLimit: 0, modulePreload: false,
    rollupOptions: { output: { entryFileNames: 'app.js', chunkFileNames: '[name].js', assetFileNames: '[name][extname]', codeSplitting: false } },
  },
  server: { proxy: { '/api': 'http://127.0.0.1:8765' } },
});

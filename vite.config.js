import { defineConfig } from 'vite';
import { resolve } from 'path';

export default defineConfig({
  build: {
    // Output directly to Django's static folder
    outDir: resolve(__dirname, 'generator_gui/static/dist'),
    rollupOptions: {
      input: {
        editor: resolve(__dirname, 'generator_gui/static/js/interactive_editor.js')
      },
      output: {
        entryFileNames: '[name].bundle.js',
      }
    }
  }
});

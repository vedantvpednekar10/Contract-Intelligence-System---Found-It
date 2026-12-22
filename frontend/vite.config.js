import { defineConfig } from 'vite'
import { viteStaticCopy } from 'vite-plugin-static-copy'
export default defineConfig({
  plugins: [viteStaticCopy({
    targets: ['wasm','cmaps','standard_fonts'].map(folder=>({
      src:'node_modules/pdfjs-dist/'+folder+'/*',dest:'pdfjs/'+folder,rename:{stripBase:true}
    }))
  })],
  server: {host:'127.0.0.1', port:5173, strictPort:true,
    proxy:{'/api':'http://127.0.0.1:8000'}}
})

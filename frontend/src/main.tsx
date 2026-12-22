import Scanner from './Scanner'
import {useEffect,useRef,useState} from 'react'
import {createRoot} from 'react-dom/client'
import './style.css'
import * as api from './api'

import {lazy,Suspense} from 'react'
const Viewer=lazy(()=>import('./Viewer'))
import Tools from './Tools'
function App(){
 const [target,setTarget]=useState<api.Location & {version:string}>()
 const [doc,setDoc]=useState<api.DocumentInfo|null>(null)
 const [busy,setBusy]=useState('')
 const [error,setError]=useState('')
 const [drag,setDrag]=useState(false)
 const [theme,setTheme]=useState(localStorage.getItem('reading-mode')||'press')
 const input=useRef<HTMLInputElement>(null)
 const revision=useRef(0)
 const pending=useRef(false)
 const scanning=!!doc?.scanProgress
 useEffect(()=>{
   document.documentElement.dataset.theme=theme
   localStorage.setItem('reading-mode',theme)
 },[theme])
 async function sync(){
   if(pending.current)return
   const id=++revision.current
   try{
     const info=await api.current()
     if(id===revision.current)setDoc(info)
   }catch{if(id===revision.current)setError('Server unavailable. Check FastAPI on port 8000.')}
 }
 useEffect(()=>{
   void sync()
   const timer=setInterval(sync,scanning?1000:30000)
   window.addEventListener('focus',sync)
   return ()=>{clearInterval(timer);window.removeEventListener('focus',sync)}
 },[scanning])
 async function change(action: File|'sample'|'remove'){
   if(pending.current)return
   if(action==='remove'&&!confirm('Clear this PDF from the session?'))return
   if(action==='sample'&&doc&&!confirm('Replace this PDF with the sample?'))return
   document.getElementById('workspace')?.scrollIntoView()
   pending.current=true
   ++revision.current
   setBusy(action==='remove'?'Removing PDF…':'Reading PDF…')
   setError('')
   try{
     if(action==='remove')await api.remove()
     else{
       if(action==='sample'){
         const res=await fetch('/reading-room.pdf')
         if(!res.ok)throw new Error('Could not open the sample.')
         action=new File([await res.blob()],'The reading room.pdf',{type:'application/pdf'})
       }
       if(!/\.pdf$/i.test(action.name))throw new Error('Choose a PDF file.')
       if(action.size>25*1024*1024)throw new Error('Choose a PDF no larger than 25 MiB.')
       await api.upload(action)
     }
   }catch(e){setError((e as Error).message)}
   finally{pending.current=false;await sync();setBusy('')}
 }
 const pick=()=>input.current?.click()
 return <>
  <header className="top">
   <a href="#top" className="brand"><span className="brand-mark"><img src="/found-it.png" alt=""/></span>Found It<span className="dot">.</span></a>
   <nav className="modes" aria-label="Reading modes">
    {Object.entries({research:'Research',blueprint:'Blueprint',press:'Newsprint'}).map(([key,label])=>
     <button key={key} aria-pressed={theme===key} onClick={()=>setTheme(key)}>{label}</button>)}
   </nav>
   <a className="workspace-link" href="#workspace">Workspace <span>↘</span></a>
  </header>
  <main id="top" onDragOver={e=>{e.preventDefault();if(!busy)setDrag(true)}}
    onDragLeave={e=>{if(!e.currentTarget.contains(e.relatedTarget as Node))setDrag(false)}}
    onDrop={e=>{e.preventDefault();setDrag(false);const files=e.dataTransfer.files
      if(files.length===1)void change(files[0]);else {setError('Drop one PDF at a time.');document.getElementById('workspace')?.scrollIntoView()}}}>
   <input type="file" hidden accept=".pdf,application/pdf" ref={input} onChange={e=>{
     const file=e.target.files?.[0];e.target.value='';if(file)void change(file)
   }}/>
   <section className="hero">
    <div className="hero-copy">
     <p className="eyebrow"><span/> DOCUMENT WORKSPACE</p>
     <h1>Read deeper.<br/><em>Find the proof.</em></h1>
     <p className="intro">Give any document a closer reading. Ask questions, find relevant passages, and trace every result back to its source.</p>
     <div className="actions">
      <button disabled={!!busy} className="primary" onClick={pick}>Upload a document <span>↗</span></button>
      <button disabled={!!busy} className="subtle" onClick={()=>change('sample')}>Try a sample →</button>
     </div>
     <p className="formats">PDF · up to 25 MiB · 500 pages max</p>
    </div>
    <div className="illustration" aria-hidden="true"><div className="drawing-grid"></div><span className="corner tl">+</span><span className="corner br">+</span><div className="sheet back"></div><div className="sheet front"><div className="page-label">FIELD NOTES <span>04 / 12</span></div><div className="mini-title">The reading<br/>room.</div><div className="rule-lines"></div><div className="highlight"></div><div className="rule-lines bottom-lines"></div><div className="page-foot">SOURCE DOCUMENT <span>04</span></div></div><div className="cite-stamp"><span>↳</span><div>Source found<small>PAGE 04 · PASSAGE 02</small></div></div></div>
   </section>
   <section className="workspace" id="workspace">
    <div className="section-title"><div><p className="eyebrow"><span/> YOUR WORKSPACE</p><h2>The reading desk</h2></div></div>
    {error&&<p role="alert">{error}</p>}
    <div className="desk" aria-busy={!!busy}>
     <div className="panel">
      <div className="panel-title"><h3>Source document</h3>
       <button className="small" disabled={!!busy} onClick={pick}>{doc?'Replace PDF':'Choose PDF'}</button></div>
      {busy?<div className="reading" role="status">
       <Scanner/><div><strong>{busy}</strong>
       {busy.startsWith('Reading')&&<small>Extracting text and checking for scanned pages</small>}</div>
      </div>:doc?<div className="active"><h3>{doc.filename}</h3>
       <p>{doc.page_count.toLocaleString()} {doc.page_count===1?'page':'pages'} · {doc.word_count.toLocaleString()} {doc.word_count===1?'word':'words'}</p>
       {!scanning&&!doc.word_count&&<p>No searchable text detected.</p>}
       {!scanning&&(doc.ocrPages||doc.incompletePages)&&<>
         <button type="button" className="scan-info" popoverTarget="scan-report">
           {doc.incompletePages?'Check '+doc.incompletePages.split(',').length+(doc.incompletePages.includes(',')?' pages':' page'):'Scan details'}
         </button>
         <div id="scan-report" popover="auto">
           <button className="small" popoverTarget="scan-report" popoverTargetAction="hide">Close</button>
           <h3>Scan details</h3>
           {doc.incompletePages&&<p>Some text may be missing on pages {doc.incompletePages.split(',').join(', ')}.</p>}
           {doc.ocrPages&&<p>Text recognized on pages {doc.ocrPages.split(',').join(', ')}. Check important details against the PDF.</p>}
         </div>
       </>}
       <button className="small" onClick={()=>change('remove')}>Remove</button></div>:
       <button className="drop" onClick={pick}><span>⇧</span><p>Drop a document here</p><small>or use Choose PDF to browse</small></button>}
      {doc&&!busy&&<Suspense fallback={<p>Opening viewer…</p>}><Viewer target={target?.version===doc.version?target:undefined} key={doc.version} version={doc.version}/></Suspense>}
     </div>
     {doc?.scanProgress?<div className="panel question-panel">
       <div className="reading" role="status"><Scanner/><div>
         <strong>Checking scanned pages {doc.scanProgress}</strong>
         <small>You can read now. Search and chat will open automatically.</small>
       </div></div>
     </div>:doc?<Tools key={doc.version} doc={doc} onPage={hit=>setTarget(hit?{...hit,version:doc.version}:undefined)}/>:<div className="panel question-panel">
      <div className="panel-title"><h3>Session notes</h3></div>
      <p>One PDF stays active for up to 30 minutes. Replacing or removing it clears its citations. Your original file stays on your device.</p>
      <p>Uploading alone sends nothing to Gemini. Chat sends your question and up to five passages to Google.</p>
     </div>}
    </div>
   </section>
   {drag&&<div className="overlay">Drop your PDF here</div>}
  </main>
  <footer><a className="brand" href="#top">Found It<span className="dot">.</span></a><a href="#top">Back to top ↑</a></footer>
 </>
}
createRoot(document.getElementById('root')!).render(<App/>)
import './newsprint.css'

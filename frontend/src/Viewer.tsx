import {useEffect,useLayoutEffect,useMemo,useRef,useState} from 'react'
import {getDocument,GlobalWorkerOptions,type PDFDocumentProxy,type RenderTask} from 'pdfjs-dist'
import type {Location} from './api'
import worker from 'pdfjs-dist/build/pdf.worker.min.mjs?url'
import {ChevronLeft,ChevronRight,Minus,Plus,MoveHorizontal} from 'lucide-react'
import './viewer.css'

GlobalWorkerOptions.workerSrc=worker

type Size={width:number;height:number}

function Sheet({pdf,number,scale}:{pdf:PDFDocumentProxy;number:number;scale:number}){
 const host=useRef<HTMLDivElement>(null)
 const [failed,setFailed]=useState(false)
 useEffect(()=>{
   const node=host.current!
   let cancelled=false
   let task:RenderTask|undefined
   async function render(){
     const sheet=await pdf.getPage(number)
     if(cancelled)return
     const viewport=sheet.getViewport({scale})
     const ratio=Math.min(devicePixelRatio,Math.sqrt(8000000/(viewport.width*viewport.height)),
       8192/Math.max(viewport.width,viewport.height))
     const canvas=document.createElement('canvas')
     canvas.width=Math.ceil(viewport.width*ratio)
     canvas.height=Math.ceil(viewport.height*ratio)
     canvas.setAttribute('aria-label','PDF page '+number)
     task=sheet.render({canvas,viewport,transform:[ratio,0,0,ratio,0,0]})
     await task.promise
     if(!cancelled){node.replaceChildren(canvas);setFailed(false)}
   }
   // Keep the existing bitmap visible during a wheel gesture.
   const timer=setTimeout(()=>render().catch(()=>{if(!cancelled)setFailed(true)}),node.childElementCount?100:0)
   return ()=>{cancelled=true;clearTimeout(timer);task?.cancel()}
 },[pdf,number,scale])
 return <><div className="bitmap" ref={host}/>{failed&&<p role="alert">Unable to draw page {number}.</p>}</>
}

export default function Viewer({version,target}:{version:string;target?:Location}){
 const [pdf,setPdf]=useState<PDFDocumentProxy>()
 const [page,setPage]=useState(1)
 const [zoom,setZoom]=useState<number|null>(null)
 const [width,setWidth]=useState(0)
 const [sizes,setSizes]=useState<Size[]>([])
 const [error,setError]=useState('')
 const frame=useRef<HTMLDivElement>(null)
 const [top,setTop]=useState(0)
 const [height,setHeight]=useState(0)
 const anchor=useRef<{index:number;x:number;y:number;u:number;v:number}|null>(null)
 const layout=useMemo(()=>{
   const fit=width/Math.max(1,...sizes.map(s=>s.width))
   const scale=zoom??fit
   const span=Math.max(width,...sizes.map(s=>s.width*scale))
   let y=0
   const pages=sizes.map((s,index)=>{
     const item={index,y,x:(span-s.width*scale)/2,w:s.width*scale,h:s.height*scale}
     y+=item.h+14
     return item
   })
   return {pages,span,scale,length:y-14}
 },[sizes,zoom,width])
 const {pages,scale}=layout
 useEffect(()=>{
   const box=frame.current!
   const observer=new ResizeObserver(()=>{setWidth(Math.max(1,box.clientWidth-28));setHeight(box.clientHeight)})
   observer.observe(box)
   const ctrl=new AbortController()
   let task:ReturnType<typeof getDocument>|undefined
   async function open(){
     const res=await fetch('/api/documents/current/pdf',{
       signal:ctrl.signal,cache:'no-store',headers:{'If-Match':version}
     })
     if(!res.ok)throw Error()
     const data=await res.arrayBuffer()
     if(ctrl.signal.aborted)return
     task=getDocument({data,wasmUrl:'/pdfjs/wasm/',cMapUrl:'/pdfjs/cmaps/',
       cMapPacked:true,standardFontDataUrl:'/pdfjs/standard_fonts/'})
     const file=await task.promise
     const dimensions=await Promise.all(Array.from({length:file.numPages},async(_,i)=>{
       const sheet=await file.getPage(i+1)
       const {width,height}=sheet.getViewport({scale:1})
       return {width,height}
     }))
     if(!ctrl.signal.aborted){setSizes(dimensions);setPdf(file)}
   }
   open().catch(()=>{if(!ctrl.signal.aborted)setError('Could not open PDF. Refresh or replace the document.')})
   return ()=>{ctrl.abort();observer.disconnect();void task?.destroy()}
 },[version])

 function jump(n:number){
   if(!pages[n-1])return
   frame.current!.scrollTo(0,pages[n-1].y)
   setPage(n)
 }
 useEffect(()=>{
   if(!target||!pdf)return
   const box=frame.current!
   const p=pages[target.page-1]
   if(!p||!target.boxes?.length){jump(target.page);return}
   const left=Math.min(...target.boxes.map(b=>b[0]))*p.w
   const right=Math.max(...target.boxes.map(b=>b[0]+b[2]))*p.w
   const start=Math.min(...target.boxes.map(b=>b[1]))*p.h
   const end=Math.max(...target.boxes.map(b=>b[1]+b[3]))*p.h
   // Center short passages. For long ones, reveal the beginning.
   const x=Math.min(left-24,(left+right-box.clientWidth)/2)
   const y=Math.min(start-38,(start+end-box.clientHeight)/2)
   box.scrollTo(Math.max(0,12+p.x+x),p.y+Math.max(0,y+12))
   setPage(target.page)
   box.scrollIntoView({block:'nearest'})
 },[target,pdf])
 function resize(value:number|null,event?:WheelEvent){
   const box=frame.current!
   const rect=box.getBoundingClientRect()
   const x=event?event.clientX-rect.left-box.clientLeft:box.clientWidth/2
   const y=event?event.clientY-rect.top-box.clientTop:box.clientHeight/2
   const py=box.scrollTop+y-12
   const item=pages.find(p=>py<p.y+p.h+7)??pages.at(-1)
   if(!item||value===zoom)return
   anchor.current={index:item.index,x,y,u:(box.scrollLeft+x-12-item.x)/item.w,v:(py-item.y)/item.h}
   setZoom(value)
 }
 useLayoutEffect(()=>{
   const box=frame.current!
   const a=anchor.current
   if(a){
     const p=pages[a.index]
     box.scrollTo(12+p.x+p.w*a.u-a.x,12+p.y+p.h*a.v-a.y)
     anchor.current=null
   }else if(pages.length&&zoom===null){
     box.scrollTo(0,pages[page-1].y)
   }
   setTop(box.scrollTop)
 },[layout])
 useLayoutEffect(()=>{
   const box=frame.current!
   function wheel(e:WheelEvent){
     if(!e.ctrlKey&&!e.metaKey)return
     e.preventDefault()
     const delta=e.deltaY*(e.deltaMode===1?16:e.deltaMode===2?box.clientHeight:1)
     resize(Math.min(6,Math.max(.25,scale*Math.exp(-Math.max(-120,Math.min(120,delta))*.004))),e)
   }
   box.addEventListener('wheel',wheel,{passive:false})
   return ()=>box.removeEventListener('wheel',wheel)
 })
 function scroll(){
   const box=frame.current!
   setTop(box.scrollTop)
   const pos=box.scrollTop+box.clientHeight/2-12
   const current=pages.find(p=>pos<p.y+p.h+7)
   if(current)setPage(current.index+1)
 }
 const total=pdf?.numPages??1
 return <div className="viewer" onKeyDown={e=>{
   if(e.altKey||e.target instanceof HTMLInputElement||!pdf)return
   switch(e.key){
     case '=': case '+': resize(Math.min(6,scale*1.4));break
     case '-': resize(Math.max(.25,scale/1.4));break
     case '0': resize(null);break
     default:return
   }
   e.preventDefault()
 }}>
   <div className="controls">
    <div>
     <button aria-label="Previous page" disabled={page===1} onClick={()=>jump(page-1)}><ChevronLeft/></button>
     <input key={page} aria-label="Page number" type="number" min={1} max={total} defaultValue={page}
       onKeyDown={e=>{if(e.key==='Enter')e.currentTarget.blur()}}
       onBlur={e=>{
         const n=e.target.valueAsNumber
         if(Number.isInteger(n)&&n>=1&&n<=total)jump(n)
         else e.target.value=String(page)
       }}/>
     <span>of {total}</span>
     <button aria-label="Next page" disabled={page>=total} onClick={()=>jump(page+1)}><ChevronRight/></button>
    </div>
    <div>
     <button aria-label="Zoom out" disabled={scale<=0.25} onClick={()=>resize(Math.max(.25,scale/1.4))}><Minus/></button>
     <output>{Math.round(scale*100)}%</output>
     <button aria-label="Zoom in" disabled={scale>=6} onClick={()=>resize(Math.min(6,scale*1.4))}><Plus/></button>
     <button aria-pressed={zoom===null} onClick={()=>resize(null)}><MoveHorizontal/>Fit width</button>
    </div>
   </div>
   <div ref={frame} className="sheet-view" onPointerDown={e=>e.currentTarget.focus({preventScroll:true})} onScroll={scroll} tabIndex={0} aria-label="PDF preview">
     {error?<p role="alert">{error}</p>:!pdf?<p role="status">Opening PDF...</p>:
      <div className="page-stack" style={{width:layout.span,height:layout.length}}>
       {pages.filter(p=>p.y+p.h>=top-350&&p.y<=top+height+350).map(p=>
         <div className="pdf-leaf" key={p.index} style={{left:p.x,top:p.y,width:p.w,height:p.h}}>
           <Sheet pdf={pdf} number={p.index+1} scale={scale}/>
           {target?.page===p.index+1&&<div className="evidence" aria-hidden="true">
             {target.boxes?.map(([x,y,w,h],i)=><span key={i} style={{
               left:x*100+'%',top:y*100+'%',width:w*100+'%',height:h*100+'%'
             }}/>)}
           </div>}
         </div>)}
      </div>}
   </div>
   <small className="viewer-tip">Ctrl / Cmd + wheel to zoom. Click the PDF, then use + or - to zoom and 0 to fit width.</small>
 </div>
}

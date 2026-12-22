import {useEffect,useRef,useState} from 'react'
import {ArrowUpRight,Search,MessagesSquare,Send} from 'lucide-react'
import * as api from './api'
import SearchPanel from './SearchPanel'
import './chat.css'

type Props={doc:api.DocumentInfo;onPage:(location?:api.Location)=>void}
type Turn={question:string;reply:api.Answer}

export default function Tools({doc,onPage}:Props){
 const [chat,setChat]=useState(false)
 return <div className="panel question-panel tools-panel">
   <div className="tool-switch" role="group" aria-label="Document tools">
     <button aria-pressed={!chat} onClick={()=>setChat(false)}><Search/>Search</button>
     <button aria-pressed={chat} onClick={()=>setChat(true)}><MessagesSquare/>Chat</button>
   </div>
   <div hidden={chat}><SearchPanel doc={doc} onPage={onPage}/></div>
   <div hidden={!chat}><Chat doc={doc} onPage={onPage} visible={chat}/></div>
 </div>
}

function Chat({doc,onPage,visible}:Props&{visible:boolean}){
 const [turns,setTurns]=useState<Turn[]>([])
 const [follow,setFollow]=useState(true)
 const [active,setActive]=useState('')
 const sources=turns[turns.length-1]?.reply.citations
 const previous=sources?.find(c=>c.id===active) ?? sources?.[0]
 const [draft,setDraft]=useState('')
 const [pending,setPending]=useState('')
 const [error,setError]=useState('')

 const [finding,setFinding]=useState('')
 const request=useRef<AbortController|null>(null)
 const lookup=useRef<AbortController|null>(null)
 const log=useRef<HTMLDivElement>(null)
 useEffect(()=>()=>{request.current?.abort();lookup.current?.abort()},[])
 useEffect(()=>{
   if(!visible){lookup.current?.abort();setFinding('');return}
   const node=log.current!
   node.scrollTop=node.scrollHeight
 },[pending,turns,visible])

 async function submit(){
   const question=draft.trim()
   if(!question||pending)return
   const controller=new AbortController()
   request.current=controller
   setPending(question);setDraft('');setError('')
   try{
     const reply=await api.ask(doc,question,controller.signal,follow?previous?.id:undefined)
     if(!controller.signal.aborted)setTurns(old=>[...old,{question,reply}])
   }catch(e){
     if(!controller.signal.aborted){setError((e as Error).message);setDraft(question)}
   }finally{if(!controller.signal.aborted)setPending('')}
 }
 async function show(id:string){
   lookup.current?.abort()
   const controller=new AbortController()
   lookup.current=controller
   setError('');setFinding(id)
   try{
     const location=await api.locate(doc,id,controller.signal)
     if(!controller.signal.aborted){onPage(location);setActive(id)}
   }catch(e){
     if(!controller.signal.aborted)setError((e as Error).message)
   }finally{if(!controller.signal.aborted)setFinding('')}
 }
 return <div className="chat">
   <div className="panel-title">
     <h3>Ask your document</h3>
     {turns.length>0&&<button className="small" disabled={!!pending} onClick={()=>{
       lookup.current?.abort();setTurns([]);setFollow(true);setFinding('');setActive('');setError('');onPage()
     }}>Clear chat</button>}
   </div>
   <div className="transcript" ref={log} role="log" aria-label="Chat history">
     {!turns.length&&!pending&&<p>Ask about the PDF. Select a source below an answer to see the highlighted passage.</p>}
     {turns.map(({question,reply},i)=><article key={i}>
       <p className="asked">{question}</p>
       <p className="answer">{reply.answer}</p>
       {!!reply.related?.length&&<section aria-label="Related passages">
         <strong>Related passages to check</strong>
         {reply.related.map(c=><blockquote key={c.id}>
           {c.snippet}
           <button className="small" aria-pressed={active===c.id} onClick={()=>show(c.id)}>
             {finding===c.id?'Locating...':'View page '+c.page}<ArrowUpRight size={14}/>
           </button>
         </blockquote>)}
       </section>}
       {!!reply.citations.length&&<div className="sources">
         {reply.citations.map((c,j)=><button key={c.id} title={c.snippet} className="small"
          aria-pressed={active===c.id} onClick={()=>show(c.id)}>
           {finding===c.id?'Locating…':(j+1)+' · Page '+c.page}<ArrowUpRight size={14}/>
         </button>)}
       </div>}
       {reply.citations.filter(c=>c.id===active).map(c=>
         <blockquote key={c.id}>{c.snippet}</blockquote>)}
     </article>)}
     {pending&&<><p className="asked">{pending}</p><p role="status">Reading passages and checking the answer against your PDF…</p></>}
   </div>
   {error&&<p role="alert">{error}</p>}
   <form onSubmit={e=>{e.preventDefault();void submit()}}>
     {previous&&<label className="follow" title={previous.snippet}>
       <input type="checkbox" disabled={!!pending} checked={follow} onChange={e=>setFollow(e.target.checked)}/>
       Use previous source (page {previous.page}) for follow-ups
     </label>}
     <textarea aria-label="Question" value={draft} rows={3} maxLength={256}
       placeholder="Ask a question about this PDF…" disabled={!!pending}
       onChange={e=>setDraft(e.target.value)} onKeyDown={e=>{
        if(e.key==='Enter'&&!e.shiftKey&&!e.nativeEvent.isComposing){e.preventDefault();void submit()}
       }}/>
     <div className="send"><small>{draft.length} / 256</small>
       <button className="primary" disabled={!!pending||!draft.trim()}>Ask <Send size={15}/></button>
     </div>
     <small>Gemini receives your question, up to five passages and, when enabled, the previous source excerpt. Clear chat to reset context.</small>
   </form>
 </div>
}

import Scanner from './Scanner'
import {useEffect,useRef,useState} from 'react'
import {Search,ArrowUpLeft} from 'lucide-react'
import {search,type Mode,type Location,type Results,type DocumentInfo} from './api'
import './search.css'

const modes={exact:'Exact',semantic:'Semantic',hybrid:'Hybrid'}
export default function SearchPanel({doc,onPage}:{doc:DocumentInfo;onPage:(hit?:Location)=>void}){
 const [query,setQuery]=useState('')
 const [mode,setMode]=useState<Mode>('exact')
 const [rerank,setRerank]=useState(true)
 const [offset,setOffset]=useState(0)
 const [data,setData]=useState<Results>()
 const [loading,setLoading]=useState(false)
 const [error,setError]=useState('')
 const [selected,setSelected]=useState(-1)
 const task=useRef<AbortController|null>(null)
 useEffect(()=>()=>task.current?.abort(),[])
 function clear(){
   task.current?.abort()
   onPage()
   setData(undefined)
   setLoading(false)
   setSelected(-1)
   setError('')
 }
 async function run(skip=0,append=false){
   if(append)setError('')
   else clear()
   const controller=new AbortController()
   task.current=controller
   setLoading(true)
   try{
     const results=await search(doc,query.trim(),mode,rerank,controller.signal,skip)
     if(!controller.signal.aborted){
       if(append&&data)setData({...results,results:[...data.results,...results.results]})
       else {setOffset(skip);setData(results)}
     }
   }catch(e){
     if(!controller.signal.aborted)setError((e as Error).message)
   }finally{if(!controller.signal.aborted)setLoading(false)}
 }
 const total=data?.total_matches??data?.total_passages??0
 const size=mode==='exact'?100:10
 return <div className="panel question-panel finder">
   <div className="panel-title"><h3>Search document</h3></div>
   <form onSubmit={e=>{e.preventDefault();void run()}}>
     <div className="search-modes" role="group" aria-label="Search mode">
       {(Object.keys(modes) as Mode[]).map(m=><button type="button" key={m} aria-pressed={mode===m}
         onClick={()=>{clear();setMode(m)}}>{modes[m]}</button>)}
     </div>
     <div className="query">
       <input aria-label="Search document" type="search" required maxLength={256} value={query}
        onChange={e=>{clear();setQuery(e.target.value)}}
        placeholder={mode==='exact'?'Find a word or phrase':'Describe what you need'}/>
       <button aria-label="Search" disabled={!query.trim()||loading}><Search size={18}/></button>
     </div>
     {mode==='hybrid'&&<label><input type="checkbox" checked={rerank} onChange={e=>{clear();setRerank(e.target.checked)}}/> Rerank results</label>}
   </form>
   {error&&<p role="alert">{error}</p>}
   <div role="status" className="summary">
     {loading&&<Scanner/>}
     {loading&&data?'Loading more passages...':loading?(mode==='exact'?'Searching…':'Ranking the full document… The first search may take a moment.'):
      data?(!data.results.length?'No matches found.':data.total_matches!==undefined?
      data.total_matches+(data.total_matches===1?' match':' matches')+' across '+doc.page_count+(doc.page_count===1?' page':' pages'):
      data.results.length+' of '+total+(total===1?' passage':' passages')+' · '+data.indexed_pages+(data.indexed_pages===1?' page':' pages')+' with text'):
      !error&&({exact:'Find whole words or phrases, ignoring case.',semantic:'Find passages with similar meaning.',hybrid:'Combine keyword and semantic search.'})[mode]}
   </div>
   {mode==="exact"&&total>size&&
    <nav aria-label="Search results" className="result-pages">
     <button className="small" disabled={!offset} onClick={()=>run(offset-size)}>Previous</button>
     <select aria-label="Match range" value={offset} onChange={e=>run(Number(e.target.value))}>
      {Array.from({length:Math.ceil(total/size)},(_,i)=>
        <option key={i} value={i*size}>{i*size+1}–{Math.min((i+1)*size,total)}</option>)}
     </select>
     <button className="small" disabled={offset+size>=total} onClick={()=>run(offset+size)}>Next</button>
    </nav>}
   {data&&!!data.reranked_count&&<small>Top {data.reranked_count} reranked. Later passages use hybrid order.</small>}
   <div className="hits" key={offset}>
     {data?.results.map((hit,i)=>{
       const pos=hit.match_offset??-1
       return <button type="button" className="hit" key={i} aria-pressed={selected===i}
        onClick={()=>{setSelected(i);onPage(hit)}}>
         <strong>Page {hit.page}<ArrowUpLeft size={15}/></strong>
         {hit.match&&pos>=0?<>{hit.snippet.slice(0,pos)}<mark>{hit.match}</mark>{hit.snippet.slice(pos+hit.match.length)}</>:hit.snippet}
       </button>
     })}
   </div>
   {data&&mode!=='exact'&&data.results.length<total&&
     <button className="small more" disabled={loading}
       onClick={()=>run(data.results.length,true)}>Show more</button>}
 </div>
}

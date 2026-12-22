export type DocumentInfo = {
  version: string
  filename: string
  generation: number
  page_count: number
  word_count: number
  scanProgress: string
  ocrPages: string
  incompletePages: string
}

async function request(path: string, options?: RequestInit) {
  const response = await fetch('/api/documents/' + path, {cache:'no-store', ...options})
    .catch(() => {throw new Error('Cannot reach the server. Check your connection and retry.')})
  if (response.status === 404 && !options) return null
  if (!response.ok) {
    const body = await response.json().catch(() => null)
    throw new Error(typeof body?.detail === 'string' ? body.detail : 'Server unavailable. Check that FastAPI is running on port 8000.')
  }
  return response
}
export async function current(): Promise<DocumentInfo | null> {
  const res = await request('current')
  return res ? {...await res.json(),version:res.headers.get('etag'),
    scanProgress:res.headers.get('X-PDF-progress') || '',
    ocrPages:res.headers.get('X-PDF-ocr') || '',
    incompletePages:res.headers.get('X-PDF-incomplete') || ''} : null
}
export async function upload(file: File) {
  const body = new FormData()
  body.append('file',file)
  await request('upload',{method:'POST',body,headers:{'X-Background-OCR':'1'}})
}
export const remove = () => request('current',{method:'DELETE'})


export type Mode='exact'|'semantic'|'hybrid'
export type Location={page:number;boxes:[number,number,number,number][]}
export type Results={
  generation:number
  total_matches?:number
  total_passages?:number
  indexed_pages?:number
  reranked_count?:number
  results:(Location & {snippet:string;match?:string;match_offset?:number})[]
}

export async function search(doc:DocumentInfo,query:string,mode:Mode,rerank:boolean,signal:AbortSignal,offset=0){
  const response=await fetch('/api/search',{
    method:'POST',signal,headers:{'Content-Type':'application/json'},
    body:JSON.stringify({query,mode,offset,rerank:mode==='hybrid'&&rerank,limit:mode==='exact'?100:10})
  })
  if(!response.ok){
    const body=await response.json().catch(()=>null)
    throw new Error(typeof body?.detail==='string'?body.detail:'Search unavailable. Please retry.')
  }
  const data:Results=await response.json()
  if(data.generation!==doc.generation||(await current())?.version!==doc.version)
    throw new Error('Document changed. Refresh and search again.')
  return data
}

export type Citation={id:string;page:number;snippet:string}
export type Answer={generation:number;answer:string;citations:Citation[];related?:Citation[]}
type Evidence={generation:number;page:number;width:number;height:number;rotation:number;
  words:{x0:number;y0:number;x1:number;y1:number}[]}

async function read<T extends {generation:number}>(doc:DocumentInfo,url:string,options:RequestInit):Promise<T>{
  const res=await fetch(url,{cache:'no-store',...options})
  const body=await res.json().catch(()=>null)
  if(!res.ok||!body)throw new Error(typeof body?.detail==='string'?body.detail:'Request failed. Please retry.')
  if(body.generation!==doc.generation||(await current())?.version!==doc.version)
    throw new Error('The document changed. Refresh and try again.')
  return body
}
export function ask(doc:DocumentInfo,question:string,signal:AbortSignal,previous_citation?:string){
  return read<Answer>(doc,'/api/chat',{method:'POST',signal,
    headers:{'Content-Type':'application/json','If-Match':doc.version},
    body:JSON.stringify({question,previous_citation})})
}
export async function locate(doc:DocumentInfo,id:string,signal:AbortSignal):Promise<Location>{
  const data=await read<Evidence>(doc,'/api/citations/'+encodeURIComponent(id),{signal})
  const boxes:Location['boxes']=data.words.map(w=>{
    let x=w.x0/data.width,y=w.y0/data.height,r=w.x1/data.width,b=w.y1/data.height
    for(let angle=0;angle<data.rotation;angle+=90){
      [x,y,r,b]=[1-b,x,1-y,r]
    }
    return [x,y,r-x,b-y]
  })
  return {page:data.page,boxes}
}

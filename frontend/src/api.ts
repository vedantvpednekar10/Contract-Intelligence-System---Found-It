export type DocumentInfo = {
  version: string
  filename: string
  generation: number
  page_count: number
  word_count: number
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
  return res ? {...await res.json(),version:res.headers.get('etag')} : null
}
export async function upload(file: File) {
  const body = new FormData()
  body.append('file',file)
  await request('upload',{method:'POST',body})
}
export const remove = () => request('current',{method:'DELETE'})


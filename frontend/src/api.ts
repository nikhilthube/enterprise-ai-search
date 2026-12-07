export type Mode = 'bm25' | 'dense' | 'hybrid';
export type Passage = {id:string; doc_id:string; title:string; version:string; heading:string; start_line:number; end_line:number; body:string};
export type Citation = {number:number; passage_id:string; quote:string; title:string; location:string; version:string; start_line:number; end_line:number};
export type Answer = {status:'answered'|'possible_conflict'|'insufficient_evidence'; reason:string|null; answer:string|null; citations:Citation[]; method?:string};
export class ApiError extends Error {
  constructor(public status:number){super(status===401?'Your access token was rejected. Check your credentials.':status===503?'A search service or model is unavailable. Retry or choose keyword search.':status===404?'This source is no longer accessible.':'Request failed ('+status+').')}
}
async function request<T>(path:string,token:string,signal:AbortSignal,body?:unknown):Promise<T>{
  const response=await fetch(path,{method:body===undefined?'GET':'POST',headers:{Authorization:'Bearer '+token,...(body===undefined?{}:{'Content-Type':'application/json'})},body:body===undefined?undefined:JSON.stringify(body),cache:'no-store',signal});
  if(!response.ok)throw new ApiError(response.status);
  return await response.json() as T;
}
export const search=(token:string,q:string,mode:Mode,rerank:boolean,signal:AbortSignal)=>request<{results:Passage[]}>('/search?'+new URLSearchParams({q,mode,rerank:String(rerank),limit:'20'}),token,signal);
export const ask=(token:string,question:string,mode:Mode,rerank:boolean,signal:AbortSignal)=>request<Answer>('/answer',token,signal,{question,mode,rerank});
export const source=(token:string,id:string,signal:AbortSignal)=>request<Passage>('/passages/'+encodeURIComponent(id),token,signal);

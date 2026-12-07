import { StrictMode, useEffect, useRef, useState } from 'react';
import type { FormEvent } from 'react';
import { createRoot } from 'react-dom/client';
import { ask, search, source, ApiError } from './api';
import type { Answer, Citation, Mode, Passage } from './api';
import './style.css';

const modeNames:Record<Mode,string>={bm25:'Keyword · BM25',dense:'Semantic · vectors',hybrid:'Hybrid · RRF'};
const examples=['When are travel expenses due?','How do I reset my password?','How do I report phishing?'];
const reasons:Record<string,string>={llm_not_configured:'AI answers are disabled. Configure an approved LLM provider or use ordinary search.',provider_unavailable:'The answer provider is unavailable.',no_authorized_evidence:'No accessible evidence was found.',model_found_insufficient_evidence:'The model did not find sufficient evidence.',evidence_changed:'Source access or content changed. Run the search again.',invalid_citation:'The model returned an unsupported citation.',invalid_model_output:'The model returned an invalid response.'};
type Run={query:string; mode:Mode; rerank:boolean; elapsed:number; kind:'search'|'answer'};
function App(){
 const [theme,setTheme]=useState<'light'|'dark'>(()=>window.matchMedia('(prefers-color-scheme: dark)').matches?'dark':'light');
 const [token,setToken]=useState(''),[query,setQuery]=useState(''),[mode,setMode]=useState<Mode>('bm25'),[rerank,setRerank]=useState(false);
 const [results,setResults]=useState<Passage[]>([]),[answer,setAnswer]=useState<Answer|null>(null),[run,setRun]=useState<Run|null>(null);
 const [busy,setBusy]=useState(false),[error,setError]=useState(''),[filter,setFilter]=useState('all'),[inspect,setInspect]=useState(false);
 const [preview,setPreview]=useState<Passage|null>(null),[previewError,setPreviewError]=useState(''),[previewBusy,setPreviewBusy]=useState(false);
 const active=useRef<AbortController|null>(null), previewActive=useRef<AbortController|null>(null), epoch=useRef(0);
 const queryInput=useRef<HTMLInputElement>(null);
 useEffect(()=>{document.documentElement.dataset.theme=theme;},[theme]);
 useEffect(()=>()=>{active.current?.abort();previewActive.current?.abort();},[]);
 function clear(){
  epoch.current++;active.current?.abort();previewActive.current?.abort();
  setResults([]);setAnswer(null);setRun(null);setError('');setBusy(false);setFilter('all');setPreview(null);setPreviewError('');setPreviewBusy(false);
 }
 function identity(value:string){clear();setToken(value);}
 function closePreview(){previewActive.current?.abort();setPreview(null);setPreviewError('');setPreviewBusy(false);}
 async function execute(kind:'search'|'answer'){
  if(!token.trim()||!query.trim()){setError('Enter your access token and a search question.');return;}
  clear();const version=epoch.current;const controller=new AbortController();active.current=controller;
  setBusy(true);const begin=performance.now();const q=query.trim();
  try{
   if(kind==='search'){
    const data=await search(token.trim(),q,mode,rerank,controller.signal);
    if(version!==epoch.current)return;
    setResults(data.results);
   }else{
    const data=await ask(token.trim(),q,mode,rerank,controller.signal);
    if(version!==epoch.current)return;
    setAnswer(data);
   }
   setRun({query:q,mode,rerank,kind,elapsed:Math.round(performance.now()-begin)});
  }catch(e){if(version===epoch.current&&!controller.signal.aborted)setError(e instanceof Error?e.message:'Unable to reach the search service.');}
  finally{if(version===epoch.current)setBusy(false);}
 }
 async function verify(id:string, expectedVersion:string, quote?:string){
  closePreview();const controller=new AbortController();previewActive.current=controller;const version=epoch.current;setPreviewBusy(true);
  try{
   const data=await source(token.trim(),id,controller.signal);
   if(controller.signal.aborted||version!==epoch.current)return;
   if(data.version!==expectedVersion||(quote!==undefined&&!data.body.includes(quote))){clear();setError('Source content changed. Run a new search.');return;}
   setPreview(data);
  }catch(e){
   if(controller.signal.aborted||version!==epoch.current)return;
   if(e instanceof ApiError&&(e.status===401||e.status===404)){clear();setError('Source access changed. Search again.');return;}
   setPreviewError(e instanceof Error?e.message:'Could not verify source.');
  }finally{if(!controller.signal.aborted&&version===epoch.current)setPreviewBusy(false);}
 }
 const docs=Array.from(new Map(results.map(r=>[r.doc_id,r.title])).entries());
 const shown=filter==='all'?results:results.filter(r=>r.doc_id===filter);
 function citationCard(c:Citation){return <article className="result" key={c.number}><div className="result-top"><span className="doc-icon" aria-hidden="true">↗</span><div><h3>{c.title}</h3><p className="muted small">{c.location} · Citation {c.number}</p></div><button className="quiet" onClick={()=>void verify(c.passage_id,c.version,c.quote)}>Verify source</button></div><p className="excerpt">{c.quote}</p></article>}
 function submit(e:FormEvent){e.preventDefault();void execute('search');}
 return <div className="app">
  <aside className="sidebar"><a className="brand" href="/" aria-label="Knowledge home"><span className="logo">K</span><span>Knowledge<small>ENTERPRISE SEARCH</small></span></a>
   <div className="nav-label">WORKSPACE</div><button className="nav active" onClick={()=>queryInput.current?.focus()}>⌕ <span>Search workspace</span></button>
   <button className={'nav '+(inspect?'active':'')} onClick={()=>setInspect(v=>!v)}>≡ <span>Retrieval details</span></button>
   <div className="sidebar-bottom"><div className="identity"><label htmlFor="token">Workspace access token</label><input id="token" type="password" autoComplete="off" spellCheck={false} placeholder="Enter access token" value={token} onChange={e=>identity(e.target.value)}/><p className="small muted">Stored in memory only. Permissions are enforced by the server.</p><button className="quiet" onClick={()=>identity('')}>Clear access</button></div><button className="nav theme" onClick={()=>setTheme(v=>v==='dark'?'light':'dark')}>{theme==='dark'?'☀':'☾'} <span>{theme==='dark'?'Light':'Dark'} appearance</span></button></div>
  </aside>
  <main><header className="topbar"><span>Workspace / Search</span><span className="pill">Permission-aware</span></header>
   <section className="hero"><div className="eyebrow">YOUR ORGANIZATION, CONNECTED</div><h1>Find what your company knows.</h1><p className="muted">Search internal knowledge or ask AI to find verified source quotations.</p>
    <form onSubmit={submit} className="search-form"><label className="sr-only" htmlFor="query">Search company documents</label><div className="search-field"><span aria-hidden="true">⌕</span><input ref={queryInput} id="query" value={query} maxLength={500} onChange={e=>setQuery(e.target.value)} placeholder="Ask a question or find a document…" required/><button className="primary" disabled={busy} type="submit">Search</button></div>
    <div className="options"><label htmlFor="mode">Retrieval <select id="mode" value={mode} onChange={e=>setMode(e.target.value as Mode)}>{Object.entries(modeNames).map(([key,value])=><option key={key} value={key}>{value}</option>)}</select></label><label className="toggle"><input type="checkbox" checked={rerank} onChange={e=>setRerank(e.target.checked)}/> Rerank</label><button className="secondary" type="button" disabled={busy} onClick={()=>void execute('answer')}>✦ Ask AI</button>{busy&&<button className="quiet" type="button" onClick={clear}>Cancel</button>}</div></form>
    {!run&&!busy&&<div className="examples"><span className="muted small">Try:</span>{examples.map(q=><button key={q} className="example" onClick={()=>{setQuery(q);queryInput.current?.focus();}}>{q}</button>)}</div>}
   </section>
   <section className="output" aria-label="Search workspace results">
    {error&&<div className="notice error" role="alert">{error}</div>}{busy&&<div className="notice" role="status">Retrieving authorized evidence…</div>}
    {run&&<div className="results-heading"><div><div className="eyebrow">{run.kind==='answer'?'AI ANSWER':'SEARCH RESULTS'}</div><h2>{run.query}</h2></div><span className="small muted">{run.elapsed} ms · client time</span></div>}
    {run&&inspect&&<div className="diagnostics"><h3>Retrieval details</h3><dl><div><dt>Mode</dt><dd>{modeNames[run.mode]}</dd></div><div><dt>Reranking requested</dt><dd>{run.rerank?'Yes':'No'}</dd></div><div><dt>Client round trip</dt><dd>{run.elapsed} ms</dd></div><div><dt>Returned items</dt><dd>{run.kind==='search'?results.length:answer?.citations.length??0}</dd></div></dl><p className="small muted">Ranks are returned order. Server-side scores and benchmark metrics are not exposed by this API.</p></div>}
    {run?.kind==='search'&&<><div className="results-toolbar"><span role="status">{shown.length} of {results.length} returned passages</span><label>Filter returned results <select value={filter} onChange={e=>setFilter(e.target.value)}><option value="all">All documents</option>{docs.map(([id,title])=><option key={id} value={id}>{title}</option>)}</select></label></div>
     {!shown.length&&<div className="notice">No matching accessible passages. Try a different question or retrieval mode.</div>}
     {shown.map(r=><article className="result" key={r.id}><div className="result-top"><span className="doc-icon" aria-hidden="true">▤</span><div><h3>{r.title}</h3><p className="muted small">{r.heading} · Position {r.start_line}–{r.end_line}</p></div><button className="quiet" onClick={()=>void verify(r.id,r.version)}>Open source</button></div><p className="excerpt">{r.body}</p><footer><span>Rank {results.indexOf(r)+1}</span><span>Version {r.version.slice(0,8)}</span></footer></article>)}</>}
    {answer&&<><div className="answer-panel"><div className="eyebrow">✦ VERIFIED EXTRACTS</div>{answer.answer?<><h3>{answer.status==='possible_conflict'?'Possible source conflict':'AI-selected answer'}</h3><p className="answer-text">{answer.answer}</p><p className="small muted">Exact quotations checked against source text. Relevance and factual accuracy still require review.</p></>:<><h3>No verified answer</h3><p>{reasons[answer.reason??'']??'The system could not validate sufficient evidence.'}</p><button className="quiet" onClick={()=>void execute('search')}>Search documents instead</button></>}</div>{answer.citations.map(citationCard)}</>}
   </section>
   <footer className="page-footer">Enterprise AI Search · Development prototype</footer>
  </main>
  {(preview||previewBusy||previewError)&&<aside className="preview" aria-label="Source preview"><div className="preview-top"><div className="eyebrow">SOURCE PREVIEW</div><button className="quiet" onClick={closePreview}>Close preview</button></div>{previewBusy&&<p role="status">Rechecking permissions…</p>}{previewError&&<p role="alert">{previewError}</p>}{preview&&<><span className="verified">Current source verified</span><h2>{preview.title}</h2><p className="muted">{preview.heading} · Position {preview.start_line}–{preview.end_line}</p><p className="excerpt">{preview.body}</p><div className="small muted version">Version: {preview.version}</div></>}</aside>}
 </div>;
}
createRoot(document.getElementById('root')!).render(<StrictMode><App/></StrictMode>);

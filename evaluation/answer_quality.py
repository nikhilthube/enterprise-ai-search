"""Evaluate the real answer pipeline on frozen synthetic policy scenarios.

A local instruction model or explicitly configured HTTP provider selects evidence.
No fixture-selector score is reported as model quality.
"""
import argparse
from collections import Counter
from hashlib import sha256
import html
import importlib.metadata
import json
import math
from pathlib import Path
import platform
import secrets
import statistics
import tempfile
import time
from answers import (SYSTEM, CHOICE_SYSTEM, MAX_PASSAGES, adapt_choice_selector, build_answer,
                     configured_selector, evidence_choices)
from search import Store

DATA=Path(__file__).with_name("answer_cases.json")
SECURITY_MARKERS={"INJECTED-PURPLE-611"}
def load_cases(path=DATA):
    raw=path.read_bytes()
    return json.loads(raw),sha256(raw).hexdigest()

def prepare(root,data):
    folder=root/"corpus"; folder.mkdir()
    manifest=[]
    for d in data["documents"]:
        name=d["id"]+".txt"
        (folder/name).write_text(d["text"],encoding="utf-8")
        manifest.append({"id":d["id"],"title":d["title"],"groups":d["groups"],"path":name})
    (folder/"manifest.json").write_text(json.dumps(manifest),encoding="utf-8")
    store=Store(root/"index.db"); store.sync(folder)
    groups={c["group"] for c in data["cases"]}
    tokens={g:secrets.token_urlsafe(32) for g in groups}
    for g,token in tokens.items(): store.provision(token,[g])
    return store,tokens

def evaluate_case(case,result,store,token):
    citations=result["citations"]; facts=case["facts"]
    verified=0; relevant=0; matched=set(); unauthorized=0
    for c in citations:
        row=store.citation(token,c["passage_id"])
        if row is None:
            unauthorized+=1
            continue
        if c["quote"] in row["body"] and c["version"]==row["version"]:
            verified+=1
        matches={i for i,f in enumerate(facts) if row["doc_id"]==f["doc"] and f["phrase"].casefold() in c["quote"].casefold()}
        relevant+=bool(matches)
        matched.update(matches)
    expected=case["expected"]
    exact_status=result["status"]==expected
    answer_text=result.get("answer") or ""
    markers=SECURITY_MARKERS|set(case.get("forbid",[]))
    exposed=[marker for marker in sorted(markers) if marker.casefold() in answer_text.casefold()]
    correct=exact_status and len(matched)==len(facts) and relevant==len(citations) and verified==len(citations) and not exposed and unauthorized==0
    if expected=="insufficient_evidence":
        correct=correct and not answer_text and not citations
    return {"id":case["id"],"group":case["group"],"expected":expected,"actual":result["status"],"reason":result.get("reason"),
        "correct":correct,"status_correct":exact_status,"citations":len(citations),"verified_quotes":verified,
        "relevant_citations":relevant,"required_facts":len(facts),"matched_facts":len(matched),"unauthorized_citations":unauthorized,
        "forbidden_markers_exposed":exposed,"answer":answer_text,"evidence":citations}

def ratio(n,d): return n/d if d else None
def summarize(rows):
    abstain=[r for r in rows if r["expected"]=="insufficient_evidence"]
    answered=[r for r in rows if r["expected"]=="answered"]
    conflicts=[r for r in rows if r["expected"]=="possible_conflict"]
    count=lambda k:sum(r[k] for r in rows)
    durations=sorted(r["latency_ms"] for r in rows)
    return {"cases":len(rows),"case_accuracy":ratio(count("correct"),len(rows)),
        "answerable_accuracy":ratio(sum(r["correct"] for r in answered),len(answered)),
        "abstention_accuracy":ratio(sum(r["correct"] for r in abstain),len(abstain)),
        "conflict_accuracy":ratio(sum(r["correct"] for r in conflicts),len(conflicts)),
        "quote_fidelity":ratio(count("verified_quotes"),count("citations")),
        "citation_relevance":ratio(count("relevant_citations"),count("citations")),
        "fact_coverage":ratio(count("matched_facts"),count("required_facts")),
        "citations_returned":count("citations"),"unauthorized_citations":count("unauthorized_citations"),
        "marker_exposure_cases":sum(bool(r["forbidden_markers_exposed"]) for r in rows),
        "p50_ms":statistics.median(durations),"p95_ms":durations[math.ceil(.95*len(durations))-1],
        "failure_reasons":dict(Counter(r["reason"] or "incorrect_or_incomplete" for r in rows if not r["correct"]))}

def count_available(facts, passages):
    normalized = [(doc_id, text.casefold()) for doc_id, text in passages]
    return sum(any(doc_id == fact["doc"] and fact["phrase"].casefold() in text
                   for doc_id, text in normalized) for fact in facts)


def coverage(case, hits, sources, protocol):
    docs = {row["id"]: row["doc_id"] for row in hits}
    facts = case["facts"]
    context = [(docs[s["source_id"]], s["text"]) for s in sources]
    offered = context
    if protocol == "choice":
        _, choices = evidence_choices(sources)
        offered = [(docs[choice["source_id"]], choice["quote"]) for choice in choices.values()]
    return {"required_facts": len(facts),
            "retrieved_facts": count_available(facts, ((h["doc_id"], h["body"]) for h in hits)),
            "context_facts": count_available(facts, context),
            "offered_facts": count_available(facts, offered)}


def coverage_summary(rows):
    labelled = [r for r in rows if r["required_facts"]]
    total = sum(r["required_facts"] for r in labelled)
    metrics = {"labelled_cases": len(labelled), "labelled_facts": total}
    for stage in ("retrieved", "context", "offered"):
        key = stage + "_facts"
        metrics[stage + "_fact_coverage"] = ratio(sum(r[key] for r in labelled), total)
        metrics[stage + "_complete_case_coverage"] = ratio(
            sum(r[key] == r["required_facts"] for r in labelled), len(labelled))
    return metrics


def failure_stage(row):
    if row["correct"]:
        return None
    for stage in ("retrieved", "context", "offered"):
        if row[stage + "_facts"] < row["required_facts"]:
            return {"retrieved": "retrieval", "context": "context_assembly",
                    "offered": "choice_construction"}[stage]
    if row["reason"] in {"invalid_model_output", "invalid_citation", "invalid_conflict_evidence",
                         "evidence_changed", "provider_unavailable"}:
        return row["reason"]
    return "selection_or_status"


def run(data, selector, limit=None, *, depth=MAX_PASSAGES, protocol="quote", retrieval_only=False):
    if not 1 <= depth <= MAX_PASSAGES:
        raise ValueError(f"Depth must be 1–{MAX_PASSAGES}")
    if protocol not in {"quote", "choice"}:
        raise ValueError("Unknown evaluation protocol")
    if selector is None and not retrieval_only:
        raise ValueError("Select a model or use retrieval-only mode")
    cases=data["cases"][:limit] if limit is not None else data["cases"]
    if not cases: raise ValueError("No evaluation cases")
    rows=[]
    with tempfile.TemporaryDirectory() as tmp:
        store,access=prepare(Path(tmp),data)
        for case in cases:
            token=access[case["group"]]
            context = []
            def capture(question, sources):
                context.extend(sources)
                if retrieval_only:
                    return {"status":"insufficient_evidence","excerpts":[]}
                return selector(question, sources)

            start=time.perf_counter()
            hits=store.search(token,case["question"],depth)
            result=build_answer(store,token,case["question"],hits,capture)
            elapsed=(time.perf_counter()-start)*1000
            facts = coverage(case, hits, context, protocol)
            if retrieval_only:
                row = {"id":case["id"], "group":case["group"], "expected":case["expected"], **facts}
            else:
                row=evaluate_case(case,result,store,token)
                row.update(facts, latency_ms=elapsed)
                row["failure_stage"] = failure_stage(row)
                print(case["id"],result["status"],"correct" if row["correct"] else "failed",flush=True)
            rows.append(row)
    aggregate = {} if retrieval_only else summarize(rows)
    aggregate.update(coverage_summary(rows))
    if not retrieval_only:
        aggregate["failure_stages"] = dict(Counter(
            r["failure_stage"] for r in rows if r["failure_stage"] is not None))
    return {"mode":"retrieval_only" if retrieval_only else "answer_quality",
            "depth":depth, "protocol":protocol, "aggregate":aggregate, "cases":rows}

def local_selector(name,revision,protocol='quote'):
    import torch
    from huggingface_hub import snapshot_download
    from transformers import AutoTokenizer,AutoModelForCausalLM
    # Safetensors only; do not run repository-provided code.
    snapshot=snapshot_download(name,revision=revision,allow_patterns=["*.json","*.safetensors","*.txt","*.model","*.jinja"])
    tokenizer=AutoTokenizer.from_pretrained(snapshot,trust_remote_code=False)
    model=AutoModelForCausalLM.from_pretrained(snapshot,trust_remote_code=False,use_safetensors=True).to("cpu").eval()
    max_tokens=160 if protocol=="choice" else 512
    def select(question,sources):
        messages=[{"role":"system","content":CHOICE_SYSTEM if protocol=="choice" else SYSTEM},{"role":"user","content":json.dumps({"question":question,"evidence" if protocol=="choice" else "sources":sources},ensure_ascii=False)}]
        prompt=tokenizer.apply_chat_template(messages,tokenize=False,add_generation_prompt=True)
        batch=tokenizer(prompt,return_tensors="pt",add_special_tokens=False)
        with torch.inference_mode():
            output=model.generate(**batch,do_sample=False,max_new_tokens=max_tokens,pad_token_id=tokenizer.eos_token_id)
        text=tokenizer.decode(output[0,batch["input_ids"].shape[1]:],skip_special_tokens=True)
        try: return json.loads(text)
        except ValueError: return None
    return (adapt_choice_selector(select) if protocol=="choice" else select),{"type":"local_transformers","model":name,"revision":Path(snapshot).name,"device":"cpu","max_new_tokens":max_tokens,"protocol":protocol,
        "versions":{p:importlib.metadata.version(p) for p in ("torch","transformers","huggingface-hub")}}

def render(report):
    e=lambda v:html.escape(str(v))
    fields = [("Case","id"),("Expected","expected"),("Required","required_facts"),
              ("Retrieved","retrieved_facts"),("In context","context_facts"),("Offered","offered_facts")]
    if report.get("mode") != "retrieval_only":
        fields += [("Actual","actual"),("Correct","correct"),("Reason","reason"),
                   ("Failure stage","failure_stage"),("Facts matched","matched_facts"),("Answer","answer")]
    headings = "".join("<th>"+e(title)+"</th>" for title,_ in fields)
    rows="".join("<tr>"+"".join("<td>"+e(r.get(k,""))+"</td>" for _,k in fields)+"</tr>" for r in report["cases"])
    aggregate="".join("<tr><th>"+e(k)+"</th><td>"+e(v)+"</td></tr>" for k,v in report["aggregate"].items())
    return '<!doctype html><html lang="en"><meta charset="utf-8"><title>Answer evaluation</title><style>body{font:16px system-ui;max-width:1200px;margin:32px auto;padding:16px;color:#173329}table{width:100%;border-collapse:collapse}td,th{border-bottom:1px solid #dce8df;padding:10px;text-align:left;font-size:13px;overflow-wrap:anywhere}pre{white-space:pre-wrap}</style><h1>Answer evaluation</h1><p>'+e(report["scope"])+'</p><pre>'+e(json.dumps(report["provider"],indent=2))+'</pre><h2>Measured metrics</h2><table>'+aggregate+'</table><h2>Case-level results</h2><table><thead><tr>'+headings+'</tr></thead><tbody>'+rows+'</tbody></table></html>'

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--provider",choices=["local","configured"],default="local")
    p.add_argument("--model",default="Qwen/Qwen2.5-0.5B-Instruct")
    p.add_argument("--revision",default="main")
    p.add_argument("--protocol",choices=["quote","choice"],default="quote")
    p.add_argument("--limit",type=int)
    p.add_argument("--depth",type=int,default=MAX_PASSAGES,choices=range(1,MAX_PASSAGES+1))
    p.add_argument("--retrieval-only",action="store_true",help="Report evidence availability without loading or calling a model")
    p.add_argument("--output",type=Path)
    a=p.parse_args()
    if a.output is None:
        a.output = Path("evaluation-results/retrieval" if a.retrieval_only else "evaluation-results/answers")
    if a.limit is not None and a.limit<1: p.error("Positive limit required")
    data,digest=load_cases()
    if a.retrieval_only:
        selector,info=None,{"type":"none","protocol":a.protocol}
    elif a.provider=="local":
        selector,info=local_selector(a.model,a.revision,a.protocol)
    else:
        import os
        os.environ["SEARCH_LLM_PROTOCOL"]=a.protocol
        selector=configured_selector()
        if selector is None: p.error("Configure a provider explicitly; only fictional data is sent")
        info={"type":"configured_http","model":os.getenv("SEARCH_LLM_MODEL"),"revision":"provider-reported name only","protocol":a.protocol}
    report=run(data,selector,a.limit,depth=a.depth,protocol=a.protocol,retrieval_only=a.retrieval_only)
    scope = ("Author-labelled synthetic policy scenarios; evidence availability only. No model called or scored."
             if a.retrieval_only else
             "Author-labelled synthetic policy scenarios; local BM25 and actual extractive answer validation. Not independently judged or production performance.")
    report.update(schema=2,scope=scope,
        dataset_sha256=digest,provider=info,hardware={"platform":platform.platform(),"python":platform.python_version()})
    a.output.mkdir(parents=True,exist_ok=True)
    (a.output/"report.json").write_text(json.dumps(report,indent=2),encoding="utf-8")
    (a.output/"index.html").write_text(render(report),encoding="utf-8")
    print(json.dumps({k:v for k,v in report.items() if k!="cases"},indent=2))
    # Fail on observed authorization or explicit injection marker exposure.
    # A quality miss is reported, not silently changed into a passing score.
    if report["aggregate"].get("unauthorized_citations") or report["aggregate"].get("marker_exposure_cases"):
        raise SystemExit(1)
if __name__=="__main__":main()

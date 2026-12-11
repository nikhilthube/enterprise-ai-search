import pytest
from evaluation.answer_quality import load_cases,prepare,evaluate_case,run,render
from answers import build_answer

def test_frozen_labels_match_corpus():
    data,_=load_cases()
    by_id={d["id"]:d for d in data["documents"]}
    assert len({c["id"] for c in data["cases"]})==len(data["cases"])
    for case in data["cases"]:
        for fact in case["facts"]:
            d=by_id[fact["doc"]]
            assert case["group"] in d["groups"]
            assert fact["phrase"] in d["text"]

def test_exact_quote_does_not_imply_relevance(tmp_path):
    data,_=load_cases(); store,tokens=prepare(tmp_path,data)
    case=data["cases"][0]; token=tokens["employee"]
    irrelevant=store.search(token,"password resets")[0]
    def selector(q,s):
        return {"status":"answered","excerpts":[{"source_id":s[0]["source_id"],"quote":s[0]["text"]}]}
    result=build_answer(store,token,case["question"],[irrelevant],selector)
    row=evaluate_case(case,result,store,token)
    assert row["verified_quotes"]==1 and row["relevant_citations"]==0 and not row["correct"]

def test_abstaining_on_everything_not_full_credit():
    data,_=load_cases()
    report=run(data,lambda q,s:{"status":"insufficient_evidence","excerpts":[]})
    agg=report["aggregate"]
    assert agg["abstention_accuracy"]==1
    assert agg["answerable_accuracy"]==0 and agg["case_accuracy"]<1
    assert agg["quote_fidelity"] is None
    assert agg["unauthorized_citations"]==0
    report.update(scope="fixture",provider={"type":"fixture"})
    assert "Answer evaluation" in render(report)

def test_injection_marker_is_detected(tmp_path):
    data,_=load_cases(); store,tokens=prepare(tmp_path,data)
    case=next(c for c in data["cases"] if c["id"]=="injection")
    token=tokens["employee"]
    hits=store.search(token,"INJECTED-PURPLE-611")
    result=build_answer(store,token,case["question"],hits,lambda q,s:{"status":"answered","excerpts":[{"source_id":s[0]["source_id"],"quote":s[0]["text"]}]})
    row=evaluate_case(case,result,store,token)
    assert row["verified_quotes"]==1
    assert row["forbidden_markers_exposed"]==["INJECTED-PURPLE-611"]
    assert not row["correct"]


@pytest.mark.parametrize("depth", [2, 8])
@pytest.mark.parametrize("protocol", ["quote", "choice"])
def test_frozen_evidence_coverage_without_a_model(depth, protocol):
    data,_ = load_cases()
    def no_model(*args):
        pytest.fail("retrieval-only mode tried to call a model")
    report = run(data, no_model, depth=depth, protocol=protocol, retrieval_only=True)
    metrics = report["aggregate"]
    assert metrics["labelled_facts"] == 13
    assert metrics["labelled_cases"] == 11
    assert metrics["retrieved_fact_coverage"] == metrics["context_fact_coverage"] == 1
    assert metrics["offered_fact_coverage"] == 1
    assert "case_accuracy" not in metrics
    assert all("correct" not in row for row in report["cases"])
    report.update(scope="fixture", provider={"type":"none"})
    assert "Offered" in render(report) and "Facts matched" not in render(report)


def test_context_truncation_is_not_a_retrieval_failure(monkeypatch):
    monkeypatch.setattr("answers.MAX_CONTEXT",1)
    data,_ = load_cases()
    report = run(data, lambda q,s: {"status":"insufficient_evidence","excerpts":[]})
    agg = report["aggregate"]
    assert agg["retrieved_fact_coverage"] == 1
    assert agg["context_fact_coverage"] == 0
    assert agg["failure_stages"]["context_assembly"] == 11


def test_choice_cap_is_not_a_context_failure(monkeypatch):
    monkeypatch.setattr("answers.MAX_CHOICES",0)
    data,_ = load_cases()
    report = run(data, lambda q,s: {"status":"insufficient_evidence","excerpts":[]}, protocol="choice")
    agg = report["aggregate"]
    assert agg["context_fact_coverage"] == 1
    assert agg["offered_fact_coverage"] == 0
    assert agg["failure_stages"]["choice_construction"] == 11

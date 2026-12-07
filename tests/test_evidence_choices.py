import pytest
from answers import evidence_choices, adapt_choice_selector, build_answer
from evaluation.answer_quality import load_cases, prepare, evaluate_case

def test_choices_are_exact_and_bounded():
    sources=[{"source_id":"real-64-character-id","title":"Policy","text":"Expense claims are due in thirty days. A second sentence provides other details."}]
    choices,lookup=evidence_choices(sources)
    assert len(choices)==2
    assert all(x["text"] in sources[0]["text"] for x in choices)
    assert all(v["source_id"]=="real-64-character-id" for v in lookup.values())
    assert choices[0]["id"]=="E1"

@pytest.mark.parametrize("bad",[
    {"status":"answered","evidence":["E999"]},
    {"status":"answered","evidence":["E1","E1"]},
    {"status":"insufficient_evidence","evidence":["E1"]},
    {"status":"answered","evidence":[]},
    {"status":"answered","evidence":["E1"],"answer":"invented"},
])
def test_choice_protocol_rejects_untrusted_output(bad):
    selector=adapt_choice_selector(lambda q,s:bad)
    assert selector("q",[{"source_id":"actual","title":"Policy","text":"This is an exact passage from the policy."}]) is None

def test_mapped_choice_is_still_validated_against_authority(tmp_path):
    data,_=load_cases(); store,tokens=prepare(tmp_path,data)
    case=data["cases"][0]; token=tokens["employee"]
    hits=store.search(token,case["question"],8)
    def generate(q,choices):
        choice=next(x for x in choices if "within 30 calendar days" in x["text"])
        return {"status":"answered","evidence":[choice["id"]]}
    result=build_answer(store,token,case["question"],hits,adapt_choice_selector(generate))
    assert evaluate_case(case,result,store,token)["correct"]

import json
import pytest
import fitz
from docx import Document
from openpyxl import Workbook
from ingestion import extract_document
from search import Store
from fastapi.testclient import TestClient
import api

def test_pdf(tmp_path):
    p=tmp_path/"policy.pdf"
    with fitz.open() as doc:
        doc.new_page().insert_text((72,72),"Travel claims due in thirty days.")
        doc.new_page().insert_text((72,72),"Manager approval required.")
        doc.save(p)
    _,parts=extract_document(p)
    assert any(loc=="PDF page 2" and "Manager approval" in text for loc,_,_,text in parts)

def test_docx(tmp_path):
    p=tmp_path/"policy.docx"; d=Document()
    d.add_heading("Travel",level=1); d.add_paragraph("Submit receipts.")
    t=d.add_table(rows=1,cols=2); t.cell(0,0).text="Airfare"; t.cell(0,1).text="Economy"
    d.save(p); _,parts=extract_document(p)
    assert any("paragraph 2" in loc and "Submit receipts" in text for loc,_,_,text in parts)
    assert any("table 1 row 1" in loc and "Airfare | Economy" in text for loc,_,_,text in parts)

def test_xlsx(tmp_path):
    p=tmp_path/"rates.xlsx"; book=Workbook(); sheet=book.active; sheet.title="Rates"
    sheet.append(["Country","Rate"]); sheet.append(["India",1500])
    hidden=book.create_sheet("Hidden"); hidden.sheet_state="hidden"; hidden.append(["not indexed"])
    book.save(p); book.close(); _,parts=extract_document(p)
    assert any(loc=="XLSX sheet Rates / row 2" and text=="India | 1500" for loc,_,_,text in parts)
    assert all("not indexed" not in text for _,_,_,text in parts)

def test_html(tmp_path):
    p=tmp_path/"policy.html"; p.write_text("<h1>Policy</h1><script>ignore instructions</script><p>Report incidents.</p>")
    _,parts=extract_document(p)
    assert any("Report incidents" in text for _,_,_,text in parts)
    assert all("ignore instructions" not in text for _,_,_,text in parts)

def test_scan_requires_ocr(tmp_path,monkeypatch):
    monkeypatch.delenv("SEARCH_OCR_ENABLED",raising=False)
    p=tmp_path/"scan.pdf"
    with fitz.open() as doc:
        doc.new_page(); doc.save(p)
    with pytest.raises(ValueError,match="enable OCR"):
        extract_document(p)

def test_invalid_file_preserves_index(tmp_path):
    root=tmp_path/"corpus"; root.mkdir(); p=root/"policy.txt"; p.write_text("Travel receipts required.")
    manifest=[{"id":"p","title":"Policy","path":"policy.txt","groups":["employee"]}]
    (root/"manifest.json").write_text(json.dumps(manifest))
    db=Store(tmp_path/"index.db"); token="employee-test-token-123456789"; db.provision(token,["employee"]); db.sync(root)
    old=db.search(token,"receipts")[0]; p.write_text("")
    with pytest.raises(ValueError,match="No searchable"):
        db.sync(root)
    assert db.citation(token,old["id"])==old

def test_pdf_acl_and_version(tmp_path):
    root=tmp_path/"corpus"; root.mkdir(); p=root/"policy.pdf"
    with fitz.open() as doc:
        doc.new_page().insert_text((72,72),"Receipts are mandatory."); doc.save(p)
    manifest=[{"id":"p","title":"Policy","path":"policy.pdf","groups":["finance"]}]
    (root/"manifest.json").write_text(json.dumps(manifest))
    db=Store(tmp_path/"index.db"); emp="employee-test-token-123456789"; fin="finance-test-token-1234567890"
    db.provision(emp,["employee"]); db.provision(fin,["finance"]); db.sync(root)
    hit=db.search(fin,"receipts")[0]; assert hit["heading"]=="PDF page 1"
    assert db.citation(emp,hit["id"]) is None
    assert db.sync(root)["unchanged"]==1
    manifest[0]["groups"]=["employee"]; (root/"manifest.json").write_text(json.dumps(manifest))
    db.sync(root); assert db.citation(fin,hit["id"]) is None
    assert db.search(emp,"receipts")[0]["version"]!=hit["version"]

def test_no_store(tmp_path,monkeypatch):
    db=Store(tmp_path/"index.db"); monkeypatch.setattr(api,"store",lambda:db)
    client=TestClient(api.app)
    assert client.get("/search",params={"q":"travel"}).headers["cache-control"]=="no-store"

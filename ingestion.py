"""Local document parsers with explicit source locations and size limits."""
from hashlib import sha256
from html.parser import HTMLParser
from io import BytesIO
import os
import subprocess
from zipfile import ZipFile

REVISION = "structured-v1"
SUPPORTED = {".md", ".txt", ".pdf", ".docx", ".xlsx", ".html", ".htm"}
MAX_BYTES = 15 * 1024 * 1024
MAX_CHARS = 2_000_000

def lines(text, heading="Document"):
    for i, line in enumerate(text.splitlines(),1):
        if line.startswith("#"):
            heading = line.strip("# ").strip() or "Document"
        elif line.strip():
            yield heading,i,i,line

def check_zip(raw):
    with ZipFile(BytesIO(raw)) as z:
        entries=z.infolist()
        if len(entries)>5000 or sum(e.file_size for e in entries)>100*1024*1024:
            raise ValueError("Office archive exceeds expansion limits")
        if any(e.flag_bits & 1 for e in entries):
            raise ValueError("Encrypted Office archive")

class HTMLText(HTMLParser):
    blocked={"script","style","template","noscript"}
    blocks={"p","div","section","article","li","tr","br","h1","h2","h3","h4","h5","h6"}
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.skip=[]
        self.parts=[]
    def handle_starttag(self,tag,attrs):
        if tag in self.blocked:
            self.skip.append(tag)
        elif not self.skip and tag in self.blocks:
            self.parts.append("\n")
    def handle_endtag(self,tag):
        if self.skip:
            if tag==self.skip[-1]:
                self.skip.pop()
        elif tag in self.blocks:
            self.parts.append("\n")
        elif tag in {"td","th"}:
            self.parts.append(" | ")
    def handle_data(self,data):
        if not self.skip:
            self.parts.append(data)

def html(raw):
    parser=HTMLText()
    parser.feed(raw.decode("utf-8"))
    parser.close()
    yield from lines("".join(parser.parts),"HTML extracted text")

def pdf(raw):
    import fitz
    with fitz.open(stream=raw,filetype="pdf") as doc:
        if doc.needs_pass or len(doc)>250:
            raise ValueError("Encrypted PDF or page limit exceeded")
        for page in doc:
            location=f"PDF page {page.number+1}"
            text=page.get_text("text",sort=True)
            if not text.strip():
                if os.getenv("SEARCH_OCR_ENABLED")!="1":
                    raise ValueError(f"{location} has no extractable text; enable OCR")
                scale=min(2,2000/max(page.rect.width,page.rect.height,1))
                pix=page.get_pixmap(matrix=fitz.Matrix(scale,scale),alpha=False)
                try:
                    proc=subprocess.run(["tesseract","stdin","stdout","-l","eng"],input=pix.tobytes("png"),capture_output=True,timeout=45,check=True)
                except (OSError,subprocess.SubprocessError) as exc:
                    raise ValueError(f"OCR failed at {location}") from exc
                text=proc.stdout.decode("utf-8",errors="replace")
            for i,line in enumerate(text.splitlines(),1):
                if line.strip():
                    yield location,i,i,line

def word(raw):
    from docx import Document
    from docx.table import Table
    from docx.text.paragraph import Paragraph
    from docx.oxml.ns import qn
    check_zip(raw)
    doc=Document(BytesIO(raw)); heading="Document"; pnum=tnum=0
    for element in doc.element.body.iterchildren():
        if element.tag==qn("w:p"):
            pnum+=1
            p=Paragraph(element,doc)
            if p.style and p.style.name.startswith("Heading") and p.text.strip():
                heading=p.text.strip()
            if p.text.strip():
                yield f"DOCX {heading} / paragraph {pnum}",pnum,pnum,p.text
        elif element.tag==qn("w:tbl"):
            tnum+=1
            for i,row in enumerate(Table(element,doc).rows,1):
                values=[cell.text.strip() for cell in row.cells]
                if any(values):
                    yield f"DOCX {heading} / table {tnum} row {i}",i,i," | ".join(values)

def excel(raw):
    from openpyxl import load_workbook
    check_zip(raw)
    book=load_workbook(BytesIO(raw),read_only=True,data_only=False,keep_links=False)
    try:
        total=0
        for sheet in book.worksheets:
            if sheet.sheet_state!="visible":
                continue
            if (sheet.max_column or 0)>256 or (sheet.max_row or 0)>20000:
                raise ValueError("Worksheet dimensions exceed limit")
            for i,row in enumerate(sheet.iter_rows(max_col=min(sheet.max_column or 256,256),values_only=True),1):
                total+=1
                if total>20000:
                    raise ValueError("Workbook row limit exceeded")
                values=[str(v) if v is not None else "" for v in row]
                while values and not values[-1]:
                    values.pop()
                if any(values):
                    yield f"XLSX sheet {sheet.title} / row {i}",i,i," | ".join(values)
    finally:
        book.close()

def extract_document(path):
    suffix=path.suffix.lower()
    if suffix not in SUPPORTED:
        raise ValueError("Unsupported format")
    with path.open("rb") as stream:
        raw=stream.read(MAX_BYTES+1)
    if len(raw)>MAX_BYTES:
        raise ValueError("Document exceeds size limit")
    if suffix in {".md",".txt"}:
        segments=lines(raw.decode("utf-8"))
    else:
        segments={".pdf":pdf,".docx":word,".xlsx":excel,".html":html,".htm":html}[suffix](raw)
    output=[]; count=0
    for location,start,end,text in segments:
        count+=len(text)
        if count>MAX_CHARS:
            raise ValueError("Document exceeds extracted text limit")
        words=text.split()
        for i in range(0,len(words),180):
            output.append((location,start,end," ".join(words[i:i+180])))
    if not output:
        raise ValueError("No searchable document content")
    return sha256(raw).hexdigest(),output

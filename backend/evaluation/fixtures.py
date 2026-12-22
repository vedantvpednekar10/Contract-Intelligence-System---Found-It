"""Synthetic fixtures. Fact IDs are logical page indices, zero-based."""
import json
from pathlib import Path
import pymupdf as fitz

ROOT = Path(__file__).resolve().parent
# Subject, direct label, alternative wording. Values are unique within a file.
profiles = [
 ("Employment agreement", "notice period|days before resignation", "annual leave|paid holiday allowance", "expense ceiling|spending limit", "probation|trial period", "severance|exit compensation"),
 ("Non-disclosure agreement", "confidentiality term|duration of secrecy", "return deadline|time to hand back records", "disclosure penalty|cost of leaking information", "audit window|inspection period", "breach reporting deadline|time to report a leak"),
 ("Hosting SLA", "support response time|wait for help", "restoration deadline|time until recovery", "monthly fee|recurring cost", "backup retention|how long copies are kept", "service credit|compensation for downtime"),
 ("Candidate resume", "project duration|time spent on the project", "internship length|time as a trainee", "managed budget|funds under supervision", "teaching experience|time spent instructing", "mentorship time|time coaching others"),
 ("Supply terms", "delivery deadline|shipping lead time", "return period|time to send products back", "freight charge|cost of shipping", "inspection window|time to check goods", "replacement time|wait for a substitute"),
 ("Office lease", "vacancy notice|warning before moving out", "grace period|extra time to pay", "monthly rent|cost per month", "repair deadline|time to fix defects", "deposit release time|wait for a refund"),
 ("Support rate schedule", "onboarding time|time to get started", "cancellation notice|warning to end service", "activation fee|setup cost", "log retention|how long logs are kept", "refund deadline|time to repay"),
 ("Scanned maintenance annex", "repair time|time to fix a fault", "maintenance interval|gap between visits", "parts allowance|budget for components", "warranty period|duration of cover", "response deadline|wait for contact"),
 ("Training contract", "course duration|length of classes", "withdrawal notice|warning before leaving", "tuition fee|cost of instruction", "access period|time to view lessons", "refund period|time to repay students"),
 ("Logistics schedule", "dispatch time|wait for shipment", "storage term|how long stock is kept", "handling fee|cost of handling", "claim window|time to complain", "reimbursement period|time to receive payment"),
]
def build(i):
    name,*fields=profiles[i]
    labels,aliases=zip(*(f.split("|") for f in fields))
    days=[30,18,7,45,12,65,21,90,14,36]
    vals=[str(n+i*3) for n in days]
    vals[2]=str(780+i*61)
    attrs=[*labels,"renewal window","record retention","approval deadline","priority exception","escalation window"]
    units=["days"]*10
    units[2]="USD"
    if i==3:
        attrs[5:]=["volunteering time","research experience","certification course","accelerated project","leadership workshop"]
    facts=[f"The {label} is {v} {unit}." for label,v,unit in zip(attrs,vals,units)]
    facts[8]=f"For priority cases only, the {labels[0]} is {vals[8]} days."
    facts[0]=f"The standard {labels[0]} is {vals[0]} days."
    pages=[]
    doc=fitz.open()
    for j,fact in enumerate(facts):
        page=doc.new_page(width=600,height=780)
        page.insert_text((42,48),f"{name} / Section {j+1}",fontsize=15)
        x=310 if i==5 and j%2 else 42
        y=148
        scan=i==7 and j in (0,2,4,8)
        table=i in (6,9)
        if x>100:
            page.insert_text((42,y),"Column A: administrative notes.",fontsize=10)
        if table:
            page.draw_rect((35,110,562,178))
            page.draw_line((35,132),(562,132))
            page.insert_text((42,126),"Schedule                         Applicable terms",fontsize=10)
        lines=[fact]
        if len(fact)>43 or x>100:
            words=fact.split()
            lines=[" ".join(words[:4])," ".join(words[4:])]
        boxes=[]
        for k,line in enumerate(lines):
            baseline=y+16*k
            page.insert_text((x,baseline),line,fontsize=10)
            pos=x
            for token in line.split():
                width=fitz.get_text_length(token,fontsize=10)
                boxes.append([token,pos,baseline-10.75,pos+width,baseline+2.99])
                pos+=width+fitz.get_text_length(" ",fontsize=10)
        page.insert_text((42,230),"Archive copy. Values in a prior draft are obsolete.",fontsize=10)
        page.insert_text((42,252),f"Reference code: DOC{i}X{j}. Review by the records team.",fontsize=10)
        if i==4 and j in (1,3,5): page.set_rotation(90)
        if scan:
            pix=page.get_pixmap(matrix=fitz.Matrix(1.5,1.5))
            doc.delete_page(j)
            page=doc.new_page(width=600,height=780)
            page.insert_image(page.rect,pixmap=pix)
        pages.append(dict(page=j+1,section=j+1,text=fact,boxes=boxes,rotation=page.rotation,scan=scan))
    cases=[]
    def add(kind,q,*indices):
        cases.append(dict(id=f"D{i+1:02}-{len(cases)+1:02}",kind=kind,query=q,
            gold=[j+1 for j in indices],values=[vals[j] for j in indices],
            reference=" ".join(facts[j] for j in indices) or "Insufficient evidence",abstain=not indices))
    for j in range(4):
        add("direct",f"What is the {'standard ' if not j else ''}{labels[j]}?",j)
    for j in (1,2,3,4):
        add("paraphrase",f"What does this say about the {aliases[j]}?",j)
    for j in (4,5,6):add("phrase",attrs[j],j)
    for a,b in ((1,3),(2,4),(5,7)):add("multi",f"Give both the {attrs[a]} and the {attrs[b]}.",a,b)
    for topic in ["parking permit price","name of the insurer","meal voucher amount","patent registration date"][:4 if i>=8 else 3 if i==6 else 2]:
        add("unsupported",f"What is the {topic}?")
    add("edge",f"What is the {labels[0]} for priority cases only?",8)
    if i!=7:
        add("edge",f"Compare the standard and priority {labels[0]}.",0,8)
    if i not in (6,7):
        add("edge",f"Under section 10 what is the {attrs[9]}?",9)
    if i>=8:
        for j in (1,2,3,5):add("edge",f"Which value applies under section {j+1} for {attrs[j]}?",j)
    return dict(name=name,split="dev" if i<8 else "holdout",pages=pages,cases=cases),doc.tobytes()

if __name__=="__main__":
    from collections import Counter
    docs=[build(i)[0] for i in range(10)]
    print(Counter(c["kind"] for d in docs for c in d["cases"]))
    assert sum(len(d["cases"]) for d in docs[:8])==150
    assert sum(len(d["cases"]) for d in docs[8:])==50
    (ROOT/"gold.json").write_text(json.dumps(docs,indent=1))

"""Second-round independent test. A failing test here shows a real problem; do not weaken it to pass.

Everything here is SYNTHETIC: made-up documents and made-up reader mistakes. It is not a Patram result.
Run "python tests/test_adversarial_round2.py 500" to print the measured numbers.
"""
import random
import sys
from collections import Counter
from decimal import Decimal
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import pytest

from conftest import FakeReader, png
from kasauti import tools
from kasauti.investigator import investigate
from kasauti.models import Document, Field, Reading, Relation
from kasauti.records import Record

DOC = Document.from_bytes("t.png", png())


def F(key, value, kind="number", i=0, label=None, box="auto"):
    label = label or key.replace("_", " ").title()
    if box == "auto":
        box = (0.1, i / 50, 0.3, i / 50 + 0.015)
    return Field(key, label, value, kind, f"{label}: {value}", box)


def run(fields, rels=(), records=None, close=None):
    reading = Reading("T", "", tuple(fields), tuple(Relation(t, tuple(k)) for t, *k in rels))
    return investigate(DOC, FakeReader(reading, close), records=records)


def by_label(result):
    return {f["label"]: f for f in result["findings"]}


def sheet(name, roll, total):
    return [F("name", name, "name", 0), F("roll_number", roll, "id", 1), F("total_marks", total, "number", 2)]


# --- clean synthetic documents ---
def doc(rows, rels=(), records=None, expect=()):
    """rows: (key, label, value, kind). One printed line each, separate boxes."""
    fields=[Field(k,l,v,kd,f"{l} {v}",(0.1,0.03*i+0.02,0.6,0.03*i+0.04)) for i,(k,l,v,kd) in enumerate(rows)]
    return fields,[(t,*ks) for t,*ks in rels],records,set(expect)

N="number"
def bill(items, last_label, extra=None):
    rows=[(f"i{n}",l,v,N) for n,(l,v) in enumerate(items)]
    from decimal import Decimal
    total=sum(Decimal(v.replace(",","")) for _,v in items)
    rows.append(("t",last_label,f"{total:,}",N))
    keys=[r[0] for r in rows]
    return doc(rows,[("sum",*keys)],expect=keys)

def marks(subjects,total_label,name,roll,typed_name,maxv=True,hindi=False,extra=()):
    rows=[("name","Name" if not hindi else "नाम",name,"name"),("roll_number","Roll No." if not hindi else "अनुक्रमांक",roll,"id")]
    rels=[]
    for n,(l,v) in enumerate(subjects):
        rows.append((f"s{n}",l,v,N))
        if maxv:
            rows.append((f"x{n}",f"{l} Max Marks","100",N)); rels.append(("max",f"s{n}",f"x{n}"))
    total=str(sum(int(v) for _,v in subjects if v.isdigit()))
    rows.append(("total_marks",total_label,total,N))
    parts=[f"s{n}" for n in range(len(subjects))]
    rels.append(("sum",*parts,"total_marks"))
    typed=[Record(roll,typed_name,total),Record("999","Someone Else","10")]
    # evidence: the typed file (name, roll, total) and the printed sum (parts, total)
    expect={"name","roll_number","total_marks"}
    if all(v.isdigit() for _,v in subjects): expect|=set(parts)
    return doc(rows,rels,typed,expect)

DOCS={
"grocery bill": bill([("Rice 5kg","420"),("Sugar 2kg","96"),("Oil 1L","165")],"Total"),
"restaurant bill": doc([("a","Paneer Tikka","280",N),("b","Naan x4","160",N),("s","Sub Total","440",N),("c","CGST 2.5%","11.00",N),("g","SGST 2.5%","11.00",N),("t","Grand Total","462.00",N)],
      [("sum","a","b","s"),("sum","s","c","g","t")],expect="abscgt"),
"electricity bill": bill([("Energy charges","1,240.50"),("Fixed charges","110.00"),("Electricity duty","67.53")],"Amount Payable"),
"hotel bill": bill([("Room charges","3,500"),("Food","860"),("Laundry","240")],"Total Amount"),
"shop bill, discount printed positive": doc([("s","Subtotal","2,000",N),("d","Discount","200",N),("t","Total","1,800",N)],[("sum","s","d","t")],expect="sdt"),
"bill, round off listed": doc([("s","Subtotal","845",N),("g","GST","152.10",N),("r","Round off","-0.10",N),("t","Grand Total","997",N)],[("sum","s","g","r","t")],expect="sgrt"),
"bill, total rounded silently": doc([("s","Subtotal","845",N),("g","GST","152.10",N),("t","Grand Total","997",N)],[("sum","s","g","t")],expect="sgt"),
"stationery invoice (Net Amount)": bill([("Notebooks","600"),("Pens","150"),("Files","90")],"Net Amount"),
"tailor bill (Amount Due)": bill([("Stitching","900"),("Cloth","1,100")],"Amount Due"),
"school mark sheet": marks([("English","78"),("Hindi","81"),("Maths","92"),("Science","74"),("Social","69")],"Total","Asha Verma","14","Asha Verma"),
"mark sheet (Marks Obtained)": marks([("English","66"),("Maths","71"),("Physics","58")],"Marks Obtained","Rohan Das","22","Rohan Das"),
"mark sheet (Total out of 300)": marks([("English","66"),("Maths","71"),("Physics","58")],"Total (out of 300)","Neha Singh","23","Neha Singh"),
"mark sheet Hindi": marks([("हिन्दी","७८"),("गणित","८१"),("विज्ञान","६५")],"कुल अंक","सुनीता देवी","7","सुनीता देवी",hindi=True),
"mark sheet, one absent": marks([("English","66"),("Maths","AB"),("Physics","58")],"Total","Imran Khan","31","Imran Khan"),
"mark sheet Hindi paper, English typed": marks([("गणित","81"),("विज्ञान","65")],"कुल अंक","अमित कुमार","8","Amit Kumar",hindi=True),
"mark sheet, initial on paper": marks([("Maths","81"),("Science","65")],"Total","A. Verma","9","Asha Verma"),
"mark sheet, name order swapped": marks([("Maths","81"),("Science","65")],"Total","R. Priya","10","Priya R"),
"salary slip": doc([("b","Basic","30,000",N),("h","HRA","12,000",N),("da","DA","3,000",N),("gr","Gross Salary","45,000",N),("pf","PF","3,600",N),("tx","Income Tax","1,400",N),("td","Total Deductions","5,000",N),("net","Net Salary","40,000",N)],
      [("sum","b","h","da","gr"),("sum","pf","tx","td")],expect=["b","h","da","gr","pf","tx","td"]),
"salary slip (Total Earnings, Net Pay)": doc([("b","Basic Pay","22,000",N),("h","Allowances","8,000",N),("e","Total Earnings","30,000",N),("pf","Provident Fund","2,640",N),("net","Net Pay","27,360",N)],
      [("sum","b","h","e")],expect=["b","h","e"]),
"letter, date and ref in words": doc([("d1","Date","3 March 2026","date"),("d2","Letter dated","3 March 2026","date"),("r1","Ref No","AC/2026/114","id"),("r2","Reference number","AC/2026/114","id"),("p","Recipient","The Principal","text")],
      [("same","d1","d2"),("same","r1","r2")],expect=["d1","d2","r1","r2"]),
"letter, numeric date twice": doc([("d1","Date","05/03/2026","date"),("d2","Letter dated","05/03/2026","date")],[("same","d1","d2")],expect=["d1","d2"]),
"rent agreement": doc([("o1","Owner","Suresh Patil","name"),("o2","Signed by Owner","Suresh Patil","name"),("t1","Tenant","Kavita Nair","name"),("t2","Signed by Tenant","Kavita Nair","name"),
      ("r1","Monthly rent","15,000",N),("r2","Rent","15,000",N),("dep","Security deposit","45,000",N),("st","Start date","01/04/2026","date"),("en","End date","28/02/2027","date")],
      [("same","o1","o2"),("same","t1","t2"),("same","r1","r2"),("order","st","en")],expect=["o1","o2","t1","t2","r1","r2"]),
"service agreement": doc([("a1","Contract value","2,50,000",N),("a2","Total contract value","2,50,000",N),("c1","Contractor","M/s Greenline Services","name"),("c2","For the contractor","Greenline Services","name"),("d","Agreement date","12 June 2026","date")],
      [("same","a1","a2"),("same","c1","c2")],expect=["a1","a2","c1","c2"]),
"certificate with age": doc([("n1","Name","Meera Joshi","name"),("n2","Certifies that","Meera Joshi","name"),("dob","Date of birth","14 May 2003","date"),("g","Graduation date","30 June 2024","date"),("c","Certificate no.","NI-20418","id")],
      [("same","n1","n2"),("age","dob","g")],expect=["n1","n2"]),
"degree certificate, single mentions": doc([("n","Name","Farhan Ali","name"),("deg","Degree","Bachelor of Science","text"),("d","Date","21 July 2025","date")],expect=[]),
"notice": doc([("s","Subject","Holiday on Friday","text"),("d","Date","18 August 2026","date")],expect=[]),
"fee receipt": bill([("Tuition fee","18,000"),("Lab fee","2,500"),("Library fee","500")],"Total Fees"),
"travel claim": bill([("Train fare","1,450"),("Taxi","620"),("Meals","380")],"Total Claim"),
"purchase order": doc([("a","Chairs","12,000",N),("b","Tables","18,000",N),("g","GST 18%","5,400",N),("t","Total Payable","35,400",N)],[("sum","a","b","g","t")],expect="abgt"),
"attendance certificate": doc([("p","Days present","182",N),("a","Days absent","18",N),("t","Total working days","200",N),("n","Student","Divya Menon","name")],[("sum","p","a","t")],expect="pat"),
"donation receipt": doc([("a1","Amount","5,001",N),("a2","Received with thanks amount","5,001",N),("n","Donor","Harish Rao","name")],[("same","a1","a2")],expect=["a1","a2"]),
"bill with quantity x rate": bill([("Cement 10 bags","3,800"),("Sand","2,200"),("Transport","700")],"TOTAL"),
}

def evaluate(verbose=True):
    tally=Counter(); bad_docs={}
    for title,(fields,rels,records,expect) in DOCS.items():
        res=run(fields,rels,records=records)
        lab={f.label:f.key for f in fields}
        status={}
        # a grouped finding stands for all its mentions
        for f in res["findings"]:
            problem = any(s["result"]=="disagrees" for s in f["steps"])
            texts={p["text"] for p in f["proof"]}
            ks=[x.key for x in fields if x.quote in texts] or [lab[f["label"]]]
            for k in ks: status[k]=(f["status"],problem,f["reason"])
        notes=[]
        for x in fields:
            st,problem,reason=status[x.key]
            tally["values"]+=1
            if problem: tally["called a problem"]+=1; notes.append(f"PROBLEM {x.label}={x.value}: {reason[:120]}")
            if x.key in expect:
                tally["with evidence"]+=1
                if st=="accept": tally["accepted with evidence"]+=1
                elif not problem: tally["unchecked despite evidence"]+=1; notes.append(f"UNCHECKED {x.label}={x.value}")
                else: tally["evidence but called problem"]+=1
            elif st=="accept": tally["accepted w/o listed evidence"]+=1
        tally["docs"]+=1
        if any(n.startswith("PROBLEM") for n in notes): tally["docs with a false problem"]+=1
        if expect and not any(status[k][0]=="accept" for k in expect): tally["docs with nothing accepted despite evidence"]+=1
        if notes: bad_docs[title]=notes
    return tally,bad_docs


# --- seeded random study ---

FIRST="Asha Ravi Meena Arjun Kavya Imran Neha Rohan Divya Farhan Sunita Amit Pooja Kiran Manoj".split()
LAST="Verma Kumar Nair Singh Das Khan Patil Rao Gupta Iyer".split()

def misnum(rng,v):
    while True:
        s=list(v); d=[i for i,c in enumerate(s) if c.isdigit()]
        how=rng.choice(["sub","sub","sub","drop","swap","add"]); i=rng.choice(d)
        if how=="sub": s[i]=rng.choice([c for c in "0123456789" if c!=s[i]])
        elif how=="drop" and len(d)>1: del s[i]
        elif how=="swap" and len(d)>1:
            j=rng.choice(d); s[i],s[j]=s[j],s[i]
        elif how=="add": s.insert(i,rng.choice("0123456789"))
        out="".join(s)
        if tools.parse_number(out) is not None and tools.parse_number(out)!=tools.parse_number(v): return out
def misname(rng,v):
    while True:
        i=rng.randrange(len(v))
        if v[i]==" ": continue
        out=v[:i]+rng.choice("aeinrst")+v[i+1:]
        if out.lower()!=v.lower(): return out

def marksheet(rng):
    names=[f"{rng.choice(FIRST)} {rng.choice(LAST)}" for _ in range(30)]
    subs=[str(rng.randint(20,99)) for _ in range(5)]
    truth={"name":names[0],"roll_number":str(rng.randint(1,30))}
    truth.update({f"s{i}":v for i,v in enumerate(subs)}); truth["total_marks"]=str(sum(map(int,subs)))
    typed=[]
    for r in range(1,31):
        if str(r)==truth["roll_number"]: typed.append(Record(str(r),truth["name"],truth["total_marks"]))
        else: typed.append(Record(str(r),names[r-1] if r>1 else names[1],str(rng.randint(100,490))))
    for i in range(5): truth[f"x{i}"]="100"
    rels=[("sum",*[f"s{i}" for i in range(5)],"total_marks")]+[("max",f"s{i}",f"x{i}") for i in range(5)]
    errable=["name","roll_number","total_marks"]+[f"s{i}" for i in range(5)]
    return truth,rels,typed,errable
def bill(rng):
    n=rng.randint(2,6)
    items=[Decimal(rng.randint(50,9000)) for _ in range(n)]
    sub=sum(items); tax=(sub*Decimal("0.09")).quantize(Decimal("0.01"))
    truth={f"i{i}":f"{v:,}" for i,v in enumerate(items)}
    truth.update(sub=f"{sub:,}",c=f"{tax:,}",g=f"{tax:,}",t=f"{sub+2*tax:,}")
    rels=[("sum",*[f"i{i}" for i in range(n)],"sub"),("sum","sub","c","g","t")]
    return truth,rels,None,list(truth)
LABEL={"sub":"Subtotal","t":"Grand Total","c":"CGST","g":"SGST","total_marks":"Total","name":"Name","roll_number":"Roll Number"}

def one(rng,make,nerr,cancel=False,typo=False,p_fix=0.7,p_same=0.97):
    truth,rels,typed,errable=make(rng)
    read=dict(truth)
    if cancel:
        parts=[k for k in errable if k.startswith(("s","i")) and k!="sub"]
        while True:
            a,b=rng.sample(parts,2); d=rng.randint(1,9)
            x,y=tools.parse_number(truth[a])+d,tools.parse_number(truth[b])-d
            if y>=0 and x<=99999 and (make is bill or x<=100): break
        read[a],read[b]=str(x),str(y)
    else:
        for k in rng.sample(errable,nerr):
            read[k]=(misname(rng,truth[k]) if k=="name" else misnum(rng,truth[k]))
    typo_done=None
    if typo and typed:
        i=next(i for i,r in enumerate(typed) if r.roll_number==truth["roll_number"])
        typo_done=misnum(rng,typed[i].marks); typed[i]=Record(typed[i].roll_number,typed[i].name,typo_done)
    wrong={k for k in truth if read[k]!=truth[k]}
    fields=[]
    for i,(k,v) in enumerate(read.items()):
        label=LABEL.get(k,("Max " if k[0]=="x" else "Item " if k[0]=="i" else "Subject ")+k[1:])
        kind="name" if k=="name" else "id" if k=="roll_number" else "number"
        fields.append(Field(k,label,v,kind,f"{label}: {v}",(0.1,i*0.03+0.02,0.6,i*0.03+0.04)))
    close={}
    for k in truth:
        u=rng.random()
        if k in wrong: close[k]=truth[k] if u<p_fix else read[k]
        elif u<p_same: close[k]=truth[k]
        else: close[k]=misname(rng,truth[k]) if k=="name" else misnum(rng,truth[k])
    res=run(fields,rels,records=typed,close=close)
    return truth,read,wrong,typo_done,fields,res

def study(make,n,nerr,seed,**kw):
    rng=random.Random(seed); c=Counter(); examples=[]
    for trial in range(n):
        truth,read,wrong,typo,fields,res=one(rng,make,nerr,**kw)
        by={f.label:f.key for f in fields}; st={}
        for f in res["findings"]:
            texts={p["text"] for p in f["proof"]}
            ks=[x.key for x in fields if x.quote in texts] or [by[f["label"]]]
            flag=any(s["result"]=="disagrees" for s in f["steps"])
            for k in ks: st[k]=(f["status"],flag)
            s=f["suggestion"]
            if s:
                if s["target"]=="Typed file":
                    good=s["to"]==truth["total_marks"] and typo is not None
                else:
                    k=by[s["target"]]; good=k in wrong and tools.same_value("number",s["to"],truth[k]) is True
                c["sugg_good" if good else "sugg_harmful"]+=1
                if not good and len(examples)<4: examples.append(("sugg",trial,s,{k:(truth[k],read[k]) for k in wrong},typo))
        c["docs"]+=1; c["values"]+=len(truth); c["wrong"]+=len(wrong)
        acc=[k for k in st if st[k][0]=="accept"]
        c["accepted"]+=len(acc)
        wa=[k for k in wrong if st[k][0]=="accept"]
        c["wrong_accept"]+=len(wa)
        if wa:
            c["docs_wrong_accept"]+=1
            if len(examples)<4: examples.append(("accept",trial,{k:(truth[k],read[k]) for k in wrong}))
        c["wrong_flagged"]+=sum(st[k][1] for k in wrong)
        if wrong and any(f for _,f in st.values()): c["err_docs_with_problem"]+=1
        if wrong: c["err_docs"]+=1
        good_flag=sum(st[k][1] for k in truth if k not in wrong)
        c["correct_flagged"]+=good_flag
        if not wrong and typo is None and good_flag: c["clean_docs_flagged"]+=1
        if typo is not None:
            c["typos"]+=1; c["typos_caught"]+=st["total_marks"][1]
    return c,examples



# --- wrong accepts ---

@pytest.mark.parametrize("real_row_name", ["Kumar Amit", "AmitKumar", "Amit Kumar S"])
def test_misread_roll_number_is_not_accepted_when_two_rows_may_share_the_name(real_row_name):
    """The paper is roll 12. It was misread as 21, another student whose name is typed the same."""
    fields = sheet("Amit Kumar", "21", "72") + [F("a", "40", i=3, label="Maths"), F("b", "32", i=4, label="Science")]
    records = [Record("12", real_row_name, "72"), Record("21", "Amit Kumar", "27")]
    found = by_label(run(fields, [("sum", "a", "b", "total_marks")], records))
    assert found["Roll Number"]["status"] != "accept"
    assert found["Total Marks"]["suggestion"] is None  # it would overwrite the other student's mark


@pytest.mark.parametrize("placeholder", ["illegible", "[unreadable]", "------"])
def test_a_placeholder_read_twice_is_not_accepted(placeholder):
    fields = [F("a", placeholder, "text", 1, label="Date"), F("b", placeholder, "text", 2, label="Due date")]
    assert all(f["status"] != "accept" for f in run(fields, [("same", "a", "b")])["findings"])


# --- clean documents must not be called wrong ---

@pytest.mark.parametrize("title", DOCS)
def test_clean_document_is_not_called_wrong(title):
    fields, relations, records, _ = DOCS[title]
    steps = [s for f in run(fields, relations, records)["findings"] for s in f["steps"]]
    assert not [s["detail"] for s in steps if s["result"] == "disagrees"]


# --- clean documents should be accepted where real evidence exists ---

@pytest.mark.parametrize("label", ["Marks Obtained", "Total (out of 100)", "Net Amount", "Amount Due", "Net Salary"])
def test_ordinary_total_labels_are_checked(label):
    fields = [F("a", "40", i=1, label="Item A"), F("b", "32", i=2, label="Item B"), F("t", "72", i=3, label=label)]
    assert run(fields, [("sum", "a", "b", "t")])["counts"]["accept"] == 3


def test_the_same_numeric_date_printed_twice_is_checked():
    fields = [F("a", "05/03/2026", "date", 1, label="Date"), F("b", "05/03/2026", "date", 2, label="Letter date")]
    assert run(fields, [("same", "a", "b")])["counts"]["accept"] == 1


# --- seeded random study: guards that hold ---

@pytest.mark.parametrize("make", [marksheet, bill])
def test_random_clean_and_single_misreads_are_never_wrongly_accepted(make):
    clean, _ = study(make, 60, 0, 7, p_same=1)  # every page is read twice now, so a misread close-up is a real difference
    single, _ = study(make, 120, 1, 7)
    assert clean["correct_flagged"] == 0 and single["wrong_accept"] == 0 and single["sugg_harmful"] == 0
    assert single["wrong_flagged"] == single["wrong"]


if __name__ == "__main__":
    number = int(sys.argv[1]) if len(sys.argv) > 1 else 500
    tally, notes = evaluate()
    print("clean documents:", dict(tally))
    for make in (marksheet, bill):
        for label, errors, options in (("clean", 0, {}), ("1 misread", 1, {}), ("2 misreads", 2, {}),
                                       ("cancelling pair", 2, {"cancel": True}), ("typed typo", 0, {"typo": True}),
                                       ("typo+1 misread", 1, {"typo": True})):
            if not (make is bill and "typo" in label):
                print(make.__name__, label, dict(study(make, number, errors, 1234, **options)[0]))

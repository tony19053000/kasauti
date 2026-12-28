"""Fair other names of a label, decided before any reading of these pages exists. A reader that writes one of them beside
the right value has copied that value correctly."""
import re

# What a normal reader would call the value, by the id of the value.
BY_ID = {
    "issuer": ("issued by", "institution", "organisation", "school", "college", "company", "shop", "from", "name of issuer", "office", "संस्थान", "विद्यालय"),
    "issuer_address": ("address", "issuer address", "address of issuer", "customer desk", "desk", "office address", "पता"),
    "title": ("title", "document title", "document type", "heading", "शीर्षक", "certificate type", "notice type"),
    "name": ("name", "student name", "candidate name", "employee name", "नाम"),
    "name_again": ("name", "second mention of name", "account name", "नाम"),
    "roll_number": ("roll number", "roll no", "roll", "seat number", "enrolment number", "registration number", "admit card number", "candidate number", "अनुक्रमांक", "रोल नंबर"),
    "class": ("class", "standard", "grade", "course", "year", "batch", "section", "कक्षा"),
    "exam_date": ("exam date", "date of examination", "held on", "date", "examination date", "परीक्षा की तारीख", "तारीख"),
    "total": ("total", "grand total", "total amount", "total marks"),
    "total_words": ("in words", "amount in words", "total in words", "शब्दों में"),
    "signed_by": ("signed by", "signature", "signatory", "हस्ताक्षर"),
    "bill_number": ("bill number", "invoice number", "receipt number", "number", "bill no", "invoice no", "memo number"),
    "bill_date": ("bill date", "invoice date", "date", "dated", "तारीख", "दिनांक"),
    "due_date": ("due date", "payment due date", "last date", "pay by", "last date of payment", "अंतिम तारीख"),
    "customer": ("customer", "customer name", "name", "buyer", "billed to", "sold to", "नाम"),
    "subtotal": ("subtotal", "sub total", "sub-total", "goods total", "items total", "value of goods"),
    "slip_total": ("amount", "amount on slip", "slip amount", "to pay", "payment amount"),
    "slip_due": ("last date", "pay before", "due date on slip", "slip due date"),
    "slip_account": ("account", "account number", "consumer number", "account on slip"),
    "account": ("account number", "account", "consumer number", "consumer id", "service number"),
    "employee_id": ("employee id", "employee number", "employee code", "staff number", "token number"),
    "job": ("designation", "job title", "post", "role", "position"),
    "joined": ("date of joining", "joining date", "joined on", "with us since"),
    "paid_on": ("payment date", "date of payment", "paid on", "salary date", "credited on"),
    "gross": ("gross pay", "gross salary", "total earnings", "gross", "earnings total"),
    "cuts": ("total deductions", "deductions", "total recoveries", "recoveries"),
    "net": ("net pay", "net salary", "take home", "net amount", "net"),
    "net_words": ("net pay in words", "amount in words", "in words"),
    "birth_date": ("date of birth", "birth date", "born on", "born", "dob", "जन्म तिथि"),
    "admission_date": ("admission date", "date of admission", "course start", "start date", "joined on", "admitted on"),
    "graduation_date": ("completion date", "graduation date", "course end", "date of completion", "completed on", "passed on"),
    "issue_date": ("issue date", "date of issue", "issued on", "given on", "date"),
    "course": ("course", "programme", "degree", "qualification"),
    "certificate_number": ("certificate number", "serial number", "serial", "certificate no", "reference number", "register number"),
    "recipient": ("recipient", "addressee", "to", "name", "recipient name", "नाम"),
    "greeting_name": ("greeting", "salutation", "dear", "name in greeting"),
    "recipient_address": ("address", "recipient address", "पता"),
    "letter_date": ("date", "letter date", "date of letter", "dated", "तारीख", "दिनांक"),
    "subject": ("subject", "re", "about", "matter", "विषय"),
    "event_date": ("event date", "date of event", "date", "when", "held on", "meeting date", "कार्यक्रम की तारीख"),
    "event_weekday": ("day", "weekday", "day of the week", "when"),
    "venue": ("venue", "place", "location", "where", "meeting place", "स्थान"),
    "time": ("time", "start time", "starts", "event time", "meeting time", "समय"),
    "reply_by": ("reply by", "deadline", "confirm by", "last date to reply", "confirmation deadline", "last date", "अंतिम तारीख"),
    "reply_by_again": ("last date for replies", "second deadline", "reply deadline", "replies close", "last date", "अंतिम तारीख"),
    "fee": ("fee", "amount", "charge", "fee amount", "शुल्क"),
    "fee_again": ("amount to pay", "pay", "pay the", "you may pay the", "fee to pay", "amount payable", "fee", "amount", "शुल्क"),
    "sender": ("sender", "signed by", "signatory", "signature", "yours sincerely", "regards", "भवदीय"),
    "signed_on": ("agreement date", "date of agreement", "made on", "date", "signed on"),
    "property": ("property", "property address", "address", "house", "premises"),
    "start_date": ("start date", "commencement date", "from", "beginning", "starts on", "begins on"),
    "end_date": ("end date", "expiry date", "to", "until", "ends on"),
    "rent": ("rent", "monthly rent", "charge", "monthly charge", "amount"),
    "rent_words": ("rent in words", "amount in words", "in words"),
    "deposit": ("deposit", "security deposit", "deposit amount"),
    "notice_period": ("notice period", "notice", "notice to end"),
    "rent_again": ("rent", "second rent", "rent as agreed", "monthly rent", "monthly instalment"),
    "notice_period_again": ("notice period", "notice", "notice to leave", "second notice period"),
    "price": ("price", "agreed price", "contract price", "total price", "contract value"),
    "price_total": ("total", "total cost", "total price", "whole job"),
    "notice_number": ("notice number", "reference number", "ref", "number", "क्रमांक"),
    "notice_date": ("notice date", "posted on", "date", "date of notice", "दिनांक"),
    "last_date": ("last date", "deadline", "submission deadline", "reach the office by", "the office by", "office by", "submit by", "अंतिम तारीख"),
    "fine": ("late charge", "late fee", "fine", "penalty", "will be charged", "late will be charged", "forms that come late", "विलंब शुल्क"),
    "meeting_date": ("meeting date", "date of meeting", "meeting", "event date", "meeting held on", "held on", "date"),
    "meeting_weekday": ("meeting day", "day", "weekday"),
    "last_date_again": ("forms close on", "closing date", "hand in before the end of", "last date", "deadline", "अंतिम तारीख"),
    "fine_again": ("charge for late forms", "late forms pay", "late fee", "fine", "late charge", "विलंब शुल्क"),
    "sheet": ("sheet", "sheet number", "sheet id"),
}


def extra_names(kind: str, value: dict) -> list[str]:
    found = list(BY_ID.get(value["id"], ()))
    label = value["label"]
    # "Signed, Tenant" is also "Tenant"; "Maths, Theory" also "Theory marks of Maths"
    if label.startswith("Signed, "):
        role = label.removeprefix("Signed, ")
        found += [role, f"{role} signature", "signature", "signed by"]
    if "," in label and not label.startswith("Signed"):
        row, column = [x.strip() for x in label.split(",", 1)]
        found += [f"{row} {column}", f"{column} {row}"]
        if re.fullmatch(r"(amount|head|cut|earning|rate|quantity|stage)\d*", value["id"]) or value["id"].startswith(("amount", "head", "earning", "cut", "stage")):
            found.append(row)
    if re.fullmatch(r"(head|earning|cut|stage)\d+", value["id"]):
        found += [f"{label} amount", f"{label} fee" if "fee" not in label.lower() else label, f"{label} charge"]
    if re.fullmatch(r"item\d+", value["id"]):
        found += ["item", "description", "particulars", "article"]
    return found

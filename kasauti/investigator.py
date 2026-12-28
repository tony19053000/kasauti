"""Finds the details, reads the important ones again on their own, runs the checks and applies the rules."""
import secrets
import time
from dataclasses import fields, replace
from decimal import Decimal
from itertools import combinations, product

from . import cross_checks, rules, tools
from .links import NET, find_links
from .models import Box, Check, Document, Evidence, Field, Reading, Relation
from .ocr import OcrTool, OcrUnavailable
from .ink import Edges, clean_edges, written_at
from .tables import Tables
from .places import Layout, Place, same_text, shared
from .readers import Reader, ReaderError
from .records import Record, compare_records

DEFAULT_PASS_MARK = Decimal(35)
MAX_CLOSE_UPS = 40  # calls to Patram for one document after the first reading: close-ups, spellings and points
NOT_COMPLETE = "This document was not fully read, so details may be missing."


def investigate(document: Document, reader: Reader, question: str | None = None,
                records: list[Record] | None = None, pass_mark: Decimal = DEFAULT_PASS_MARK,
                max_close_ups: int = MAX_CLOSE_UPS, records_name: str | None = None,
                ocr: OcrTool | None = None) -> dict:
    """records_name is the name of the typed file that records came from, for showing only.
    ocr is the ordinary text reader, which helps to find places and gives a second opinion."""
    started = time.monotonic()
    question = (question or "").strip() or None
    reading = reader.read(document)
    if reading:  # a note such as [illegible] is not a value
        reading = replace(reading, fields=tuple(
            replace(f, value=None) if tools.unreadable(f.value) else f for f in reading.fields))
    options = pass_mark, max_close_ups, ocr
    if reading is None:
        findings = [_abstain(question, "Only the sample documents have saved answers, so this document could not be read."
                             if reader.mode == "recorded" else "Patram is not connected yet, so this document could not be read.")]
    elif question:
        findings = [_answer_question(document, reader, reading, question, records, *options)]
    else:
        case = _Case(document, reader, reading, *options)
        findings = case.run(records) or [_abstain(None, "No details could be read from this document.")]
        if reading.incomplete and reading.fields:
            findings.append(_abstain("Rest of the document", NOT_COMPLETE))
    findings.sort(key=rules.sort_key)
    _name_causes(findings)
    for number, finding in enumerate(findings, start=1):
        finding["id"] = f"f{number}"
    return {
        "id": f"inv_{secrets.token_hex(4)}",
        "reader": {"name": reader.name, "mode": reader.mode},
        "document": {"name": document.name, "type": reading.type if reading else "Unknown",
                     "summary": reading.summary if reading else "",
                     "width": document.image.width, "height": document.image.height,
                     "complete": not (reading and reading.incomplete)},
        "question": question,
        "records_name": records_name,
        "counts": {s: sum(f["status"] == s for f in findings) for s in ("accept", "review", "abstain")},
        "findings": findings,
        "seconds": round(time.monotonic() - started, 2),
    }


def _answer_question(document, reader, reading, question, records, *options) -> dict:
    answer = reader.answer(document, question, reading)
    if answer is None or tools.unreadable(answer.value):
        return _abstain(question, "No clear answer to this question was found in the document.")
    known = {f.key: f for f in reading.fields}
    if answer.key in known and known[answer.key].value:
        if answer.unclear:
            reading = replace(reading, fields=tuple(replace(f, unclear=True) if f.key == answer.key else f for f in reading.fields))
        case = _Case(document, reader, reading, *options, only=answer.key)
        first = known[answer.key]
        # Part of a date or number, such as only the year, is a fair answer. Part of a name is not.
        part = first.kind in ("date", "number") and (
            tools.contains(first.value, answer.value) or tools.contains(answer.value, first.value))
        if not (part or tools.reads_same(first.kind, first.value, answer.value)):
            case.checks[first.key].append(Check(
                "compare", "disagrees", f"The answer given was {answer.value}, but the page was read as {first.value}.",
                action=f"Check on the page whether the answer is {tools.brief(answer.value)} or "
                       f"{tools.brief(first.value)}."))
        wanted = first.key
    else:
        wanted = "asked_question"
        extra = Field(wanted, question, answer.value, answer.kind, answer.quote, answer.box, unclear=answer.unclear)
        case = _Case(document, reader, replace(reading, fields=reading.fields + (extra,)), *options, only=wanted)
    finding = next(f for f in case.run(records) if wanted in f["field_keys"])
    # The correction that explains this problem may belong to a detail that is not shown here.
    finding["suggestion"] = finding["suggestion"] or finding["explained_by"]
    return finding


def _name_causes(findings: list[dict]) -> None:
    """Findings that failed the very same check, directly or through each other, describe one problem."""
    groups: list[tuple[set, list[dict]]] = []  # the failed checks, and the findings that share them
    for finding in findings:
        failed = finding.pop("failed", None)
        finding.pop("explained_by", None)
        if finding["outcome"] != "problem":
            continue
        members = [finding]
        for group in [g for g in groups if g[0] & failed]:
            failed, members = failed | group[0], group[1] + members
            groups.remove(group)
        groups.append((failed, members))
    groups.sort(key=lambda group: min(findings.index(f) for f in group[1]))
    for number, (_, members) in enumerate(groups, start=1):
        for finding in members:
            finding["cause"] = f"problem_{number}"


def _abstain(question: str | None, reason: str) -> dict:
    return {"id": "f1", "label": question or "Whole document", "answer": None, "status": "abstain",
            "reason": reason, "impact": "normal", "independently_checked": False, "proof": [],
            "conflict": None, "suggestion": None, "outcome": "unreadable", "action": None, "cause": None,
            "unclear": False,
            "steps": [{"tool": "read", "result": "cannot_tell", "detail": reason, "confirms": False, "source": "document"}],
            "field_keys": []}


class _Case:
    """One document being investigated."""

    def __init__(self, document, reader, reading: Reading, pass_mark, max_close_ups, ocr: OcrTool | None, only: str | None = None):
        """only: the one detail that was asked about. Nothing that has no link to it is read again."""
        self.document, self.reader, self.pass_mark = document, reader, pass_mark
        self.ocr, self.reading, self.only = ocr, reading, only
        self.places: dict[str, Place | None] = {}  # where the outside reader sees each field
        self.layout: Layout | None = None
        self.fields = {f.key: f for f in reading.fields}
        self.relations: list[Relation] = []
        self.untested_sums: list[Relation] = []
        self.total_max: Decimal | None = None
        self.checks: dict[str, list[Check]] = {k: [] for k in self.fields}
        self.suggestions: dict[str, dict] = {}
        self.repair_notes: dict[str, str] = {}
        self.actions: dict[str, str] = {}
        self.explained_by: dict[str, dict] = {}  # a correction to another detail that explains a problem here
        self.typed_check: Check | None = None  # the paper's total against the typed file
        self.same_detail: list[Relation] = []  # pairs that were really compared
        self.tested: list[tuple[Relation, Check]] = []
        self.claims: dict[str, list[Box]] = {k: [] for k in self.fields}  # every place that OCR or a point gave to a detail
        self.close_ups: dict[str, str | None] = {}
        self.read_alone: set[str] = set()  # read again from their own area, with the same result
        self.read_partly: set[str] = set()  # the same, but marked partly unclear and confirmed by the text reader. No proof for sums
        self.close_ups_left = max_close_ups

    def _confirm_labels(self) -> None:
        """A label that our own code made is believed only if OCR sees it with this value on the page."""
        for key, field in self.fields.items():
            if field.derived in ("joined", "sentence") and self.layout and self._has_place(key) and self.layout.label_seen(field, field.box):
                self.fields[key] = replace(field, derived=None)

    def _link(self) -> None:
        """Which details belong together. Where they stand helps, so this comes after the OCR tool has read the page."""
        reading = self.reading
        places = {k: self.tables.with_column(k, f.box) if self.layout else f.box for k, f in self.fields.items() if f.box and f.box_from != "point"}
        links = find_links(reading.type, reading.fields, places, reading.notes) if reading.relations is None else reading.relations
        if reading.incomplete:  # a part may be missing, so a sum that does not fit is not certainly a mistake on the page
            links = tuple(replace(r, sure=False) if r.type == "sum" and not r.closed else r for r in links)
        page = [*(self.layout.lines() if self.layout else ()), *reading.notes, *(f"{f.label} {f.quote}" for f in reading.fields)]
        if any(map(tools.not_all_counted, page)):
            links = tuple(replace(r, explained=True) if r.type == "sum" else r for r in links)
        suitable = [r for r in links if tools.suits(r, self.fields, links)]
        self.untested_sums = [r for r in links if r.type == "sum" and r not in suitable]
        self.relations = suitable + [
            Relation("valid_date", (f.key,)) for f in reading.fields if f.kind == "date" and f.value]
        self.total_max = next((tools.parse_number((r.limit or self.fields[r.keys[-1]]).value) for r in suitable
                               if r.type == "max" and r.keys[0] == "total_marks"), None)

    def _look_for_missing_parts(self) -> None:
        """A sum counts only if every number of its group was listed. OCR may see one that Patram left out."""
        def counted(relation: Relation) -> Relation:
            fields = [self.fields[k] for k in relation.keys]
            if relation.type == "sum" and self.layout and self.tables.is_whole(relation.keys):
                return relation  # every row of the table was listed
            if relation.type == "sum" and self.layout and self.tables.has_gap(relation.keys):
                return replace(relation, complete=False)
            if relation.type != "sum" or not self.layout or any(f.box_from == "reader" and f.box for f in fields):
                return relation
            *parts, total = fields
            placed, others = [f.box for f in parts if f.box], [f.box for k, f in self.fields.items() if f.box and k not in relation.keys]
            closed, unplaced = tools.is_total(" ".join(tools.words(parts[0].label))), len(parts) - len(placed)
            if not total.box:
                if len(placed) < 2 or self.layout.not_listed(placed[:-1], placed[-1], others, closed, unplaced, all(f.column for f in parts)) \
                        or self.layout.numbers_below(placed[-1]) > 1 + unplaced:
                    return replace(relation, complete=False)
                return replace(relation, unplaced=True)
            missing = self.layout.not_listed(placed, total.box, others, closed, unplaced, all(f.column for f in parts))
            return replace(relation, complete=relation.complete and not missing)
        special = [r for r in self.relations if r.type == "sum" and len({self.layout.row_of(self.fields[k].box) for k in r.keys
                   if self.fields[k].box}) > 1 and not self._one_column(r)] if self.layout else []
        self.relations = [r if r in special else counted(r) for r in self.relations]

    def _one_column(self, relation: Relation) -> bool:
        """Net pay + deductions = gross pay, or total + change = cash, join numbers from different places on purpose."""
        ends = [self.fields[k].box for k in relation.keys if self.fields[k].box]
        *parts, total = relation.keys
        order = list(self.fields)
        return bool(ends) and order.index(total) > max(map(order.index, parts)) and max(b[0] for b in ends) < min(b[2] for b in ends) + 0.02

    def run(self, records) -> list[dict]:
        ocr_problem = self._find_places()
        self._one_owner_for_every_place()
        self._confirm_labels()
        self._link()
        for key in self._important(records):
            self._point_to(key)
        self._one_owner_for_every_place()
        self._confirm_labels()
        self._look_for_missing_parts()
        important = self._important(records, looking=True)
        for field in self.fields.values():
            if field.value:
                read = (f"The prepared answer is {field.value}." if self.reader.mode == "standin"
                        else f"Read {field.value} from the page{', but it is hard to read' if field.unclear else ''}.")
                self.checks[field.key].insert(0, Check("read", "info", read))
                self.checks[field.key].append(tools.find_proof(field))
            else:
                self.checks[field.key].append(Check("read", "cannot_tell", "This could not be read."))
        for key in {k: None for r in self.untested_sums for k in r.keys}:
            self.checks[key].append(Check("check_logic", "cannot_tell", "A sum was not tested because these do not look like parts and their total.",
                                          doubt=any(key == r.keys[-1] for r in self.untested_sums) and
                                          bool(tools.TOTAL.search(" ".join(tools.words(self.fields[key].label))))))
        failed = [(r, c) for r in self.relations if (c := self._basic_check(r)).result == "disagrees"]
        record = self._compare_records(records) if records else None
        for key, place in self.places.items():
            self.checks[key].append(tools.second_reader(self.fields[key], place, ocr_problem))
        for key in important:
            self._zoom(key)
        for relation, check in failed:
            self._look_closer(relation, check)
        self._compare_spellings()
        self._weigh_the_text_reader()
        self._need_lone_readings()
        if self._student_in_doubt():
            record = None
        if record:
            self._explain_typed_mismatch(record, records)
        self._only_the_close_up_differs()
        self._cross_check()
        return [self._finding(group) for group in self._groups()]

    def _find_places(self) -> str | None:
        """Reads the page once with the OCR tool. Returns why that was not possible, if so."""
        with_value = [f for f in self.fields.values() if f.value]
        self.places = {f.key: None for f in with_value}
        if self.ocr is None:
            return "No outside reader is connected."
        try:
            layout = self.layout = Layout(self.ocr.words(self.document.image) if with_value else [])
        except OcrUnavailable as error:
            return str(error)
        self.places = {f.key: layout.find(f) for f in with_value}
        self.tables = Tables(layout, tuple(self.fields.values()))
        for key, cell in self.tables.cells.items():
            if self.fields[key].value:  # the row and the column are certain, whatever the tool reads in this cell. If it reads nothing
                # there, the same number somewhere else is another one
                self.places[key] = layout.place_of(cell.words, self.fields[key]) if cell.words else None
        self.fields = {k: self._placed(f) for k, f in self.fields.items()}
        for key, place in self.places.items():
            if place and place.certain and place.box:
                self.claims[key].append(place.box)
        return None

    def _placed(self, field: Field) -> Field:
        """The field with the position the OCR tool found, if Patram gave none."""
        place = self.places.get(field.key)
        if not place or not place.box or not place.certain or field.box and field.box_from in ("reader", "point"):
            return field  # a place that is only likely is not shown as proof, and nothing is read there
        sure = same_text(field, place.text) or self.layout and self.tables.shows(field.key, place.box)  # its own cell of a table
        return replace(field, box=place.box, box_from="ocr" if sure else "ocr_unsure")

    def _one_owner_for_every_place(self) -> None:
        """One printed place can never support two details. Otherwise a row of marks that Patram copied from the maximums
        would be read from the cells of the maximums and be confirmed there. If two details claim a place, neither has it."""
        found = [f for f in self.fields.values() if f.box_from != "reader" or not f.box]
        numbers = ("number", "id")
        for a, b in combinations(found, 2):
            if (a.kind == b.kind or a.kind in numbers and b.kind in numbers) and self._same_print(a, b):
                for key in (a.key, b.key):
                    self.fields[key] = replace(self.fields[key], box=None, box_from="ocr_unsure")
                    if self.places.get(key):
                        self.places[key] = replace(self.places[key], certain=False)

    def _same_print(self, a: Field, b: Field) -> bool:
        claims = [self.claims[f.key] + ([f.box] if f.box else []) for f in (a, b)]
        return any(shared(x, y) > 0.3 for x, y in product(*claims))

    def _test(self, relation, fields=None) -> Check:
        return tools.check_relation(relation, fields or self.fields, self.pass_mark, self.total_max)

    def _basic_check(self, relation) -> Check:
        check = self._test(relation)
        self.tested.append((relation, check))
        for key in relation.keys:
            # A total that its listed parts do not explain needs a person, even if it is not certain that the page is wrong.
            mine = key == relation.keys[-1] or key == relation.keys[0] and bool(NET.search(" ".join(tools.words(self.fields[key].label))))
            self.checks[key].append(check if mine or not check.doubt else replace(check, doubt=False))
        # Two mentions that agree become one finding only if both labels are certain. Otherwise each stands for itself.
        if relation.type == "same" and check.result != "cannot_tell" and (
                check.result == "disagrees" or not any(self.fields[k].derived for k in relation.keys)):
            self.same_detail.append(relation)
        return check

    def _compare_records(self, records) -> Record | None:
        """The matching record, only if its student is certain and its mark differs."""
        checks, record = compare_records(self.fields, records, self.pass_mark, self.total_max)
        for key, check in checks.items():
            self.checks[key].append(check)
        self.typed_check = checks.get("total_marks")
        return record

    # --- reading the important details again, each on its own ---

    def _important(self, records, looking=False) -> list[str]:
        """The details that could still be accepted, or that belong to a problem, the most useful first. The first time it
        lists what is worth a point; with looking, what is worth a close-up. Everything else would be a wasted call."""
        number = {k: f.kind == "number" for k, f in self.fields.items()}
        failed = [r for r in self.relations if self._test(r).result == "disagrees"]
        linked = [r for r in self.relations if r.type in ("sum", "same") and r.complete and self._could_count(r)] + failed
        tops = dict.fromkeys(k for k in self.fields if number[k] and tools.is_maximum(self.fields[k]))  # in the order of the page, never a set
        student = ["total_marks", "roll_number", "name"]
        in_links = dict.fromkeys(k for r in linked for k in r.keys)
        keys = [*student, *(k for k in in_links if k not in tops)]
        for kinds in (("id", "name"), ("date",), ("number",), ("text",)):
            keys += [k for k, f in self.fields.items() if f.kind in kinds and k not in tops]
        keys += tops
        if self.only:
            near = {self.only} | {k for r in self.relations if self.only in r.keys and r.type != "max" for k in r.keys}
            if self.only in student:
                near |= set(student)
            keys = [k for k in keys if k in near]
        problem = {k for r in failed for k in r.keys}

        def useful(key: str) -> bool:
            field = self.fields[key]
            if not field.value or field.unclear or not field.label_sure or field.kind == "text" and not _is_short(field.value):
                return False
            supported = key in in_links or bool(records) and key in student
            if not looking:
                return field.kind != "text" and (supported or bool(self.layout and self.layout.sees(field)))
            place = self.places.get(key)
            # If OCR reads the same, a close-up can lead to accept. If it reads something else, a close-up shows who is wrong.
            heard = bool(place and place.certain and place.confidence >= tools.SURE_READING)
            # An uncertain label stops the value from being accepted, but a second mention can still be spelled differently.
            second = key in in_links and field.derived not in (None, "joined")
            return key in problem or second or (supported or heard) and self._knows_label(key)
        return [k for k in dict.fromkeys(keys) if k in self.fields and useful(k)]

    def _knows_label(self, key: str) -> bool:
        """Is it certain what this value is? A number in a table also needs the right column."""
        field = self.fields[key]
        if not field.label_sure or field.derived or not field.box:
            return False
        if field.box_from == "reader" or field.kind != "number":
            return True
        return bool(self.layout) and (self.tables.shows(key, field.box) or self.layout.label_fits(field.box, field))

    def _could_count(self, relation: Relation) -> bool:
        """An uncertain link that does not fit proves nothing either way, so its numbers are not worth a call."""
        return relation.sure or self._test(replace(relation, sure=True)).result != "disagrees"

    def _has_place(self, key: str) -> bool:
        """Is it certain enough where this detail stands? A place that OCR only found by its text may be another copy."""
        field, place = self.fields[key], self.places.get(key)
        return bool(field.box) and (field.box_from in ("reader", "point") or bool(place and place.certain))

    def _point_to(self, key: str) -> None:
        """Asks Patram where a detail is, if the OCR tool does not know."""
        field = self.fields[key]
        # The label is part of the question. It must not hold the value, or Patram would be told its own answer.
        if self._has_place(key) or self.close_ups_left <= 0 or tools.contains(field.label, field.value, field.kind):
            return
        self.close_ups_left -= 1
        try:
            point = self.reader.point(self.document, field.label, field.kind)
        except ReaderError:
            point = None
        if not point:
            return
        place = self.layout and self.layout.pointed_at(point, field)
        if place:
            self.claims[key].append(place.box)
            if place.fits:  # the tool shows exactly where the value begins and ends
                self.fields[key] = replace(field, box=place.box, box_from="ocr" if place.same else "point")
                if place.same:
                    self.places[key] = replace(place, certain=True)
        elif box := written_at(self.document.image, point, field.kind not in ("number", "id")):  # OCR sees nothing there, but there is writing
            self.fields[key] = replace(field, box=box, box_from="point")

    def _area(self, key: str) -> Edges:
        """What the close-up of a detail shows: this value and nothing else, with white paper at every edge."""
        field = self.fields[key]
        if field.box_from == "reader" or not self.layout:
            return Edges(field.box)
        area = self.layout.alone(field.box)
        return clean_edges(self.document.image, area, field.box, [w.box for w in self.layout.words]) if area else Edges(None)

    def _need_lone_readings(self) -> None:
        """Numbers from one reading of a page can be wrong together and still fit: Patram once gave 27 + 24 + 27 = 78 for
        21 + 24 + 27 = 72. So agreement inside the page confirms only values that were each read alone and stayed the same.

        What remains: the same model reads both times. If it misreads two or more of these in the close-ups in the very same
        way, and they still fit, a wrong value is accepted."""
        for relation, check in list(self.tested):
            alone = [k for k in relation.keys if k not in self.read_alone]
            if check.confirms and alone:
                names = ", ".join(dict.fromkeys(self.fields[k].label for k in alone[:3])) + (" and others" if len(alone) > 3 else "")
                self._update(check, confirms=False, note="These come from one reading of the page, and reading them again one "
                                                         f"by one did not confirm {names}.")

    def _compare_spellings(self) -> None:
        """Patram may give two mentions of a name alike although they are printed differently."""
        for relation, check in list(self.tested):
            spelled = {k: self.close_ups[k] for k in relation.keys if self.close_ups.get(k) and k not in self.read_alone}
            if relation.type != "same" or check.result == "disagrees" or not spelled or self.fields[relation.keys[0]].kind != "name":
                continue
            after = self._test(relation, self.fields | {k: replace(self.fields[k], value=v) for k, v in spelled.items()})
            if after.result == "disagrees":
                self._update(check, **{f.name: getattr(after, f.name) for f in fields(Check)} | {
                    "note": "The first reading gave both alike. Letter by letter they differ."})
                if relation not in self.same_detail:
                    self.same_detail.append(relation)

    def _weigh_the_text_reader(self) -> None:
        """OCR misreads too. If it is alone against two equal readings by Patram, and no sum, second mention or typed file
        disagrees, there is no sign of a mistake on the page. The value is still not accepted: a person should look."""
        for key in self.read_alone:
            against = [c for c in self.checks[key] if c.result == "disagrees"]
            place = self.places.get(key)
            if not place or not against or any(c.tool != "second_reader" for c in against):
                continue
            seen, value = tools.brief(place.text), tools.brief(self.fields[key].value)
            for check in against:
                self._update(check, result="cannot_tell", doubt=True, action=None, conflict=None,
                             detail=f"The text reader saw {seen} here, but both readings of the page say {value}.")

    def _only_the_close_up_differs(self) -> None:
        """One close-up alone against the first reading, such as Lyer for Iyer, is a doubt about the reading and no sign of a mistake on
        the paper. A person sees both readings, but it is not called a problem. It stays one if the text reader sees the difference
        too. Two printed names that differ are a comparison, not a reading."""
        for key, checks in self.checks.items():
            against = [c for c in checks if c.result == "disagrees"]
            if against and all(c.tool == "zoom_in" for c in against) and key not in self.suggestions:
                for check in against:
                    self._update(check, result="cannot_tell", doubt=True, conflict=None)

    def _cross_check(self) -> None:
        """Words, lines of a bill, weekdays and tax. This comes last and only adds findings from what is already read, so Patram is asked
        exactly the same without it."""
        other: dict[str, list[str]] = {}
        for key, field in self.fields.items():
            place = self.places.get(key)
            heard = [self.close_ups.get(key), place.text if place and place.certain else None]
            other[key] = [text for text in heard if text and not tools.reads_same(field.kind, text, field.value)]
        seen = self.layout.lines() if self.layout else []
        page = cross_checks.Page([*seen, *self.reading.notes, *map(cross_checks.line_of, self.fields.values())], seen, other)
        for found in cross_checks.find(list(self.fields.values()), page):
            for key in found.keys:
                self.checks[key].append(found.check)
                if found.check.result == "disagrees" and self.suggestions.get(key, {}).get("target") == "Typed file":
                    del self.suggestions[key], self.actions[key]  # the paper contradicts itself, so the typed file may be the right one

    def _student_in_doubt(self) -> bool:
        """If the roll number or the name was read differently a second time, the typed file may be about another student."""
        doubt = any((c.result == "disagrees" or c.doubt) and c.tool in ("zoom_in", "second_reader")
                    for k in ("roll_number", "name") for c in self.checks.get(k, ()))
        if doubt:
            for check in {id(c): c for checks in self.checks.values() for c in checks}.values():
                if check.source == "typed_file" and check.confirms:
                    self._update(check, confirms=False, note="But the roll number or the name was read in two ways.")
        return doubt

    # --- deeper checks, only for doubtful answers ---

    def _zoom(self, key: str) -> bool:
        """Re-read one field once. False if the step limit stopped it."""
        if key in self.close_ups:
            return True
        if not self._has_place(key) and self.close_ups_left > 0:
            self.checks[key].append(Check("zoom_in", "cannot_tell", "The position on the page is not certain, so it could not be read alone."))
            self.close_ups[key] = None
            return True
        if self.close_ups_left <= 0:
            self.checks[key].append(Check("zoom_in", "cannot_tell", "The limit on close-ups was reached."))
            return False
        edges = self._area(key)
        if edges.area is None:
            self.checks[key].append(Check("zoom_in", "cannot_tell", "Other text stands too close to this, so it could not be read alone."))
            self.close_ups[key] = None
            return True
        self.close_ups_left -= 1
        try:
            shown = replace(self.fields[key], box=edges.area)
            if shown.kind == "name":
                check, text = tools.spell(self.reader, self.document, shown, (edges.start, edges.end))
            else:
                check, text = tools.zoom_in(self.reader, self.document, shown)
        except ReaderError:
            check, text = Check("zoom_in", "cannot_tell", "The close-up could not be read."), None
        if check.detail == tools.PARTLY:
            if rules.partly_unclear_counts(self.checks[key]):
                check = Check("zoom_in", "agrees", f"{tools.PARTLY} The text reader confirms it.")
                self.read_partly.add(key)
            else:
                text = None
        self.checks[key].append(check)
        self.close_ups[key] = text
        if check.result == "agrees" and key not in self.read_partly:
            self.read_alone.add(key)
        return True

    def _look_closer(self, relation: Relation, failed: Check) -> None:
        """Would exactly one blind re-reading, on its own, settle this problem?"""
        finished = all([self._zoom(k) for k in relation.keys])
        if finished:
            fits = [k for k in relation.keys if self._settles(k, relation)]
            unchanged = [k for k in relation.keys if self._reread_same(k)]
            if len(fits) == 1 and len(unchanged) == len(relation.keys) - 1:
                self._suggest_repair(fits[0], relation, failed)
                return
            if len(fits) > 1:
                note = "More than one correction would fix this, so none is suggested."
            elif len(unchanged) == len(relation.keys):
                note = "Close-ups read the same, so the paper appears to contradict itself."
                if relation.type == "valid_date":
                    note = "A close-up reads the same, so the mistake appears to be on the paper."
            else:
                note = "Close-ups did not settle it."
        else:
            note = "The limit on close-ups was reached before this was settled."
        self._update(failed, note=note)

    def _reread_same(self, key: str) -> bool:
        return tools.reads_same(self.fields[key].kind, self.close_ups[key], self.fields[key].value)

    def _settles(self, key: str, relation: Relation) -> bool:
        text = self.close_ups[key]
        if not text or self._reread_same(key):
            return False
        return self._test(relation, self._with(key, text)).result == "agrees" and self._allowed(key, text)

    def _with(self, key: str, value: str) -> dict[str, Field]:
        return self.fields | {key: self._placed(replace(self.fields[key], value=value))}

    def _allowed(self, key: str, value: str) -> bool:
        """The value would leave no check on this field broken, such as its maximum."""
        changed = self._with(key, value)
        return all(self._test(r, changed).result != "disagrees" for r in self.relations if key in r.keys)

    def _update(self, old: Check, **changes) -> None:
        """Replace one check wherever it is used, so that findings still share it."""
        new = replace(old, **changes)
        for key, checks in self.checks.items():
            self.checks[key] = [new if c is old else c for c in checks]
        self.tested = [(r, new if c is old else c) for r, c in self.tested]

    def _correct(self, key: str, text: str, why: str) -> None:
        """Propose the close-up instead of the first reading. The answer itself is not changed."""
        field = self.fields[key]
        self.suggestions[key] = {"target": field.label, "from": field.value, "to": text}
        self.repair_notes[key] = f"The first reading was {field.value}. A closer look shows {text}{why}"
        self.actions[key] = (f"Confirm on the paper that {field.label} is {tools.brief(text)}, "
                             f"not {tools.brief(field.value)}.")

    def _suggest_repair(self, key: str, relation: Relation, failed: Check) -> None:
        field, text = self.fields[key], self.close_ups[key]
        after = self._test(relation, self._with(key, text))
        self._correct(key, text, f". With {text} the check passes: {after.detail}")
        self._update(failed, settled=True, conflict=None, action=self.actions[key],
                     note=f"That is only because {field.label} was first read as {field.value}. "
                          f"A closer look shows {text}.")
        # This fits, but confirms nothing until a person agrees that the first reading was wrong.
        after = replace(after, detail=f"With {field.label} as {text}: {after.detail}", confirms=False)
        for other in relation.keys:
            self.checks[other].append(after)
            if other != key:
                self.explained_by[other] = self.suggestions[key]

    def _explain_typed_mismatch(self, record: Record, records: list[Record]) -> None:
        """Paper and typed file differ. Suggest a side only when evidence points to it."""
        key = "total_marks"
        field = self.fields[key]
        logic = [c for c in self.checks[key] if c.tool == "check_logic"]
        if any(c.confirms for c in logic if c.result == "agrees") and all(c.result != "disagrees" for c in logic):
            self.suggestions[key] = {"target": "Typed file", "from": record.marks, "to": field.value}
            self.actions[key] = (f"Change {tools.brief(record.marks)} to {field.value} in your typed file."
                                 if record.marks else f"Enter {field.value} in your typed file, where the mark is empty.")
        elif key in self.suggestions:  # the total was misread, so compare the file with the corrected total
            text = self.suggestions[key]["to"]
            again = compare_records(self._with(key, text), records, self.pass_mark, self.total_max)[0][key]
            self._update(self.typed_check, settled=True, conflict=None)
            self.checks[key].append(replace(again, confirms=False))
            self.repair_notes[key] += f" {again.detail}"
            if again.result == "disagrees":
                self.actions[key] += f" Then check your typed file, which says {tools.brief(record.marks) or 'nothing'}."
        else:
            self._zoom(key)
            text = self.close_ups.get(key)
            if text and tools.same_value("number", text, record.marks) and self._allowed(key, text):
                self._correct(key, text, ", which matches the typed file.")
                self._update(self.typed_check, settled=True, conflict=None, action=self.actions[key])

    # --- results ---

    def _groups(self) -> list[list[str]]:
        """Two mentions of the same detail become one finding."""
        group_of = {k: [k] for k in self.fields}
        for relation in self.same_detail:
            a, b = (group_of[k] for k in relation.keys)
            if a is not b:
                a.extend(b)
                group_of.update({k: a for k in b})
        return list({id(g): g for g in group_of.values()}.values())

    def _is_proof(self, field: Field) -> bool:
        """Where Patram pointed is shown only if the value was really read there."""
        return bool(field.box) and (field.box_from != "point" or field.key in self.read_alone)

    def _finding(self, keys: list[str]) -> dict:
        main = next((self.fields[k] for k in keys if self.fields[k].value), self.fields[keys[0]])
        checks = list({id(c): c for k in keys for c in self.checks[k]}.values())  # shared checks once
        evidence = Evidence(main.value, checks, _first(self.repair_notes, keys), any(self.fields[k].unclear for k in keys),
                            read_alone=all(k in self.read_alone | self.read_partly for k in keys), place_sure=all(map(self._has_place, keys)),
                            label_sure=all(map(self._knows_label, keys)) or not any(self.fields[k].box for k in keys)
                            and all(self.fields[k].label_sure and not self.fields[k].derived for k in keys))
        decision = rules.decide(evidence)
        disagreements = rules.by_weight(checks)
        corrected = _first(self.suggestions, keys)
        # Something already explained does not make this part of another problem.
        open_ones = [c for c in disagreements if corrected or not c.settled]
        explained = None if corrected or open_ones else _first(self.explained_by, keys)
        return {
            "id": "", "label": main.label, "answer": main.value,
            "status": decision.status, "reason": decision.reason, "impact": decision.impact,
            "independently_checked": decision.independently_checked,
            "proof": [{"source": "document", "text": f.quote, "box": list(f.box) if self._is_proof(f) else None}
                      for f in (self.fields[k] for k in keys) if tools.contains(f.quote, f.value, f.kind)],
            "conflict": next((c.conflict for c in disagreements if c.conflict), None),
            "suggestion": corrected,
            "outcome": rules.outcome(decision.status, evidence),
            "action": _first(self.actions, keys) or next((c.action for c in (*disagreements, *checks) if c.action and (c.doubt or c.result == "disagrees")), None),
            "cause": None,
            "steps": [{"tool": c.tool, "result": c.result, "detail": f"{c.detail} {c.note}" if c.note and c.result == "agrees" else c.detail,
                       "confirms": rules.is_confirmation(c), "source": c.source} for c in checks],
            "unclear": evidence.unclear,  # Patram marked it as hard to read
            "field_keys": list(keys),  # the reading fields this finding covers
            "failed": {id(c) for c in open_ones or disagreements},
            "explained_by": explained,
        }


def _is_short(text: str) -> bool:
    return len(text) <= 40 and len(text.split()) <= 6


def _first(notes: dict, keys: list[str]):
    return next((notes[k] for k in keys if k in notes), None)

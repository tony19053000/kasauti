# API contract

The web page and backend both follow this file. Neither changes it alone.

The backend is FastAPI. It serves `web/` at `/` and the API under `/api`. The web page is plain HTML, CSS and JavaScript with no build step.

## Endpoints

| Method | Path | Purpose |
|---|---|---|
| GET | `/api/health` | `{"ok": true, "reader": {"name": "...", "mode": "standin", "recorded" or "live"}}` |
| GET | `/api/samples` | `{"samples": [{"id", "title", "description", "image_url", "has_records"}]}` |
| GET | `/api/samples/{id}/image` | The sample image |
| GET | `/api/samples/{id}/records` | The sample's typed file, or 404 |
| POST | `/api/investigate` | Runs an investigation, returns the result below |
| POST | `/api/pdf` | The pages of a PDF as pictures (see below). Only in the app that `run.sh` starts |
| GET | `/api/try` | Documents that go into the upload box with one click: `{"documents": [{"id", "name", "title", "url"}]}`. Empty with a live Patram |
| GET | `/api/try/{id}` | One of these files |
| GET | `/api/bundle/samples` | The sample sets: `{"samples": [{"id", "title", "description", "documents": [{"name", "image_url"}]}]}` |
| GET | `/api/bundle/samples/{id}/{number}/image` | One picture of a set, counted from 0 |
| POST | `/api/bundle` | Checks 2 to 6 documents, one by one and against each other |

`POST /api/investigate` is multipart form data:

| Field | Required | Meaning |
|---|---|---|
| `file` | one of `file` / `sample_id` | PNG, JPEG or WebP, up to 15 MB |
| `sample_id` | one of `file` / `sample_id` | A sample; its records file is used automatically if it has one |
| `question` | no | Empty means "check the whole document" |
| `records` | no | CSV or XLSX typed results: `roll_number`, `name`, `marks` |

Errors use a suitable 4xx/5xx code and `{"error": {"code": "...", "message": "plain sentence for the user"}}`.

## Result

```json
{
  "id": "inv_ab12",
  "reader": {"name": "Sample answers", "mode": "standin"},
  "document": {"name": "3_marks_clear.png", "type": "Mark sheet", "summary": "Marks for Asha Verma in Mathematics.", "width": 1000, "height": 1000, "complete": true},
  "question": null,
  "records_name": "3_marks_records.csv",
  "counts": {"accept": 4, "review": 1, "abstain": 0},
  "findings": [
    {
      "id": "f1",
      "label": "Total marks",
      "answer": "72",
      "status": "review",
      "outcome": "problem",
      "reason": "The paper says 72, but the typed file says 28.",
      "impact": "high",
      "independently_checked": true,
      "proof": [{"source": "document", "text": "Total 72", "box": [0.60, 0.64, 0.92, 0.70]}],
      "conflict": {"left_label": "Paper", "left": "72", "right_label": "Typed file", "right": "28"},
      "suggestion": {"target": "Typed file", "from": "28", "to": "72"},
      "steps": [
        {"tool": "read", "result": "info", "detail": "Read 72 from the page."},
        {"tool": "check_logic", "result": "agrees", "detail": "21 + 24 + 27 = 72."},
        {"tool": "compare", "result": "disagrees", "detail": "Typed file says 28 for roll number 14."}
      ]
    }
  ],
  "seconds": 0.4
}
```

- `status`: `accept`, `review` or `abstain`. This is Kasauti's decision, and only fixed code makes it. `impact`: `high` or `normal`.
- `tool`: `read`, `find_proof`, `check_logic`, `compare`, `zoom_in`, `second_reader`.
- `result`: `agrees`, `disagrees`, `cannot_tell` or `info`.
- `answer`, `question`, `conflict`, `suggestion` and `box` may be null. `proof` may be empty.
- `box` is `[left, top, right, bottom]` as fractions of the page, 0 to 1.
- `findings` arrive sorted by the engine. The page keeps this order inside each of its groups.
- All text comes from documents or users. The page must display it as text, never as HTML.

## Stand-in reader

Without a live Patram and without saved real answers, the backend uses prepared answers for the known sample files only.

- `reader.mode` is `standin`, and the page must show this clearly.
- For any other upload it must not invent an answer. Return one `abstain` finding: "Patram is not connected yet, so this document could not be read."
- The checks and decision rules are real in both modes.

## Version 2 additions

The page must use these fields instead of working them out itself.

**Result**
- `reader.mode`: `standin`, `recorded` (Patram's real answers, saved earlier) or `live`.
- `records_name`: name of the typed file that was used, or null. The page always shows it.
- `patrams_words`: only after a question that got an answer, and only from the app that `run.sh` starts: the answer exactly as the engine got it. The engine can take "not Rs. 1,000" for the value Rs. 1,000 on the page. The page then shows these words and never calls that answer confirmed.
- `document.complete`: false when Patram's reply was cut off or could not be put together fully, so details may be missing. The page must say so.

**Finding**
- `outcome`: `problem`, `unchecked`, `accepted` or `unreadable`. The page's groups and counts use only this.
- `action`: one plain sentence saying what to do, or null. Example: "Change 28 to 72 in your typed file."
- `cause`: findings with the same non-null value describe one problem and are shown together.
- `unclear`: true if Patram marked the value as hard to read. Such a value is never accepted.

**Step**
- `confirms`: true only when the step agrees and is independent evidence for the value. Gold is drawn only when this is true. Being a real date or below a maximum does not confirm a value.

**Samples**
- `GET /api/samples/{id}/records` returns the sample's typed file as CSV, or 404.
- If `records` is sent together with `sample_id`, the sent file replaces the sample's own.

**Rules for the page**
- Every investigation uses only the document, question and typed file chosen for it. Nothing is carried over silently.
- Wording for `standin` never says or suggests that Patram read the document.

**Also in version 2**
- Finding `field_keys`: keys of the reading fields it covers. Empty when nothing could be read; `asked_question` when an answer matched no field.
- Step `source`: `document` or `typed_file`.
- A misread that a closer look corrected has `outcome: "problem"`, a `suggestion` whose `target` is not "Typed file", and `conflict: null`. The page describes it as a problem in the reading, not in the paper.

## Saved real answers (`recorded`)

- `run.sh` starts `evaluation/saved_app.py`. With `PATRAM_URL` set, it is the live app. Without it, the app replays Patram's saved replies through the same engine; the checks and the ordinary text reader run now.
- Saved replies exist for the five samples, the two sample sets, the rent agreements and the 132 pages of the final test (`evaluation/new_final/data/`). Such a page can also be uploaded: it is found by its pixels, whatever its file name. Two of these pages come first in `/api/samples`.
- `reader.name` says on which day Patram read the page: `Patram 1.5 (answers saved on December 24, 2026)`. The page takes the day for its notice from there. Without a day in the name, the notice says "recorded earlier".
- Any other picture gets one `abstain` finding and `document.type` `Unknown`. The page then says "Patram has not read this document" and never that these are Patram's answers.
- It also has the replies for a few made-up rent agreements (`evaluation/rent_demo/`), a demonstration that counts in no result. They go through the PDF upload like any other file.
- If the replies of the final test or of the rent agreements are missing, changed or made for another engine, the app starts without them and writes the reason in its log.

## Words on the page

| `status` | Shown as | With the friendly words, from `outcome` |
|---|---|---|
| `accept` | Accept | `accepted`: Passed |
| `review` | Review | `problem`: Needs your attention, or Misread, please confirm; `unchecked`: Not independently checked, or Hard to read, please check |
| `abstain` | Abstain | `unreadable`: No clear answer |

A finding that belongs to the same `cause` as another one says "Same problem" or "Explained by the misread".

## "Checked by you"

For every value that was not accepted and has an answer or a place on the page, a person can choose one of the readings shown or type what the paper says. This happens only in the browser:

- A problem is decided as a whole: "Where is the mistake?" On the paper, in the typed file (if there is one), or Patram misread it. Or nothing is wrong. For a misreading the person corrects one or more values, and the page calculates sums, products, tax, the order of dates and amounts in words again, exactly and without the backend. The result is the word of the person: it is never "Confirmed".
- Nothing is sent to the backend, and no file is changed.
- `status`, `outcome` and `counts` stay as they are. A checked value never counts as accepted by Kasauti.
- The choice is shown beside the value and stands in the reports. It is gone when the page is loaded again.

## Reports

The browser makes both downloads from the result and the person's choices.

- **CSV**, one row for each finding: answer source, document, typed file, question, item, answer, readings that differ, **Status** (Accept, Review or Abstain), Outcome (the friendly words), checked by a person, what to do, same problem as, reason, impact, independently checked, proof, conflict, suggestion, steps, and for a free question the status of the reading.
- **JSON**: the findings of the API with their `status`, and in addition `answer_source`, `result` (the friendly words), `readings` and `checked_by_a_person`. `problems` lists every problem in plain words with its values and the `decision` of the person: where the mistake is, the corrected values, and whether they fit.
- **Answers to questions.** The engine's `status` is about the reading: the value was read correctly. It does not say that the value answers the question, because every page is asked alone and Patram often gives the nearest value of a page. The browser therefore says "Confirmed" only if the question is exactly the label of the value (without capitals and signs). For any other question:
  - An accepted value says "Read correctly", with its label. If the pages or documents give different answers, it says "Please check", and one line says so first.
  - In both downloads the status of such an answer is Review, never Accept, and it does not count as independently checked. The status of the engine stands apart: in the CSV under "Status of the reading (free question)", in the JSON under `engine`. `different_answers` is true if the pages differ. The `outcome` of an accepted reading is `read_correctly`.
- The answer source says who gave the answers: Patram and the day, `SAMPLE ANSWER prepared in advance, not read by Patram`, or `Not read by Patram`.

## PDFs: `POST /api/pdf`

The engine takes only images. This address turns the pages of a PDF into images, and the page then sends each one to `/api/investigate`, like any other picture. It works the same with a live Patram and with saved answers.

| Field | Required | Meaning |
|---|---|---|
| `file` | yes | A PDF up to 15 MB and 50 pages |
| `pages` | no | Page numbers such as `1,3`, up to 6. Without it, small previews of all pages come back |

```json
{"name": "rent.pdf", "page_count": 3, "most_at_once": 6, "pages": [{"number": 1, "width": 1240, "height": 1755, "image": "data:image/png;base64,..."}]}
```

- **Size:** 150 dots per inch; the longer side has 1,240 to 2,400 pixels. A page that is one scanned picture keeps the picture's own pixels, up to 3,500 on the longer side.
- **Errors:** `pdf_empty`, `not_a_pdf`, `pdf_password`, `pdf_damaged`, `pdf_no_pages`, `pdf_too_large`, `pdf_too_many_pages`, `pdf_page_shape`, `pdf_too_slow`, `pdf_no_such_page`, `pdf_too_many_chosen` and `pdf_busy`, each with a plain sentence.
- **At most two PDFs are drawn at the same time.** Another one waits 3 seconds for a place and then gets `pdf_busy` (503). The rest of the app is not held up.
- **Safety:** the pages are drawn in a separate process with limits for time and memory. Nothing is stored. Scripts are not run and links are not opened.
- **Saved answers** are found by exact pixels. A page of the final test inside a PDF is recognised only if the PDF holds it without loss. Most programs store pictures as JPEG, which changes them a little; then the page is honestly "not read".

**Several pages.** Up to 6 are checked in one go, one after the other. The first one that could be checked is shown at once, while the others go on behind it. Questions wait until the last page is checked, so Patram never gets two pages at a time from this. **Each page is checked alone:** a sum or a name that continues on the next page is not compared, and the web page says so. A question and a typed results file are used for each page. Every page keeps its own result and choices. The CSV and JSON reports hold all checked pages; a page that could not be checked is named as such.

## Several documents: `POST /api/bundle`

Multipart form data: `files` (2 to 6 images) or `sample_id` (a set), and an optional `records`.

- `documents`: for each picture `name`, `same_as` (the number of an identical earlier picture, or null), `error` and `result` (as above, or null).
- `across`: details compared between the documents, each with `label`, `kind`, `outcome` (`differs`, `check`, `agrees`, `single` or `cannot_tell`), `values`, `reason` and `action`. These rows have no `status`, so that column is empty for them in the CSV.
- `same_matter`: whether the documents seem to belong together. `counts`: the number of rows in `across` by `outcome`.
- Kasauti never says which document is right.

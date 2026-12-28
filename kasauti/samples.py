"""The sample documents offered on the web page. All are made up."""
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


@dataclass(frozen=True)
class Sample:
    id: str
    title: str
    description: str
    image: Path
    records: Path | None = None


_IMAGES = ROOT / "test_documents"
SAMPLES = {s.id: s for s in (
    Sample("certificate_problem", "Certificate with a problem", "A degree certificate whose dates do not make sense.",
           _IMAGES / "1_certificate_problem.png"),
    Sample("certificate_correct", "Correct certificate", "The same certificate with believable dates.",
           _IMAGES / "2_certificate_correct.png"),
    Sample("marks_clear", "Mark sheet and typed results", "A clear mark sheet, checked against a typed results file.",
           _IMAGES / "3_marks_clear.png", Path(__file__).parent / "sample_data" / "3_marks_records.csv"),
    Sample("marks_blurred", "Blurred mark sheet", "A blurred, tilted mark sheet that is easy to misread.",
           _IMAGES / "4_marks_blurred.jpg"),
    Sample("letter_problem", "Letter with mismatches", "A letter that gives different details in different places.",
           _IMAGES / "5_letter_problem.png"),
)}

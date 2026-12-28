"""The apps that test_browser.py starts. They read every picture only once with the real text reader, which takes most of the
time otherwise. The part "start" uses the plain app, exactly as run.sh starts it."""
import sys
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from bundle.app import create_app  # noqa: E402
from evaluation import saved_app  # noqa: E402
from conftest import OncePerPage  # noqa: E402
from kasauti.standin import StandInReader  # noqa: E402
from pdf.app import with_pdf  # noqa: E402


def recorded():
    """As run.sh starts it: Patram's recorded answers for the samples and the final test. The part "answers" fails without them."""
    return saved_app.create(ocr=OncePerPage())


def prepared():
    """Prepared answers only, also for the sample sets, as the app is without the recorded ones."""
    with patch("bundle.app.sets.load", return_value=None):
        return with_pdf(create_app(StandInReader(), ocr=OncePerPage()))

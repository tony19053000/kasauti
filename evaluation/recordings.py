"""Raw Patram replies saved on disk, and a Reader that replays them through the engine's real parser.

One reply is one line of JSON in evaluation/recordings/*.jsonl. See evaluation/README.md for the fields.
"""
import hashlib
import json
from dataclasses import dataclass, field
from pathlib import Path
from unittest.mock import patch

from PIL import Image

from evaluation.run_calls import pixel_hash
from kasauti import readers
from kasauti.readers import LiveReader
from kasauti.recorded import REVISION  # replies from another model are not mixed in

SIMULATED = "SIMULATED"
NEEDED = {"image": str, "prompt": str, "reply": str, "revision": str, "versions": dict, "cut_off": bool,
          "sample": int, "max_new_tokens": int, "temperature": (int, float), "seconds": (int, float),
          "input_tokens": int, "output_tokens": int}


class RecordingError(RuntimeError):
    """The recordings cannot be used as they are."""


class MissingReply(RecordingError):
    """Not a ReaderError on purpose: the engine must not treat a missing recording as a hard-to-read page."""


@dataclass(frozen=True)
class Call:
    image: str        # pixel hash
    prompt: str
    max_new_tokens: int
    sample: int = 0   # 0 is the normal reading; 1, 2, ... are repeated readings with this seed
    temperature: float = 0
    picture: Image.Image | None = field(default=None, compare=False, repr=False)
    # What a close-up or a point is about. Only the invented replies of the self-test use these two.
    box: tuple | None = field(default=None, compare=False)
    label: str | None = field(default=None, compare=False)

    @property
    def id(self) -> str:
        key = json.dumps([self.image, self.prompt, self.sample, float(self.temperature)])  # 0 and 0.0 are the same
        return hashlib.sha256(key.encode()).hexdigest()[:20]


class Recordings:
    def __init__(self, records: list[dict] = ()):
        self._by_id: dict[str, dict] = {}
        self._images: set[str] = set()
        for record in records:
            self.add(record)

    @classmethod
    def load(cls, folder: Path) -> "Recordings":
        found = cls()
        for path in sorted(Path(folder).glob("*.jsonl")):
            for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
                try:
                    found.add(json.loads(line))
                except (ValueError, RecordingError) as error:
                    raise RecordingError(f"{path.name}, line {number}: {error}") from None
        return found

    def add(self, record: dict) -> None:
        for name, kind in NEEDED.items():
            if not isinstance(record.get(name), kind):
                raise RecordingError(f"'{name}' is missing or has the wrong type")
        if record["revision"] not in (REVISION, SIMULATED):
            raise RecordingError(f"made with another model revision ({record['revision']})")
        if any(r["revision"] != record["revision"] for r in list(self._by_id.values())[:1]):
            raise RecordingError("real and simulated replies are mixed")
        call = Call(record["image"], record["prompt"], record["max_new_tokens"], record["sample"], record["temperature"])
        old = self._by_id.get(call.id)
        if old and (old["reply"], old["cut_off"]) != (record["reply"], record["cut_off"]):
            raise RecordingError(f"two different replies for the same call {call.id}")
        self._by_id[call.id] = record
        self._images.add(record["image"])

    def __len__(self):
        return len(self._by_id)

    @property
    def simulated(self) -> bool:
        return any(r["revision"] == SIMULATED for r in self._by_id.values())

    @property
    def versions(self) -> list[dict]:
        return [json.loads(v) for v in sorted({json.dumps(r["versions"], sort_keys=True) for r in self._by_id.values()})]

    def digest(self) -> str:
        text = json.dumps([[k, self._by_id[k]["reply"]] for k in sorted(self._by_id)])
        return hashlib.sha256(text.encode()).hexdigest()

    def find(self, call: Call) -> dict:
        record = self._by_id.get(call.id)
        if record is None:
            stale = " Replies exist for this picture, but not for this exact question, so they are out of date." \
                if call.image in self._images else ""
            raise MissingReply(f"No recorded reply for call {call.id}.{stale}")
        # A reply that was cut off early says nothing about what a longer limit would have given.
        if record["cut_off"] and record["max_new_tokens"] < call.max_new_tokens:
            raise MissingReply(f"The reply for call {call.id} was cut off at {record['max_new_tokens']} tokens, "
                               f"but {call.max_new_tokens} are allowed. It must be recorded again.")
        return record


_levelled: dict[str, Image.Image | None] = {}  # by pixel hash; None if the page was level already


def _level_once(image: Image.Image, level_copy=readers.level_copy) -> Image.Image:
    """The engine's own level_copy, but every page is measured only once: about 20 methods read the same page here."""
    key = pixel_hash(image)
    if key not in _levelled:
        level = level_copy(image)
        _levelled[key] = None if level is image else level
    return _levelled[key] or image


class RecordedReader(LiveReader):
    """LiveReader with only the network request replaced: same prompts, same close-up crops, same parser.

    With wanted=[...] it lists missing calls instead of stopping at a missing close-up, spelling or point.
    """

    def __init__(self, recordings: Recordings, sample=0, temperature=0.0, wanted: list | None = None):
        self.recordings, self.sample, self.temperature, self.wanted = recordings, sample, temperature, wanted
        self.name = "SIMULATED answers" if recordings.simulated else "Patram 1.5 (recorded)"
        self.calls, self.seconds, self.reading, self._about = 0, 0.0, None, {}
        self.used: list[dict] = []  # the replies that were needed

    def read(self, document):
        with patch.object(readers, "level_copy", _level_once):
            self.reading = super().read(document)
        return self.reading

    def read_region(self, document, box, kind):
        return self._small(super().read_region, document, box, kind, box=box)

    def spell(self, document, box):
        return self._small(super().spell, document, box, box=box)

    def point(self, document, label, kind):
        return self._small(super().point, document, label, kind, label=label)

    def _small(self, call, *args, **about):
        self._about = about
        try:
            return call(*args)
        except MissingReply:
            if self.wanted is None:
                raise
            return None
        finally:
            self._about = {}

    def ask(self, image, prompt: str, max_tokens: int) -> str:
        """Any other question, used by the 'asked directly' baseline."""
        return self._whole(image, prompt, max_tokens)

    def _ask(self, image, prompt, max_tokens):
        call = Call(pixel_hash(image), prompt, max_tokens, self.sample, self.temperature, image, **self._about)
        self.calls += 1
        try:
            record = self.recordings.find(call)
        except MissingReply:
            if self.wanted is not None:
                self.wanted.append(call)
            raise
        self.seconds += record["seconds"]
        self.used.append(record)
        return record["reply"], record["cut_off"]

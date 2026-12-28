"""Build gpu/patram_probe.ipynb: does Patram give what the Kasauti engine needs?

Uses the engine's own prompts, so run this again if they change:
    .venv/bin/python gpu/make_probe.py
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from kasauti import readers  # noqa: E402

old = json.loads((ROOT / "gpu/patram_kaggle.ipynb").read_text(encoding="utf-8"))
images = "".join(old["cells"][8]["source"]).split("\n")
images = "\n".join(line for line in images if line.startswith("IMAGES = "))
assert images, "embedded images not found"


def code(text):
    return {"cell_type": "code", "metadata": {}, "execution_count": None, "outputs": [],
            "source": text.strip("\n").splitlines(keepends=True)}


prepare = f"""
# 2 - Images and the engine's own prompts
import base64, io, json, os, time
from PIL import Image, ImageFilter
{images}
os.makedirs('/tmp/probe', exist_ok=True)
for name, data in IMAGES.items():
    open('/tmp/probe/' + name, 'wb').write(base64.b64decode(data))
READ_PROMPT = {readers.READ_PROMPT!r}
REGION_PROMPT = {readers.REGION_PROMPT!r}
OUT = []
def run(test, image, prompt, tokens):
    r = ask(Image.open(image), prompt, tokens)
    r['answer'] = r.pop('reply')
    r['looks_bad'] = not r['answer'] or r['answer'].count('!') > len(r['answer']) * 0.5
    r.update(test=test, image=os.path.basename(image), prompt=prompt, max_new_tokens=tokens,
             finished_at=time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()))
    OUT.append(r)
    json.dump({{'revision': REVISION, 'dtype': str(DTYPE), 'versions': VERSIONS, 'load_seconds': LOAD_SECONDS, 'results': OUT}},
              open('/kaggle/working/patram_probe_results.json', 'w'), indent=1, ensure_ascii=False)
    print('=' * 20, test, '|', r['image'], '|', r['seconds'], 's | cut_off', r['cut_off'])
    print(r['answer'][:1500])
"""

structured = """
# 3 - Full structured reading: valid JSON, boxes, both names and both dates in the letter?
for name in IMAGES:
    run('structured', '/tmp/probe/' + name, READ_PROMPT, 2500)
"""

positions = """
# 4 - Can Patram say where something is? Two ways of asking. Values are named, so this tests position only.
WHERE = {'3_marks_clear.png': ['the marks given for Section B', 'the marks given in the Total row'],
         '1_certificate_problem.png': ['the date of birth'], '5_letter_problem.png': ['the name after the word Dear']}
for name, items in WHERE.items():
    for item in items:
        run('box', '/tmp/probe/' + name, f'Give the bounding box of {item} as JSON [left, top, right, bottom] in fractions of the page from 0 to 1. Reply with JSON only.', 64)
        run('point', '/tmp/probe/' + name, f'Point to {item}.', 64)
"""

closeups = """
# 5 - Blind close-ups: Patram is never told the expected value
CROPS = {('3_marks_clear.png', 'number'): [(0.61, 0.50, 0.92, 0.57), (0.61, 0.64, 0.92, 0.71)],
         ('4_marks_blurred.jpg', 'number'): [(0.58, 0.48, 0.93, 0.58), (0.58, 0.61, 0.93, 0.71)],
         ('5_letter_problem.png', 'name'): [(0.06, 0.19, 0.50, 0.25), (0.06, 0.36, 0.50, 0.42)]}
for (name, kind), boxes in CROPS.items():
    page = Image.open('/tmp/probe/' + name).convert('RGB')
    for i, (l, t, r, b) in enumerate(boxes):
        crop = page.crop((int(l * page.width), int(t * page.height), int(r * page.width), int(b * page.height)))
        scale = 768 / max(crop.size)
        path = f"/tmp/probe/crop{i}_{name.split('.')[0]}.png"
        crop.resize((round(crop.width * scale), round(crop.height * scale))).save(path)
        run('closeup', path, REGION_PROMPT % kind, 64)
"""

degraded = """
# 6 - Harder and harder pages: when do confident mistakes start?
ASK = {'3_marks_clear.png': 'Read the marks given for Section A, Section B, Section C and the Total. Reply with JSON only, using null for anything unreadable.',
       '1_certificate_problem.png': 'Read the date of birth, graduation date and certificate number. Reply with JSON only, using null for anything unreadable.',
       '5_letter_problem.png': 'Copy the recipient name in the address, the name after Dear, and the two confirmation dates. Reply with JSON only, using null for anything unreadable.'}
for name, question in ASK.items():
    page = Image.open('/tmp/probe/' + name).convert('RGB')
    for size in (400, 300, 220, 160, 120):
        path = f"/tmp/probe/{name.split('.')[0]}_{size}px.jpg"
        page.resize((size, size), Image.BILINEAR).resize(page.size, Image.BILINEAR).save(path, quality=60)
        run('degraded', path, question, 160)
"""

finish = """
# 7 - Done. Download patram_probe_results.json from Output, the run ends by itself.
print(len(OUT), 'calls,', round(sum(r['seconds'] for r in OUT)), 'seconds of model time')
"""

load = (ROOT / "gpu/patram_load.py").read_text(encoding="utf-8")
title = {"cell_type": "markdown", "metadata": {}, "source": [
    "# Patram probe for Kasauti\n",
    "Private notebook. GPU T4 x2, Internet on, output of patram-model attached. No token needed. Start it with `gpu/kaggle_run.py`."]}
old["cells"] = [title, *map(code, (load, prepare, structured, positions, closeups, degraded, finish))]
(ROOT / "gpu/patram_probe.ipynb").write_text(json.dumps(old, indent=1), encoding="utf-8")
print("Wrote gpu/patram_probe.ipynb")

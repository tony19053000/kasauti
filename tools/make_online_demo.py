"""Writes the online demo: the web app with the saved answers for its samples, as plain files that need no server.

    .venv/bin/python -B tools/make_online_demo.py NEW_FOLDER

It asks the real app (evaluation.saved_app) everything that the page can ask about the samples, and saves the replies as they are.
It changes no answer. web/ stays as it is; the copy gets tools/online.js and one sentence on the start page.
"""
import base64
import hashlib
import json
import re
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from fastapi.testclient import TestClient  # noqa: E402
from evaluation.saved_app import create  # noqa: E402

UNKNOWN = "a question that nobody has asked before"
OTHERS = ["Is a pet allowed?", "Total", "Name", "Date"]


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def plain(question: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[?.!।]+$", "", question.lower())).strip()


def change_page(out: Path) -> None:
    """The start page gets the script that answers from files, and says that it is a demo."""
    shutil.copy(ROOT / "tools/online.js", out / "online.js")
    page = (out / "index.html").read_text(encoding="utf-8")
    note = ('      <p class="hint online">Online demo: press “Try a sample” to see saved results. '
            'To check your own documents, <a href="https://github.com/tony19053000/kasauti">run Kasauti with Patram</a>.</p>\n')
    for old, new in (('<script src="intro.js"></script>', '<script src="online.js"></script>\n<script src="intro.js"></script>'),
                     ('    </form>\n\n    <section class="samples"', note + '    </form>\n\n    <section class="samples"')):
        assert page.count(old) == 1, old
        page = page.replace(old, new)
    (out / "index.html").write_text(page, encoding="utf-8")
    with (out / "home.css").open("a", encoding="utf-8") as css:
        css.write("\n.online{text-align:center;text-wrap:balance}\n")
    (out / ".nojekyll").write_text("")


def main(out: Path) -> None:
    if out.exists():
        sys.exit(f"STOP: {out} exists already. Choose a new folder.")
    shutil.copytree(ROOT / "web", out)
    change_page(out)
    answers = out / "answers"
    answers.mkdir()
    app = TestClient(create())
    count = 0

    def get(path: str, change=lambda body: body) -> dict:
        body = app.get("/api/" + path).json()
        target = answers / (path + ".json")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(change(body), ensure_ascii=False), encoding="utf-8")
        return body

    def keep_file(url: str) -> str:
        """The picture or PDF behind an address of the app, as a file with the right ending. Returns its new address."""
        reply = app.get(url)
        assert reply.status_code == 200, url
        ending = {"image/png": ".png", "image/jpeg": ".jpg", "application/pdf": ".pdf"}[reply.headers["content-type"].split(";")[0]]
        new = "files" + url.removeprefix("/api") + ending
        (out / new).parent.mkdir(parents=True, exist_ok=True)
        (out / new).write_bytes(reply.content)
        return new

    def files_in(body):
        if isinstance(body, dict):
            return {k: keep_file(v) if k in ("url", "image_url") else files_in(v) for k, v in body.items()}
        return [files_in(v) for v in body] if isinstance(body, list) else body

    def post(path: str, data: dict, files: dict | None = None, question: str | None = None) -> dict:
        nonlocal count
        sent = {**data, **({"question": UNKNOWN if question == "*" else question} if question else {})}
        reply = app.post(path, data=sent, files=files)
        parts = [f"{k}={v}" for k, v in data.items()] + [f"{k}={sha(v[1])}" for k, v in (files or {}).items()]
        if question:
            parts.append("question=" + plain(question))
        key = sha("\n".join([path, *sorted(parts)]).encode())[:24]
        (answers / f"{key}.json").write_text(json.dumps({"status": reply.status_code, "body": reply.json()}, ensure_ascii=False), encoding="utf-8")
        count += 1
        return reply.json()

    def labels(*results) -> list[str]:
        found = {f["label"]: None for r in results for f in r.get("findings", []) if f.get("label")}
        return ["*", *found, *(o for o in OTHERS if o not in found)]

    def modes(*results):
        return {r["reader"]["mode"] for r in results if r.get("reader")}

    get("health")
    seen = {}
    for sample in get("samples", files_in)["samples"]:
        result = post("/api/investigate", {"sample_id": sample["id"]})
        seen[sample["title"]] = modes(result)
        for question in labels(result):
            post("/api/investigate", {"sample_id": sample["id"]}, question=question)
    for one in get("try", files_in)["documents"]:
        data = app.get(one["url"]).content
        if one["name"].endswith(".pdf"):
            first = post("/api/pdf", {}, {"file": (one["name"], data, "application/pdf")})
            numbers = [str(n + 1) for n in range(first["page_count"])]
            pages = {}
            for chosen in [",".join(numbers), *(numbers if len(numbers) > 1 else [])]:
                for page in post("/api/pdf", {"pages": chosen}, {"file": (one["name"], data, "application/pdf")})["pages"]:
                    head, code = page["image"].split(",", 1)
                    pages[page["number"]] = (f"{one['name']}, page {page['number']}", base64.b64decode(code), head[5:].split(";")[0])
        else:
            pages = {1: (one["name"], data, "image/jpeg")}
        results = [post("/api/investigate", {}, {"file": file}) for file in pages.values()]
        seen[one["name"]] = modes(*results)
        for question in labels(*results):
            for file in pages.values():
                post("/api/investigate", {}, {"file": file}, question)
    for group in get("bundle/samples", files_in)["samples"]:
        reply = post("/api/bundle", {"sample_id": group["id"]})
        seen[group["title"]] = {reply["reader"]["mode"]}

    print(f"{count} saved replies, {sum(f.stat().st_size for f in out.rglob('*') if f.is_file()) / 1e6:.1f} MB in {out}")
    for name, mode in seen.items():
        print(f"  {name}: {', '.join(sorted(mode))}")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    main(Path(sys.argv[1]))

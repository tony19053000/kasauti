"""gpu/serve.py without a GPU: an invented Patram behind the real server, asked by Kasauti's own live reader."""
import importlib.util
import threading
from http.server import HTTPServer
from pathlib import Path

import httpx
import pytest
from PIL import Image

from kasauti.readers import LiveReader

spec = importlib.util.spec_from_file_location("serve", Path(__file__).resolve().parent.parent / "gpu" / "serve.py")
serve = importlib.util.module_from_spec(spec)
spec.loader.exec_module(serve)


@pytest.fixture
def server():
    asked = []

    def ask(picture, prompt, limit):
        asked.append((picture, prompt, limit))
        if prompt == "break":
            raise RuntimeError("CUDA out of memory: secret text")
        return ("नमस्ते", limit < 10)

    http = HTTPServer(("127.0.0.1", 0), serve.handler(ask))
    threading.Thread(target=http.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{http.server_port}/v1", asked
    http.shutdown()
    http.server_close()


def test_kasauti_can_ask_it(server):
    url, asked = server
    reader = LiveReader(url, "patram")
    assert reader._ask(Image.new("RGB", (30, 20), "white"), "Read this.", 50) == ("नमस्ते", False)
    assert reader._ask(Image.new("RGB", (30, 20), "white"), "Read this.", 5) == ("नमस्ते", True)
    picture, prompt, limit = asked[0]
    assert picture.startswith(b"\x89PNG") and (prompt, limit) == ("Read this.", 50)


def body(url="data:image/png;base64,AAAA", text="Read", tokens=50):
    return {"max_tokens": tokens, "messages": [{"role": "user", "content": [
        {"type": "image_url", "image_url": {"url": url}}, {"type": "text", "text": text}]}]}


@pytest.mark.parametrize("wrong", [{}, [], {"messages": []}, body(url="http://example.com/a.png"), body(url="data:image/png;base64,***"),
                                   body(text=5), body(tokens=0), body(tokens=10**9), body(tokens=True)])
def test_anything_else_is_refused_before_patram_is_asked(server, wrong):
    url, asked = server
    assert httpx.post(url + "/chat/completions", json=wrong).status_code == 400
    assert asked == []


def test_a_failure_is_an_error_without_details(server):
    reply = httpx.post(server[0] + "/chat/completions", json=body(text="break"))
    assert reply.status_code == 500 and "secret" not in reply.text


def test_it_uses_the_version_and_the_loop_rule_of_the_recordings():
    source = (Path(serve.__file__).parent / "patram_load.py").read_text(encoding="utf-8")
    assert f"REVISION = '{serve.REVISION}'" in source and f"SAME_LINES = {serve.SAME_LINES} " in source
    assert serve.in_a_loop("? | ?\n" * 12) and not serve.in_a_loop("? | ?\n" * 11)

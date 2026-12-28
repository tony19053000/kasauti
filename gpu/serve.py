"""Runs Patram 1.5 on your own GPU, so that Kasauti can read any document you upload.

You need about 24 GB of GPU memory in total (one card, or two of 15 GB) and access to the model on Hugging Face:
open https://huggingface.co/bharatgenai/Patram1.5-7B, accept its terms, then sign in with `hf auth login`.

    pip install torch torchvision transformers==4.57.6 accelerate==1.15.0 einops pillow
    python gpu/serve.py

Then put these two lines in a file named .env next to run.sh, and start ./run.sh:

    PATRAM_URL=http://127.0.0.1:8001/v1
    PATRAM_MODEL=patram

It answers one question at a time, with the same model version and settings as our recorded replies. It listens only on
this computer. It has no password, so do not open it to a network.
"""
import argparse
import base64
import io
import json
from http.server import BaseHTTPRequestHandler, HTTPServer

MODEL, REVISION = "bharatgenai/Patram1.5-7B", "02bef1fe7f87ee19288aacca852a7314567e3d96"
MAX_BODY, MAX_TOKENS = 60_000_000, 4096
SAME_LINES = 12  # so many identical lines in a row are a loop: Patram would write them until the token limit


def in_a_loop(text: str) -> bool:
    lines = [line.strip() for line in text.split("\n")[:-1] if line.strip()][-SAME_LINES:]
    return len(lines) == SAME_LINES and len(set(lines)) == 1


def question(body: dict) -> tuple[bytes, str, int]:
    """The picture, the prompt and the limit of one request in the usual chat format. ValueError if it is anything else."""
    try:
        [message] = body["messages"]
        parts = {part["type"]: part for part in message["content"]}
        head, _, data = parts["image_url"]["image_url"]["url"].partition(",")
        prompt, limit = parts["text"]["text"], body["max_tokens"]
    except (KeyError, TypeError, ValueError, AttributeError):
        raise ValueError("One message with one picture, one text and max_tokens is needed.") from None
    if not (head.startswith("data:image/") and head.endswith(";base64")):
        raise ValueError("The picture must be inside the request. Addresses are never opened.")
    if not isinstance(prompt, str) or type(limit) is not int or not 1 <= limit <= MAX_TOKENS:
        raise ValueError(f"The text must be text, and max_tokens a number from 1 to {MAX_TOKENS}.")
    return base64.b64decode(data, validate=True), prompt, limit


def load(source: str):
    """ask(picture, prompt, limit) -> (reply, cut off)"""
    import torch
    from PIL import Image
    from transformers import AutoModelForImageTextToText, AutoProcessor, StoppingCriteriaList

    if not torch.cuda.is_available():
        raise SystemExit("No GPU was found. Kasauti's samples and results work without one.")
    version = {"revision": REVISION} if source == MODEL else {}
    cards = torch.cuda.device_count()
    room = {"max_memory": {card: "12GiB" for card in range(cards)}} if cards > 1 else {}  # leave space for the picture
    processor = AutoProcessor.from_pretrained(source, trust_remote_code=True, **version)
    model = AutoModelForImageTextToText.from_pretrained(source, trust_remote_code=True, torch_dtype=torch.float16,
                                                        device_map="auto", **room, **version).eval()
    if {str(place) for place in model.hf_device_map.values()} & {"cpu", "disk"}:
        raise SystemExit("The GPU is too small for Patram.")
    ends = model.generation_config.eos_token_id
    ends = set(ends) if isinstance(ends, (list, tuple)) else {ends}
    tokenizer = processor.tokenizer

    def ask(picture: bytes, prompt: str, limit: int) -> tuple[str, bool]:
        image = Image.open(io.BytesIO(picture)).convert("RGB")
        text = tokenizer.apply_chat_template([{"role": "user", "content": [{"type": "image"}, {"type": "text", "text": prompt}]}],
                                             tokenize=False, add_generation_prompt=True)
        inputs = processor(text=text, images=[image], return_tensors="pt").to(model.device)
        if "pixel_values" in inputs and inputs["pixel_values"].is_floating_point():
            inputs["pixel_values"] = inputs["pixel_values"].to(torch.float16)
        before, looped = int(inputs["input_ids"].shape[1]), []

        def stop(tokens, scores, **_):
            if (tokens.shape[1] - before) % 16 == 0 and in_a_loop(tokenizer.decode(tokens[0, before:])):
                looped.append(True)
            return torch.full((tokens.shape[0],), bool(looped), dtype=torch.bool, device=tokens.device)

        with torch.inference_mode():
            new = model.generate(**inputs, max_new_tokens=limit, do_sample=False,
                                 stopping_criteria=StoppingCriteriaList([stop]))[:, before:]
        ended = new.shape[1] > 0 and int(new[0, -1]) in ends
        return processor.post_process_image_text_to_text(new)[0].strip(), bool(looped) or new.shape[1] >= limit and not ended

    return ask


def handler(ask):
    class Handler(BaseHTTPRequestHandler):
        def send(self, status: int, data: dict) -> None:
            body = json.dumps(data, ensure_ascii=False).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            self.send(200, {"object": "list", "data": [{"id": "patram", "object": "model"}]})

        def do_POST(self):
            try:
                size = int(self.headers.get("Content-Length") or 0)
                if not self.path.endswith("/chat/completions") or not 0 < size <= MAX_BODY:
                    return self.send(400, {"error": {"message": "Send a chat request to /v1/chat/completions."}})
                picture, prompt, limit = question(json.loads(self.rfile.read(size)))
                reply, cut_off = ask(picture, prompt, limit)
            except (ValueError, OSError) as error:  # not the usual format, or not a picture
                return self.send(400, {"error": {"message": str(error)}})
            except RuntimeError as error:  # for example, the GPU has no memory left
                print("Patram failed:", type(error).__name__, flush=True)
                return self.send(500, {"error": {"message": "Patram could not answer."}})
            self.send(200, {"object": "chat.completion", "model": "patram", "choices": [
                {"index": 0, "message": {"role": "assistant", "content": reply}, "finish_reason": "length" if cut_off else "stop"}]})

        def log_message(self, *_):  # nothing about a document is written anywhere
            pass

    return Handler


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--model", default=MODEL, help="a folder with the model, if you have it already")
    parser.add_argument("--port", type=int, default=8001)
    a = parser.parse_args()
    server = HTTPServer(("127.0.0.1", a.port), handler(load(a.model)))
    print(f"Patram is ready at http://127.0.0.1:{a.port}/v1", flush=True)
    server.serve_forever()

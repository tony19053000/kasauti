# Loads Patram 1.5 from the private copy made by patram_model.ipynb. No token, no download.
# This whole file becomes one notebook cell, so the probe and the evaluation batches load Patram the same way.
# It gives: ask(image, prompt, max_new_tokens, temperature, seed), REVISION, VERSIONS, DTYPE, LOAD_SECONDS.
import json, os, platform, subprocess, sys, time

REVISION = '02bef1fe7f87ee19288aacca852a7314567e3d96'
INPUT = '/kaggle/input'
LOCAL = '/tmp/patram'
COPY_LIMIT = 420  # seconds. Measured: 142 MB/s, so about 2 minutes for everything


def find_model():
    """The folder of the copy, or a clear error before anything slow starts."""
    copies = [folder for folder, _, files in os.walk(INPUT, followlinks=True) if 'patram_copy.json' in files]
    if not copies:
        raise RuntimeError('STOP: no patram_copy.json under /kaggle/input. Attach the output of the patram-model notebook.')
    found = {folder: json.load(open(os.path.join(folder, 'patram_copy.json'))) for folder in copies}
    right = [folder for folder, copy in found.items() if copy.get('revision') == REVISION]
    if not right:
        raise RuntimeError(f"STOP: wrong model revision {[c.get('revision') for c in found.values()]}, expected {REVISION}.")
    model = os.path.join(right[0], 'patram')
    try:
        needed = set(json.load(open(os.path.join(model, 'model.safetensors.index.json')))['weight_map'].values())
    except (OSError, ValueError, KeyError) as error:
        raise RuntimeError(f'STOP: the model index cannot be read: {error}') from None
    missing = sorted(f for f in needed | {'config.json', 'tokenizer.json'} if not os.path.exists(os.path.join(model, f)))
    if missing:
        raise RuntimeError(f'STOP: files are missing from the copy: {missing}')
    size = sum(os.path.getsize(os.path.join(d, f)) for d, _, files in os.walk(model) for f in files)
    if size != found[right[0]]['bytes']:
        raise RuntimeError(f"STOP: the copy is {size} bytes, expected {found[right[0]]['bytes']}.")
    return model


def copy_to_local(source):
    """Kaggle's input folder is network storage. It is fast (142 MB/s) only when one file at a time is read from start to
    end. Loading the model straight from it took 43 minutes, and copying with several threads ran at 3 MB/s."""
    start, done = time.time(), 0
    total = sum(os.path.getsize(os.path.join(d, f)) for d, _, files in os.walk(source) for f in files)
    for folder, _, files in os.walk(source):
        target = os.path.join(LOCAL, os.path.relpath(folder, source))
        os.makedirs(target, exist_ok=True)
        for name in sorted(files):
            with open(os.path.join(folder, name), 'rb') as a, open(os.path.join(target, name), 'wb') as b:
                while piece := a.read(16 << 20):
                    b.write(piece)
                    done += len(piece)
                    took = time.time() - start
                    if took > 60 and took / done * total > COPY_LIMIT:
                        raise RuntimeError(f'STOP: copying is too slow, {done / 1e6 / took:.0f} MB/s. Ending early to save GPU time.')
    if done != total:
        raise RuntimeError(f'STOP: {done} of {total} bytes were copied.')
    print(f'Copied {done / 1e9:.1f} GB in {time.time() - start:.0f} s', flush=True)
    return LOCAL


MODEL_DIR = copy_to_local(find_model())
print('Model:', MODEL_DIR, '| revision', REVISION)
import torch
if torch.cuda.device_count() != 2:
    raise RuntimeError(f'STOP: {torch.cuda.device_count()} GPUs found, 2 are needed. Set the accelerator to GPU T4 x2.')

# Kaggle's own transformers is too new. It must not be imported before this install.
subprocess.run([sys.executable, '-m', 'pip', '-q', 'install', 'transformers==4.57.6', 'accelerate==1.15.0', 'einops'], check=True)
import accelerate, torchvision, transformers
if transformers.__version__ != '4.57.6':
    raise RuntimeError(f'STOP: transformers {transformers.__version__} is loaded, 4.57.6 is needed.')
VERSIONS = {'python': platform.python_version(), 'torch': torch.__version__, 'cuda': torch.version.cuda,
            'transformers': transformers.__version__, 'accelerate': accelerate.__version__,
            'torchvision': torchvision.__version__}
print(VERSIONS)

from transformers import AutoModelForImageTextToText, AutoProcessor, StoppingCriteriaList
DTYPE = torch.float16  # the T4 has no native bfloat16
_start = time.time()
processor = AutoProcessor.from_pretrained(MODEL_DIR, trust_remote_code=True)
model = AutoModelForImageTextToText.from_pretrained(MODEL_DIR, trust_remote_code=True, torch_dtype=DTYPE,
                                                    device_map='auto', max_memory={0: '12GiB', 1: '12GiB'}).eval()
LOAD_SECONDS = round(time.time() - _start, 1)
_places = {str(place) for place in model.hf_device_map.values()}
if _places & {'cpu', 'disk'}:
    raise RuntimeError(f'STOP: parts of the model are not on a GPU: {_places}')
print('Loaded in', LOAD_SECONDS, 's on', sorted(_places))
_ends = model.generation_config.eos_token_id
_ends = set(_ends) if isinstance(_ends, (list, tuple)) else {_ends}


SAME_LINES = 12  # so many identical lines in a row are a loop: Patram would write them until the token limit


def in_a_loop(text):
    """The last SAME_LINES finished lines, without empty ones, are all the same."""
    lines = [line.strip() for line in text.split('\n')[:-1] if line.strip()][-SAME_LINES:]
    return len(lines) == SAME_LINES and len(set(lines)) == 1


def ask(image, prompt, max_new_tokens, temperature=0, seed=0):
    """One fresh question, as in the official examples. temperature 0 always gives the same answer."""
    messages = [{'role': 'user', 'content': [{'type': 'image'}, {'type': 'text', 'text': prompt}]}]
    text = processor.tokenizer.apply_chat_template(messages, tokenize=False, add_generation_prompt=True)
    inputs = processor(text=text, images=[image.convert('RGB')], return_tensors='pt').to(model.device)
    if 'pixel_values' in inputs and inputs['pixel_values'].is_floating_point():
        inputs['pixel_values'] = inputs['pixel_values'].to(DTYPE)
    how = {'do_sample': False}
    if temperature:
        torch.manual_seed(seed)
        how = {'do_sample': True, 'temperature': temperature}
    before, start = int(inputs['input_ids'].shape[1]), time.time()
    looped = []

    def stop(tokens, scores, **_):  # looks every 16 tokens, and only looks: a reply without a loop stays as it is
        if (tokens.shape[1] - before) % 16 == 0 and in_a_loop(processor.tokenizer.decode(tokens[0, before:])):
            looped.append(True)
        return torch.full((tokens.shape[0],), bool(looped), dtype=torch.bool, device=tokens.device)
    with torch.inference_mode():
        new = model.generate(**inputs, max_new_tokens=max_new_tokens, stopping_criteria=StoppingCriteriaList([stop]), **how)[:, before:]
    count = int(new.shape[1])
    ended = count > 0 and int(new[0, -1]) in _ends
    return {'reply': processor.post_process_image_text_to_text(new)[0].strip(), 'cut_off': bool(looped) or count >= max_new_tokens and not ended,
            'seconds': round(time.time() - start, 2), 'input_tokens': before, 'output_tokens': count}

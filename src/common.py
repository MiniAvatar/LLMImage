import hashlib
import json
import os
import re
import unicodedata
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PDF_CACHE = Path(os.environ.get('LLMIMAGE_PDF_CACHE') or ROOT/'cache').expanduser().resolve()
PAPER_STORE = Path(os.environ.get('LLMIMAGE_PAPER_STORE') or ROOT/'media/papers').expanduser().resolve()

def normalize(text):
    text = unicodedata.normalize('NFKD', text).casefold()
    return re.sub(r'[^a-z0-9\u3400-\u9fff]', '', text)

def identifier(title):
    return 'L' + hashlib.sha256(normalize(title).encode()).hexdigest()[:10]

def js(obj):
    return json.dumps(obj, ensure_ascii=False, separators=(',', ':'), allow_nan=False)

def read(path):
    return json.loads(Path(path).read_text(encoding='utf-8-sig'))

def rows(path):
    with Path(path).open(encoding='utf-8-sig') as f:
        for line in f:
            if line.strip():
                yield json.loads(line)

def save(path, data):
    path = Path(path)
    path.parent.mkdir(exist_ok=True, parents=True)
    temp = path.with_name(path.name + '.' + str(os.getpid()) + '.part')
    if isinstance(data, bytes):
        temp.write_bytes(data)
    else:
        temp.write_text(data if isinstance(data, str) else js(data), encoding='utf8')
    temp.replace(path)

def write_rows(path, data):
    save(path, ''.join(js(x)+'\n' for x in data))

def log(path, data):
    path = Path(path)
    path.parent.mkdir(exist_ok=True, parents=True)
    with path.open('a', encoding='utf8') as f:
        f.write(js(data)+'\n')

import argparse
import base64
import hashlib
import os
from pathlib import Path
import re


def token(script):
    key = hashlib.sha256(script.encode("utf-8")).digest()
    return "'sha256-" + base64.b64encode(key).decode("ascii") + "'"


def read_script(folder, name, digest):
    raw = (folder / name).read_bytes()
    if not hashlib.sha256(raw).hexdigest().startswith(digest):
        raise ValueError("Unexpected script digest for " + name)
    text = raw.decode("utf-8").replace("\r\n", "\n").replace("\r", "\n")
    if "</script" in text.lower():
        raise ValueError("Unsafe script terminator in " + name)
    return text


def render(folder):
    html = (folder / "index.html").read_text("utf-8")
    headers = (folder / "_headers").read_text("utf-8")
    tag = re.search(r'<script defer fetchpriority="high" src="(v/([a-f0-9]{14})/app\.js)"></script>', html)
    policy = re.search(r"Content-Security-Policy: (.+)", headers)
    if not tag or not policy or "script-src" in policy[1]:
        raise ValueError("Expected an unmodified LLMImage Pages build")
    code = read_script(folder, tag[1], tag[2])
    rule = policy[1].rstrip("; ") + "; script-src 'self' " + token(code)
    headers = headers.replace(policy[1], rule)
    if html.count(tag[0]) != 1 or html.count("</body>") != 1 or headers.count(token(code)) != 1:
        raise ValueError("Unexpected page format")
    html = html.replace(tag[0], "").replace("</body>", "<script>" + code + "</script>\n</body>")
    cache = "public, max-age=300, stale-while-revalidate=3600"
    for route in ("/", "/index.html"):
        prefix = route + "\n  Cache-Control: "
        headers = headers.replace(prefix + "no-cache", prefix + cache)
    return {"index.html": html, "_headers": headers}


def prepare(source, target):
    source = source.resolve(strict=True)
    target = target.resolve()
    if target.is_relative_to(source) or target.exists():
        raise ValueError("Choose a new directory outside the input site")
    allowed = re.compile(
        r"index\.html|_headers|404\.html|image\.html|v/[a-f0-9]{14}/(?:[a-z]+/)?[a-z0-9]+\.js"
        r"|media/(?:talks/)?[a-f0-9]{2}/[a-zA-Z0-9_.-]+\.webp|b/[a-f0-9]{22}\.bin"
    )
    files = []
    for item in source.rglob("*"):
        if item.is_symlink() or getattr(item, "is_junction", lambda: False)():
            raise ValueError("Unexpected link in " + str(item))
        if item.is_dir():
            continue
        name = item.relative_to(source).as_posix()
        if not allowed.fullmatch(name) or not item.is_file():
            raise ValueError("Unexpected file " + name)
        files.append(name)
    if "404.html" not in files or len(files) > 20000:
        raise ValueError("Check the 404 page and Pages file count")
    updated = render(source)
    target.mkdir(parents=True)
    for name in files:
        if name in updated:
            continue
        dest = target / name
        dest.parent.mkdir(exist_ok=True, parents=True)
        os.link(source / name, dest)
    for name, text in updated.items():
        (target / name).write_bytes(text.encode("utf-8"))
    print(f"Prepared {len(files)} files in {target}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Prepare a same-volume Pages deployment with a single mobile entry request.")
    parser.add_argument("source", type=Path)
    parser.add_argument("target", type=Path)
    args = parser.parse_args()
    prepare(args.source, args.target)

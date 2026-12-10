import hashlib, re

def sha256_file(path, chunk=1 << 20) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(chunk), b""):
            h.update(b)
    return h.hexdigest()

def safe_filename(name: str) -> str:
    name = re.sub(r"[^\w.\- ]", "_", name.replace("\\", "/").split("/")[-1])
    return name[:150] or "file"

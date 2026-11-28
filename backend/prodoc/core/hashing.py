import hashlib


def sha256(data: bytes) -> str:
    return "sha256:" + hashlib.sha256(data).hexdigest()

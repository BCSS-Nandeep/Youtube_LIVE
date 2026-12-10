"""API keys for outside clients. Only the hash is stored, so a key is shown once."""
import hashlib
import secrets


def hash_key(key: str) -> str:
    return hashlib.sha256(key.encode()).hexdigest()


def issue_key(client) -> str:
    """Give the client a new key, replacing any old one."""
    key = secrets.token_urlsafe(32)
    client.key_hash = hash_key(key)
    return key

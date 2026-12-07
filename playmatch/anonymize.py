"""Anonimização de SteamIDs (RF10, RNF02).

O SteamID é transformado em HMAC-SHA256 com um salt secreto antes de qualquer gravação.
O salt vem da variável de ambiente PLAYMATCH_SALT (GitHub Secrets) e nunca fica no repositório.
"""
import hashlib
import hmac
import os


class MissingSaltError(RuntimeError):
    pass


def get_salt() -> bytes:
    salt = os.environ.get("PLAYMATCH_SALT")
    if not salt:
        raise MissingSaltError("Defina PLAYMATCH_SALT (segredo) antes de coletar dados.")
    return salt.encode("utf-8")


def hash_steamid(steamid: str | int, salt: bytes | None = None) -> str:
    """Mesmo SteamID + mesmo salt -> mesmo hash; sem o salt não é possível reverter."""
    salt = salt if salt is not None else get_salt()
    digest = hmac.new(salt, str(steamid).encode("utf-8"), hashlib.sha256).hexdigest()
    return "s_" + digest[:32]

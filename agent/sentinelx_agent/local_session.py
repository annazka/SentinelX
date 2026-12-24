import json
import os
from pathlib import Path
from tempfile import NamedTemporaryFile


def save_session(path: Path, auth: dict) -> None:
    token, refresh = auth.get("access_token"), auth.get("refresh_token")
    if not token or not refresh:
        return
    with NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False) as stream:
        temporary = Path(stream.name)
        json.dump({"refresh_token": refresh}, stream)
    try:
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)

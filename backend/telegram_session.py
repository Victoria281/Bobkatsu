"""Optional first-deploy bootstrap from a privately supplied SQLite session backup."""
import base64
import os
import threading
from pathlib import Path

_lock=threading.Lock()


def session_path():
    path=Path(os.environ['TELEGRAM_SESSION_PATH'])
    target=path if str(path).endswith('.session') else Path(str(path)+'.session')
    with _lock:
        target.parent.mkdir(parents=True,exist_ok=True)
        encoded=os.getenv('TELEGRAM_SESSION_BASE64','').strip()
        seed_file=os.getenv('TELEGRAM_SESSION_BASE64_FILE','').strip()
        if not target.exists() and not encoded and seed_file:
            encoded=Path(seed_file).read_text(encoding='utf-8').strip()
        if encoded and not target.exists():
            try:
                data=base64.b64decode(encoded,validate=True)
                if not data.startswith(b'SQLite format 3\x00'):
                    raise ValueError('Invalid format')
            except Exception:
                raise ValueError('TELEGRAM_SESSION_BASE64 is not a valid SQLite session backup') from None
            descriptor=os.open(target,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
            with os.fdopen(descriptor,'wb') as output:
                output.write(data)
    return str(path)

"""Pipe the private session backup into your clipboard. Never run this in public logs."""
import base64
import os
import sqlite3
import sys
import tempfile
from pathlib import Path
from dotenv import load_dotenv


def main():
    load_dotenv()
    path=Path(os.environ['TELEGRAM_SESSION_PATH'])
    if not str(path).endswith('.session'):
        path=Path(str(path)+'.session')
    if not path.is_file():
        raise SystemExit('No local session found. Run scripts/telegram_login.py first.')
    with tempfile.TemporaryDirectory() as directory:
        backup=Path(directory)/'session.sqlite'
        source=sqlite3.connect(path.resolve().as_uri()+'?mode=ro',uri=True)
        destination=sqlite3.connect(backup)
        try:
            source.backup(destination)
        finally:
            destination.close()
            source.close()
        sys.stdout.write(base64.b64encode(backup.read_bytes()).decode('ascii'))


if __name__=='__main__':
    main()

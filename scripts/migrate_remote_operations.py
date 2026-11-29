"""Explicit migration for existing live SQLite operations. Never auto-promotes demo state."""
import argparse
import json
import sqlite3
from pathlib import Path
from dotenv import load_dotenv


def migrate(repository, source):
    if repository.demo:
        raise ValueError('Remote migration requires APP_MODE=live')
    path=Path(source).resolve()
    if not path.is_file():
        raise ValueError('The selected live operations database does not exist')
    connection=sqlite3.connect(path.as_uri()+'?mode=ro',uri=True)
    try:
        available={r[0] for r in connection.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        changes=[]
        for namespace in ('jobs','buyer_sync','contacts','import_preferences'):
            if namespace not in available:
                continue
            for key,payload in connection.execute(f'SELECT id,payload FROM {namespace}'):
                current=repository.job(key) if namespace=='jobs' else repository.operational(namespace,key)
                if current is None:
                    changes.append((namespace,key,json.loads(payload)))
        if changes:
            repository.operational_batch(changes)
        return len(changes)
    finally:
        connection.close()


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source',help='Path to a stopped LIVE operations.sqlite database')
    parser.add_argument('--confirm-live-source',action='store_true',required=True,help='Confirm this database contains live operations, not demo data')
    args=parser.parse_args()
    load_dotenv()
    from backend.store import Repository
    repository=Repository()
    repository.initialize()
    print('Migrated',migrate(repository,args.source),'missing operational records to Google Sheets. Existing records were retained.')

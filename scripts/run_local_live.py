"""Run one local live backend and Vite against the configured Sheets database.

Production must be idle. This launcher never starts an import or deploys anything.
"""
import os
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import time

from dotenv import dotenv_values

ROOT = Path(__file__).resolve().parents[1]


def configuration():
    env = dict(os.environ)
    env.update({k: v for k, v in dotenv_values(ROOT / '.env').items() if v is not None})
    env.update({k: v for k, v in dotenv_values(ROOT / 'secrets/local-live.env').items() if v is not None})
    env.update(APP_MODE='live', FRONTEND_URL='http://localhost:5173',
               BACKEND_URL='http://localhost:8000', COOKIE_SECURE='false', STATIC_DIR='',
               PYTHONUNBUFFERED='1')
    return env


def preflight(env):
    for name in ('GOOGLE_SHEET_ID', 'GOOGLE_SERVICE_ACCOUNT_JSON_PATH',
                 'TELEGRAM_API_ID', 'TELEGRAM_API_HASH', 'TELEGRAM_SESSION_PATH',
                 'ADMIN_PASSWORD_HASH', 'JWT_SECRET'):
        if not env.get(name):
            raise ValueError(f'Missing {name}; configure .env or secrets/local-live.env.')
    if len(env['JWT_SECRET']) < 32:
        raise ValueError('JWT_SECRET must contain at least 32 characters.')
    if not Path(env['GOOGLE_SERVICE_ACCOUNT_JSON_PATH']).is_file():
        raise ValueError('Set the service-account file path in secrets/local-live.env.')
    session = Path(env['TELEGRAM_SESSION_PATH'])
    if session.suffix != '.session':
        session = Path(str(session) + '.session')
    if not session.is_file():
        raise ValueError('Local Telegram session missing. Authenticate locally first.')
    for port in (8000, 5173):
        with socket.socket() as sock:
            sock.bind(('127.0.0.1', port))
    if not (ROOT / 'node_modules/vite/bin/vite.js').is_file() or not shutil.which('node'):
        raise ValueError('Install Node and run npm.cmd ci before starting.')

    # Read directly: constructing the app Repository can recover/write job state.
    from google.oauth2.service_account import Credentials
    from googleapiclient.discovery import build
    sys.path.insert(0, str(ROOT))
    from backend.remote_operations import records
    credentials = Credentials.from_service_account_file(
        env['GOOGLE_SERVICE_ACCOUNT_JSON_PATH'],
        scopes=['https://www.googleapis.com/auth/spreadsheets.readonly'])
    service = build('sheets', 'v4', credentials=credentials, cache_discovery=False)
    result = service.spreadsheets().values().get(
        spreadsheetId=env['GOOGLE_SHEET_ID'], range="'Remote_Operations'!A2:C").execute()
    import json
    rows = [json.loads(row[2]) for row in result.get('values', []) if len(row) >= 3]
    active = [job for job in records({'Remote_Operations': rows}, 'jobs')
              if job.get('job_status') in ('running', 'pending')]
    if active:
        raise ValueError('Sheets still contains a running/pending import. Pause it on production '
                         'and wait for confirmation before starting locally. '
                         'This launcher has not changed those jobs.')


def main():
    os.chdir(ROOT)
    env = configuration()
    children = []
    try:
        preflight(env)
        print('Production must remain idle while this local app is in use.', flush=True)
        print('Live Google Sheets enabled. Open http://localhost:5173 and use your admin password.', flush=True)
        print('Imports are manual. Use Telegram Import / Import History to resume. Ctrl+C stops both servers.', flush=True)
        children.append(subprocess.Popen([
            sys.executable, '-m', 'uvicorn', 'backend.app:app', '--host', '127.0.0.1',
            '--port', '8000', '--workers', '1'], cwd=ROOT, env=env))
        children.append(subprocess.Popen([
            shutil.which('node'), str(ROOT / 'node_modules/vite/bin/vite.js'),
            '--host', '127.0.0.1', '--port', '5173', '--strictPort'], cwd=ROOT, env=env))
        while all(child.poll() is None for child in children):
            time.sleep(0.5)
        raise RuntimeError('A local server exited. Check its output above.')
    except KeyboardInterrupt:
        pass
    except Exception as error:
        # Credential library exceptions may embed request URLs; keep them private.
        if isinstance(error, (ValueError, OSError, RuntimeError)):
            print(str(error), file=sys.stderr)
        else:
            print(f'Preflight failed ({type(error).__name__}). Check local credentials, '
                  'network access and spreadsheet permissions.', file=sys.stderr)
        return 1
    finally:
        for child in children:
            if child.poll() is None:
                child.terminate()
        for child in children:
            try:
                child.wait(timeout=5)
            except subprocess.TimeoutExpired:
                child.kill()
                child.wait()
    return 0


if __name__ == '__main__':
    sys.exit(main())

"""Serve only the built public frontend. API misses must remain API errors."""
from pathlib import Path
from fastapi import HTTPException
from fastapi.responses import FileResponse, RedirectResponse


def install_frontend(app, directory):
    root=Path(directory).resolve()
    if not (root/'index.html').is_file():
        raise RuntimeError('STATIC_DIR does not contain a built frontend index.html')

    @app.get('/{path:path}',include_in_schema=False)
    def frontend(path: str):
        if path == 'admin' or path.startswith('admin/'):
            return RedirectResponse('/', status_code=307)
        if path=='api' or path.startswith('api/'):
            raise HTTPException(404,'API endpoint not found')
        target=(root/path).resolve()
        if not target.is_relative_to(root):
            raise HTTPException(404,'File not found')
        if target.is_file():
            return FileResponse(target)
        if path.startswith('assets/') or Path(path).suffix:
            raise HTTPException(404,'Asset not found')
        return FileResponse(root/'index.html')

"""Keep uploaded files durable across Vercel instances. Local pilots use disk."""
from pathlib import Path
from tempfile import NamedTemporaryFile
import hashlib
from fastapi import HTTPException
from .config import settings
from .db import PaperFile

def store_document(db,doc,data):
    if settings.serverless:
        db.add(PaperFile(document_id=doc.id,content=data))
    else:
        folder=settings.data_dir/'documents'
        folder.mkdir(parents=True,exist_ok=True)
        (folder/doc.filename).write_bytes(data)

def document_path(db,doc):
    path=settings.data_dir/'documents'/Path(doc.filename).name
    if settings.serverless and not path.is_file():
        saved=db.get(PaperFile,doc.id)
        if not saved or hashlib.sha256(saved.content).hexdigest()!=doc.fingerprint:
            raise HTTPException(404,'Original PDF unavailable.')
        path.parent.mkdir(parents=True,exist_ok=True)
        with NamedTemporaryFile(dir=path.parent,delete=False) as fp:
            fp.write(saved.content)
        Path(fp.name).replace(path)
    return path

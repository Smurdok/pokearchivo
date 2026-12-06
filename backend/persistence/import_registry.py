"""Registro inicial de fuentes por colección; no copia ni elimina archivos."""

import hashlib
import os
import sqlite3
from contextlib import closing
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from backend.domain.imports import Mode


@dataclass(frozen=True, slots=True)
class Batch:
    id: str
    sha256: str
    name: str
    source_path: str
    byte_count: int
    mode: Mode
    status: str
    created_at: str


class DuplicateSource(Exception):
    def __init__(self, existing: Batch):
        self.existing = existing
        super().__init__(f"Esta fuente ya está registrada ({existing.status})")


def fingerprint(path: Path) -> tuple[str, int]:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        before = os.fstat(stream.fileno())
        total = 0
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
            total += len(chunk)
        after = os.fstat(stream.fileno())
    if (before.st_size, before.st_mtime_ns, before.st_ctime_ns) != (
        after.st_size, after.st_mtime_ns, after.st_ctime_ns
    ) or total != after.st_size:
        raise ValueError("El archivo cambió durante la lectura")
    return digest.hexdigest(), total


class ImportRegistry:
    def __init__(self, collection_root: Path):
        self.root = collection_root.resolve()
        self.root.mkdir(parents=True, exist_ok=True)
        self.db = self.root / "inventory.sqlite3"
        if self.db.is_symlink():
            raise ValueError('La base de colección no puede ser un enlace simbólico')
        with closing(self._connect()) as connection, connection:
            version = connection.execute("PRAGMA user_version").fetchone()[0]
            if version not in (0, 1):
                raise RuntimeError("Versión de base no compatible")
            connection.execute("""
                CREATE TABLE IF NOT EXISTS import_batches (
                    id TEXT PRIMARY KEY,
                    sha256 TEXT NOT NULL,
                    name TEXT NOT NULL,
                    source_path TEXT NOT NULL,
                    byte_count INTEGER NOT NULL CHECK(byte_count >= 0),
                    mode TEXT NOT NULL CHECK(mode IN ('alternating', 'front_only')),
                    status TEXT NOT NULL,
                    created_at TEXT NOT NULL
                )
            """)
            connection.execute("CREATE INDEX IF NOT EXISTS ix_import_hash ON import_batches(sha256)")
            connection.execute("PRAGMA user_version = 1")

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.db, timeout=10)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        return connection

    def register(self, source: Path, mode: Mode, *, allow_repeat: bool = False) -> Batch:
        source = source.resolve(strict=True)
        if not source.is_file():
            raise ValueError("La fuente debe ser un archivo")
        mode = Mode(mode)
        sha256, size = fingerprint(source)
        if not size:
            raise ValueError("El archivo está vacío")
        return self.register_identity(sha256, size, source.name, str(source), mode, allow_repeat=allow_repeat)

    def register_identity(self, sha256, size, name, source_path, mode, *, allow_repeat=False):
        mode = Mode(mode)
        with closing(self._connect()) as connection, connection:
            connection.execute("BEGIN IMMEDIATE")
            row = connection.execute(
                "SELECT * FROM import_batches WHERE sha256 = ? ORDER BY created_at DESC, id LIMIT 1",
                (sha256,),
            ).fetchone()
            if row and not allow_repeat:
                values = dict(row)
                values["mode"] = Mode(values["mode"])
                raise DuplicateSource(Batch(**values))
            batch = Batch(
                str(uuid4()), sha256, name, source_path, size, mode, "queued",
                datetime.now(timezone.utc).isoformat(),
            )
            connection.execute(
                """INSERT INTO import_batches
                (id, sha256, name, source_path, byte_count, mode, status, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                (batch.id, batch.sha256, batch.name, batch.source_path, batch.byte_count,
                 batch.mode.value, batch.status, batch.created_at),
            )
            return batch

    def set_status(self, batch_id, status):
        if status not in {'queued','running','preview_ready','failed','cancelled','completed','completed_with_review'}:
            raise ValueError('Estado no válido')
        with closing(self._connect()) as connection, connection:
            if connection.execute('UPDATE import_batches SET status=? WHERE id=?',(status,batch_id)).rowcount != 1:
                raise ValueError('Lote inexistente')

    def get(self,batch_id):
        with closing(self._connect()) as connection:
            row=connection.execute('SELECT * FROM import_batches WHERE id=?',(batch_id,)).fetchone()
        if row is None: raise ValueError('Lote inexistente')
        values=dict(row); values['mode']=Mode(values['mode'])
        return Batch(**values)

    def find_source(self, source):
        digest,_=fingerprint(Path(source))
        with closing(self._connect()) as connection:
            row=connection.execute('SELECT * FROM import_batches WHERE sha256=? ORDER BY created_at DESC,id LIMIT 1',(digest,)).fetchone()
        if not row: return None
        data=dict(row); data['mode']=Mode(data['mode']); return Batch(**data)

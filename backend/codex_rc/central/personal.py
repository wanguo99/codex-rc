"""Private UI state, independently restorable from the Central credential store."""

import os
import sqlite3
import stat
from contextlib import closing, contextmanager

from fastapi import HTTPException


@contextmanager
def personal_db(database):
    path = database.with_name(database.name + ".personal.sqlite3")
    try:
        fd = os.open(path, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
        try:
            info = os.fstat(fd)
            if not stat.S_ISREG(info.st_mode) or info.st_uid != os.geteuid() or info.st_mode & 0o077:
                raise PermissionError
        finally:
            os.close(fd)
        with closing(sqlite3.connect(path, timeout=1)) as db, db:
            db.execute("""CREATE TABLE IF NOT EXISTS appearance(
                workspace TEXT, user TEXT, data TEXT NOT NULL, PRIMARY KEY(workspace,user))""")
            db.execute("""CREATE TABLE IF NOT EXISTS reading(
                target TEXT, scope TEXT, thread TEXT, archived INTEGER,
                revision INTEGER NOT NULL, mark TEXT, PRIMARY KEY(target,scope,thread,archived))""")
            yield db
    except (OSError, sqlite3.Error) as exc:
        raise HTTPException(503, "个人数据暂时不可用。") from exc

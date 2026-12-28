"""单店 SQLite 整库快照。只接受本程序在指定目录生成的本店备份。"""
import fcntl
import logging
import os
import re
import sqlite3
import tempfile
import time
from contextlib import closing, contextmanager
from dataclasses import dataclass
from datetime import datetime
from functools import lru_cache
from hashlib import file_digest
from pathlib import Path

TYPES = {"daily": "每日", "auto": "写入后", "manual": "手动", "before": "恢复前"}
LIMITS = {"daily": 14, "auto": 10, "before": 5}
NAME = re.compile(r"(\d{8}-\d{12})_(daily|auto|manual|before)_([a-f0-9]{16})_([a-f0-9]{64})\.sqlite3")
STAMP = "%Y%m%d-%H%M%S%f"
ERRORS = (OSError, sqlite3.Error, ValueError)


@dataclass(frozen=True)
class Snapshot:
    file: Path
    when: datetime
    kind: str
    revision: str
    checksum: str

    @property
    def label(self):
        return f"{self.when:%Y-%m-%d %H:%M:%S} · {TYPES[self.kind]} · {self.checksum[:6]}"


def folder(path):
    """配置外置盘时不代建挂载点，盘掉线要明确告警。"""
    external = os.getenv("COGTRACE_BACKUP_DIR")
    if external:
        root = Path(external).expanduser()
        if not root.is_absolute() or not root.is_dir():
            raise OSError("指定的备份目录不可用，请检查外置盘和 COGTRACE_BACKUP_DIR。")
    else:
        root = path.parent / "backups"
    return root / path.name


def history(path):
    root = folder(path)
    if not root.exists():
        return []
    items = []
    for file in root.iterdir():
        match = NAME.fullmatch(file.name)
        if match and not file.is_symlink() and file.is_file():
            stamp, kind, revision, checksum = match.groups()
            try:
                when = datetime.strptime(stamp, STAMP)
            except ValueError:
                continue
            items.append(Snapshot(file, when, kind, revision, checksum))
    return sorted(items, key=lambda x: x.when, reverse=True)


@contextmanager
def _guard(path):
    # 所有门店写入与恢复共用一把文件锁，防止另一标签页在保存恢复前副本后插入新记录。
    with (path.parent / (path.name + ".lock")).open("a") as lock:
        stop = time.monotonic() + 10
        while True:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                if time.monotonic() >= stop:
                    raise OSError("本店正在写入或恢复，请稍后重试。") from None
                time.sleep(0.05)
        yield


def _open(path, readonly=False):
    mode = "ro&immutable=1" if readonly else "rw"
    return sqlite3.connect(f"{path.resolve().as_uri()}?mode={mode}", uri=True, timeout=5)


def _identity(db):
    rows = db.execute("SELECT shop,revision FROM store_info").fetchall()
    if len(rows) != 1 or not re.fullmatch("[a-f0-9]{16}", str(rows[0][1])):
        raise ValueError("门店数据库标识无效。")
    return tuple(rows[0])


def _verify(db, shop):
    if db.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
        raise ValueError("数据库未通过 SQLite 完整性检查。")
    owner, revision = _identity(db)
    if owner != shop:
        raise ValueError("备份不属于当前门店。")
    db.execute("SELECT day,kind,content,stock,fingerprint,saved_at FROM business_imports LIMIT 0")
    return revision


def _digest(path):
    with path.open("rb") as f:
        return file_digest(f, "sha256").hexdigest()


@lru_cache(maxsize=32)
def _last_digest(path, mtime, size):
    # 只有状态栏可以复用。实际恢复前始终重新读取并校验完整文件。
    return _digest(path)


def _copy(source, target):
    # SQLite 在线备份 API 同时处理已提交的 WAL 数据，不直接复制正在使用的数据库文件。
    started = time.monotonic()

    def progress(status, remaining, pages):
        if status in (sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED) and time.monotonic() - started >= 5:
            raise sqlite3.OperationalError("数据库正在使用中，请稍后再试。")

    source.backup(target, pages=256, progress=progress)


def _make(path, db, shop, kind, now):
    root = folder(path)
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=root, prefix=".writing-")
    os.close(fd)
    tmp = Path(tmp)
    try:
        with closing(_open(tmp)) as target:
            _copy(db, target)
            target.execute("PRAGMA journal_mode=DELETE")
            rev = _verify(target, shop)
        checksum = _digest(tmp)
        file = root / f"{now:{STAMP}}_{kind}_{rev}_{checksum}.sqlite3"
        os.replace(tmp, file)
    finally:
        tmp.unlink(missing_ok=True)
    item = Snapshot(file, now, kind, rev, checksum)
    if kind in LIMITS:
        old = [s for s in history(path) if s.kind == kind and s.file != file]
        for extra in old[LIMITS[kind] - 1:]:
            extra.file.unlink(missing_ok=True)
    return item


def manual(path, shop):
    with _guard(path), closing(_open(path)) as db:
        return _make(path, db, shop, "manual", datetime.now())


def _auto(path, db, shop, rev, now):
    today = [s for s in history(path) if s.when.date() == now.date()]
    if not any(s.kind == "daily" for s in today):
        return _make(path, db, shop, "daily", now)
    last = today[0]
    if last.revision == rev:
        stat = last.file.stat()
        if _last_digest(last.file, stat.st_mtime_ns, stat.st_size) == last.checksum:
            return last
    return _make(path, db, shop, "auto", now)


def ensure(path, shop):
    """首次访问及跨日补备份。写后备份遇故障也在这里重试。"""
    with _guard(path), closing(_open(path)) as db:
        owner, rev = _identity(db)
        if shop != owner:
            raise ValueError("数据库与所选门店不符。")
        return _auto(path, db, shop, rev, datetime.now())


@contextmanager
def write(db):
    """业务提交和备份分开。备份介质不可用时仍可保存，下一次读取页面会重试并提示。"""
    path = Path(db.execute("PRAGMA database_list").fetchone()[2])
    if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='store_info'").fetchone():
        # 兼容独立模块使用的旧库，还未初始化为有门店标识的工作台。
        with db:
            yield
        return
    with _guard(path):
        changes = db.total_changes
        with db:
            yield
            if db.total_changes == changes:
                return
            db.execute("UPDATE store_info SET revision=lower(hex(randomblob(8)))")
            shop, rev = _identity(db)
        try:
            _auto(path, db, shop, rev, datetime.now())
        except ERRORS:
            logging.getLogger(__name__).warning("业务数据已提交，自动备份未完成", exc_info=True)


@contextmanager
def _checked(path, shop, item):
    if item not in history(path):
        raise ValueError("请选择当前门店的有效备份。")
    if _digest(item.file) != item.checksum:
        raise ValueError("文件校验失败，备份可能损坏，请选择其他版本。")
    with closing(_open(item.file, readonly=True)) as db:
        if _verify(db, shop) != item.revision:
            raise ValueError("备份中的版本标识不符。")
        yield db


def inspect(path, shop, item):
    with _checked(path, shop, item) as db:
        return db.execute("SELECT COUNT(DISTINCT day), MIN(day), MAX(day) FROM business_imports").fetchone()


def restore(path, shop, item, expected_revision):
    """检查源、保留当前整库，再由 SQLite 事务覆盖。没有恢复前副本则不允许覆盖。"""
    with _guard(path), _checked(path, shop, item) as source, closing(_open(path)) as dest:
        if _identity(dest) != (shop, expected_revision):
            raise ValueError("本店数据已更新，请刷新后重新确认。")
        undo = _make(path, dest, shop, "before", datetime.now())
        _copy(source, dest)
        return undo


def damaged(exc):
    return getattr(exc, "sqlite_errorcode", 0) & 255 in (sqlite3.SQLITE_CORRUPT, sqlite3.SQLITE_NOTADB)


def recover(path, shop, item):
    """仅在原库缺失或确定损坏时使用。先在旁边验证一份新库，原文件原样保留。"""
    with _guard(path), _checked(path, shop, item) as source:
        if any(Path(str(path) + suffix).exists() for suffix in ("-wal", "-shm", "-journal")):
            raise ValueError("检测到数据库日志，请关闭其他进程，由管理员保留原库和日志后再离线恢复。")
        if path.is_symlink():
            raise ValueError("请先检查本店数据库的实际路径。")
        if path.exists() and path.stat().st_size:
            try:
                with closing(_open(path, readonly=True)) as db:
                    if db.execute("PRAGMA integrity_check").fetchall() == [("ok",)]:
                        raise ValueError("数据库已可读取，请刷新后从常规入口恢复。")
            except sqlite3.DatabaseError as exc:
                if not damaged(exc):
                    raise
        with tempfile.TemporaryDirectory(dir=path.parent) as work:
            new = Path(work) / "recovered.db"
            new.touch(mode=0o600)
            with closing(_open(new)) as target:
                _copy(source, target)
                target.execute("PRAGMA journal_mode=DELETE")
                _verify(target, shop)
            original = None
            if path.exists():
                quarantine = Path(tempfile.mkdtemp(dir=path.parent, prefix="保留损坏库-"))
                original = quarantine / path.name
                os.link(path, original)
            os.replace(new, path)
            return original

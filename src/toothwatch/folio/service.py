from contextlib import contextmanager
import fcntl
import os
from pathlib import Path
from tempfile import NamedTemporaryFile

from ..inputs import OperatorError
from .encoding import ROOT, compose, document, read
from .inspection import health


class Book:
    def __init__(self, events):
        self.events = events
        self.by_key = {(row['kind'], row['name']): row for row in events}
        self.by_kind = {}
        for event in events:
            self.by_kind.setdefault(event['kind'], []).append(event)

    @property
    def cursor(self):
        return len(self.events)

    @property
    def head(self):
        return self.events[-1]['sha256'] if self.events else ROOT

    def locate(self, kind, name):
        row = self.by_key.get((kind, name))
        if row is None:
            return None
        return row['body']

    def need(self, kind, name):
        body = self.locate(kind, name)
        if body is None:
            raise OperatorError(f'{kind} {name} did not arrive in this journal')
        return body

    def last(self, kind):
        records = self.by_kind.get(kind)
        return records[-1]['body'] if records else None

    def kinds(self, kind):
        return [event['body'] for event in self.by_kind.get(kind, ())]

    def record(self, kind, name, body):
        existing = self.locate(kind, name)
        if existing is not None:
            if existing != body:
                raise OperatorError(f'{kind} {name} conflicts with the saved entry')
            return existing
        event = compose(self.head, self.cursor + 1, kind, name, body)
        self.events.append(event)
        self.by_key[kind, name] = event
        self.by_kind.setdefault(kind, []).append(event)
        return body


def load(path):
    try:
        with path.open(encoding='utf-8') as handle:
            return Book(read(handle))
    except FileNotFoundError:
        return Book([])
    except UnicodeDecodeError as exc:
        raise OperatorError('journal is not a UTF-8 record stream') from exc


def install(path, events):
    handle = NamedTemporaryFile(mode='w', encoding='utf-8', prefix=path.name + '.', dir=path.parent, delete=False)
    scratch = Path(handle.name)
    try:
        with handle:
            for event in events:
                handle.write(document(event) + '\n')
            handle.flush()
            os.fsync(handle.fileno())
        scratch.replace(path)
        directory = os.open(path.parent, os.O_RDONLY)
        try:
            os.fsync(directory)
        finally:
            os.close(directory)
    finally:
        scratch.unlink(missing_ok=True)


@contextmanager
def open_book(filename, write=False):
    path = Path(filename).resolve()
    lockfile = path.with_name(path.name + '.guard')
    with lockfile.open('a+b') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX if write else fcntl.LOCK_SH)
        book = load(path)
        before = book.cursor
        yield book
        if book.cursor != before:
            if not write:
                raise RuntimeError('read action modified the journal')
            install(path, book.events)


def healthcheck(filename):
    with open_book(filename) as book:
        return dict(health(book), status='ok')

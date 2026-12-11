from ..inputs import OperatorError, entries, number, token
from .encoding import ROOT


def slice_events(book, request):
    after = number(request.get('after', 0), 'after', 0, 10**9)
    cap = number(request.get('limit', 50), 'limit', 1, 250)
    kind = request.get('kind')
    if kind is not None:
        token(kind, 'event kind')
    tail = [row for row in book.events[after:] if kind is None or row['kind'] == kind]
    page = tail[:cap]
    return {'page': page, 'next': page[-1]['seq'] if len(tail) > cap else None, 'cursor': book.cursor}


def prefix(book, request):
    seq = number(request.get('seq'), 'seq', 0, book.cursor)
    observed = request.get('sha256')
    actual = book.events[seq-1]['sha256'] if seq else ROOT
    if not isinstance(observed, str) or len(observed) != 64 or any(c not in '0123456789abcdef' for c in observed):
        raise OperatorError('receipt digest is not lowercase hexadecimal')
    return {'seq': seq, 'head': actual, 'matches': actual == observed, 'latest': book.cursor}


def health(book):
    return {'cursor': book.cursor, 'head': book.head,
            'counts': {kind: len(events) for kind, events in sorted(book.by_kind.items())}}


def locate_entry(book, request):
    seq = number(request.get('seq'), 'seq', 1, book.cursor)
    row = book.events[seq-1]
    return {'event': row, 'previous_available': seq > 1, 'latest': seq == book.cursor}


ACTIONS = {'book-history': slice_events, 'book-prefix': prefix, 'book-event': locate_entry,
           'book-check': lambda book, request: health(book)}


def checkpoint(book, request):
    seq = number(request.get('through', book.cursor), 'through', 0, book.cursor)
    read = book.events[:seq]
    counts = {}
    for event in read:
        kind = event['kind']
        counts[kind] = counts.get(kind, 0) + 1
    return {'through': seq, 'counts': counts, 'head': read[-1]['sha256'] if read else ROOT, 'unread': book.cursor - seq}


def neighbors(book, request):
    number_seq = number(request.get('seq'), 'seq', 1, book.cursor)
    band = number(request.get('radius', 1), 'radius', 0, 50)
    start = max(0, number_seq - 1 - band)
    end = min(book.cursor, number_seq + band)
    return {'selected': number_seq, 'start': start + 1, 'end': end, 'events': book.events[start:end]}


def lineage(book, request):
    indices = entries(request.get('sequence'), 'sequence', 1, 100)
    baseline = -1
    selected = []
    for value in indices:
        seq = number(value, 'sequence', 1, book.cursor)
        if seq <= baseline:
            raise OperatorError('receipt references must follow journal order')
        seen = book.events[seq - 1]
        selected.append({'seq': seq, 'kind': seen['kind'], 'name': seen['name'], 'sha256': seen['sha256']})
        baseline = seq
    tail = book.events[baseline - 1]
    return {'lineage': selected, 'processed_through': tail['seq'], 'head': tail['sha256']}


ACTIONS.update({'book-checkpoint': checkpoint, 'book-neighbors': neighbors, 'book-lineage': lineage})

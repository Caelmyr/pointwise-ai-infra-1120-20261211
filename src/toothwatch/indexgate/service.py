from ..inputs import OperatorError, entries, fields, number, token
from ..rail.contracts import read_rail
from ..teeth.api import read_run
from .observation import mount_reader, obtain, read_index
from .reader import cut_window


def inspect(book, request):
    return book.need('index-proof', token(request.get('proof'), 'proof'))


def lookup(book, request):
    rail = read_rail(book)
    selected = obtain(book, request)
    x = rail.checked(request.get('physical'))
    sector = (x - selected.base) // selected.step
    return {'reader': selected.label, 'sector': sector, 'bounds': selected.sector(rail, sector),
            'physical': x, 'guard': selected.guard(sector)}


def inspect_range(book, request):
    rail = read_rail(book)
    selected = obtain(book, request)
    run = read_run(book, request)
    partitions = []
    for sector in entries(request.get('sectors'), 'sectors', 1, 128):
        extent = selected.sector(rail, sector)
        supported = cut_window(extent, run['window'])
        partitions.append({'sector': sector, 'span': extent, 'run_intersection': supported})
    return {'run': run['run'], 'reader': selected.label, 'sectors': partitions}


def counts(book, request):
    run = read_run(book, request)['run']
    certificates = [row for row in book.kinds('index-proof') if row['run'] == run]
    readers = {}
    for proof in certificates:
        readers.setdefault(proof['reader'], []).append(proof['proof'])
    return {'run': run, 'proof_count': len(certificates), 'receipts_by_reader': readers}


def match(book, request):
    proof = inspect(book, request)
    rail = read_rail(book)
    positions = [rail.checked(value) for value in entries(request.get('positions'), 'positions', 1, 250)]
    low, high = proof['supported']
    return {'proof': proof['proof'], 'match': [x for x in positions if low <= x <= high],
            'outside': [x for x in positions if not low <= x <= high]}


ACTIONS = {'gate-enroll': mount_reader, 'gate-read': read_index, 'gate-proof': inspect, 'gate-sector': lookup,
           'gate-window': inspect_range, 'gate-history': counts, 'gate-match': match}
WRITES = {'gate-enroll', 'gate-read'}


def receiver_report(book, request):
    rail = read_rail(book)
    reader = obtain(book, request)
    span = rail.right - rail.left + 1
    pages, remainder = divmod(span, reader.step)
    used = pages + bool(remainder)
    return {'reader': reader.label, 'inventory': reader.body(), 'sectors': used,
            'last_bounds': reader.sector(rail, used-1), 'short_tail': bool(remainder)}


def align_photogate(book, request):
    rail = read_rail(book)
    reader = obtain(book, request)
    predicted = []
    for check in entries(request.get('samples'), 'samples', 1, 100):
        check = fields(check)
        actual = rail.checked(check.get('physical'), 'photogate physical')
        expected = (actual - reader.base) // reader.step
        seen = number(check.get('sector'), 'sector', 0, (rail.right - reader.base)//reader.step)
        guard = number(check.get('guard'), 'guard', 0, reader.wheel - 1)
        predicted.append({'physical': actual, 'sector': seen, 'sector_ok': seen == expected,
                          'guard_ok': guard == reader.guard(seen)})
    return {'reader': reader.label, 'samples': predicted,
            'valid': all(row['sector_ok'] and row['guard_ok'] for row in predicted)}


def audit_proof(book, request):
    proof = inspect(book, request)
    gauge = book.need('arrival', proof['move'])
    run = book.need('run', proof['run'])
    move = book.need('plan', proof['move'])
    checks = {'belongs_to_run': run['marker'] == proof['marker'], 'at_target': gauge['at_target'],
              'observed_at_gate': gauge['physical'] == read_rail(book).service_gate,
              'is_gate_work': move['purpose'] == 'index'}
    return {'proof': proof['proof'], 'visited': gauge['physical'], 'drive_epoch': gauge['epoch'],
            'checked': checks, 'gate_evidence_valid': all(checks.values())}


ACTIONS.update({'gate-inventory': receiver_report, 'gate-align': align_photogate, 'gate-audit': audit_proof})


def proof_parity(book, request):
    proof = inspect(book, request)
    current = obtain(book, {'reader': proof['reader']})
    observed = number(request.get('guard'), 'guard', 0, current.wheel-1)
    return {'proof': proof['proof'], 'sector': proof['sector'], 'guard_received': observed,
            'guard_recorded': proof['guard'], 'matches': proof['guard'] == observed == current.guard(proof['sector'])}


def overlap_readers(book, request):
    rail = read_rail(book)
    labels = [token(value, 'reader') for value in entries(request.get('readers'), 'readers', 1, 32)]
    if len(labels) != len(set(labels)):
        raise OperatorError('comparisons require distinct gate readers')
    chosen = [obtain(book, {'reader': value}) for value in labels]
    x = rail.checked(request.get('physical'))
    sectors = []
    for reader in chosen:
        symbol = (x - reader.base) // reader.step
        sectors.append({'reader': reader.label, 'sector': symbol, 'span': reader.sector(rail, symbol)})
    common = [max(row['span'][0] for row in sectors), min(row['span'][1] for row in sectors)]
    return {'physical': x, 'reader_sectors': sectors, 'common_span': common}


ACTIONS.update({'gate-parity': proof_parity, 'gate-compare-readers': overlap_readers})

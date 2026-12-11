from ..inputs import OperatorError, number, token
from ..rail.contracts import actual_position, read_rail
from ..teeth.api import read_run
from ..travel.contracts import compare_run, idle, used_move
from .reader import Reader, cut_window


def mount_reader(book, request):
    rail = read_rail(book)
    reader = Reader.parse(request, rail)
    return book.record('index-reader', reader.label, reader.body())


def obtain(book, request):
    rail = read_rail(book)
    reader_name = token(request.get('reader'), 'reader')
    return Reader.parse(book.need('index-reader', reader_name), rail)


def read_index(book, request):
    rail = read_rail(book)
    reader = obtain(book, request)
    run = read_run(book, request)
    name = token(request.get('proof'), 'proof')
    marker = token(request.get('marker'), 'marker')
    if run['marker'] != marker:
        raise OperatorError('index read belongs to a different cassette marker')
    command, arrival = used_move(book, request)
    compare_run(command, run['run'])
    if command['purpose'] != 'index' or arrival['physical'] != rail.service_gate:
        raise OperatorError('absolute index can only be observed at the service gate')
    slot = request.get('sector')
    window = reader.sector(rail, slot)
    stamp = number(request.get('guard'), 'guard', 0, reader.wheel - 1)
    if stamp != reader.guard(slot):
        raise OperatorError('index guard digit does not match the observed sector')
    supported = cut_window(window, run['window'])
    if supported is None:
        raise OperatorError('index read selects no part of the run window')
    certificate = {'proof': name, 'run': run['run'], 'marker': marker, 'reader': reader.label, 'move': command['move'],
                   'sector': slot, 'guard': stamp, 'bounds': window, 'supported': supported}
    if book.locate('index-proof', name) is not None:
        return book.record('index-proof', name, certificate)
    if not idle(book) or actual_position(book, rail) != rail.service_gate or book.last('arrival')['move'] != command['move']:
        raise OperatorError('carriage has left this service gate visit')
    if any(row['move'] == command['move'] and row['reader'] == reader.label for row in book.kinds('index-proof')):
        raise OperatorError('this index reader already recorded the gate visit')
    return book.record('index-proof', name, certificate)

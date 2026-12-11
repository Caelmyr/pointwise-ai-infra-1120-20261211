from ..inputs import OperatorError, token


def read_move(book, values):
    return book.need('plan', token(values.get('move'), 'move'))


def idle(book):
    flight = book.last('flight')
    return flight is None or book.locate('arrival', flight['move']) is not None


def used_move(book, values):
    command = read_move(book, values)
    arrived = book.need('arrival', command['move'])
    if not arrived['at_target']:
        raise OperatorError('physical arrival failed the positioning check')
    return command, arrived


def compare_run(move, run):
    if move['run'] != run:
        raise OperatorError('movement belongs to a different inspection run')

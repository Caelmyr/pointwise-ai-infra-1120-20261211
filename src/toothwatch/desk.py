from .campaign import service as campaign
from .datum import service as datum
from .folio import inspection as dossier
from .folio.service import healthcheck, open_book
from .indexgate import service as gate
from .inputs import OperatorError, fields
from .optics import service as camera
from .rail import service as rail
from .teeth import service as teeth
from .travel import service as move


STATIONS = (rail, teeth, datum, move, camera, gate, dossier, campaign)
HANDLERS = {action: handler for station in STATIONS for action, handler in station.ACTIONS.items()}
MUTATIONS = frozenset().union(*(getattr(station, 'WRITES', ()) for station in STATIONS))


class Line:
    def __init__(self, archive):
        self.archive = archive

    def perform(self, action, payload):
        handler = HANDLERS.get(action)
        if handler is None:
            raise OperatorError(f'unknown line action {action}')
        with open_book(self.archive, write=action in MUTATIONS) as book:
            return handler(book, fields(payload))

    def health(self):
        return healthcheck(self.archive)

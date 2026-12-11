import hashlib
import json

from ..inputs import OperatorError


ROOT = '0' * 64


def document(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'), ensure_ascii=False, allow_nan=False)


def checksum(body):
    return hashlib.sha256(document(body).encode()).hexdigest()


def compose(previous, seq, kind, name, body):
    event = {'seq': seq, 'kind': kind, 'name': name, 'previous': previous, 'body': body}
    return dict(event, sha256=checksum(event))


def read(lines):
    previous = ROOT
    result = []
    identities = set()
    for seq, line in enumerate(lines, 1):
        try:
            record = json.loads(line)
            seal = record.pop('sha256')
            kind = record['kind']
            name = record['name']
            if not isinstance(kind, str) or not isinstance(name, str) or not kind or not name:
                raise ValueError('missing event identity')
            identity = (kind, name)
            if identity in identities:
                raise ValueError('duplicate event identity')
            if type(record['seq']) is not int or record['seq'] != seq or record['previous'] != previous:
                raise ValueError('invalid sequence')
            if not isinstance(record['body'], dict) or checksum(record) != seal:
                raise ValueError('digest mismatch')
            identities.add(identity)
        except (ValueError, AttributeError, KeyError, TypeError) as exc:
            raise OperatorError(f'journal verification failed at entry {seq}') from exc
        previous = seal
        result.append(dict(record, sha256=seal))
    return result

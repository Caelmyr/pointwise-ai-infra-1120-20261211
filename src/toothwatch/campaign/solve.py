"""Joint tooth-phase localization for one inspection run.

Every present sample is an independent congruence ``physical ≡ residue (mod pitch)``
derived from its wheel pitch, installation offset and orientation.  Pitches are not
assumed coprime, so constraints are merged with the generalized Chinese remainder
theorem.  Masked and unread samples carry no constraint at all.
"""

from math import gcd

from ..inputs import OperatorError, number
from ..rail.contracts import read_rail
from ..teeth.api import read_run, samples
from ..teeth.wheel import Wheel


def combine_congruences(current, modulus, residue, pitch):
    """Merge ``x ≡ current (mod modulus)`` with ``x ≡ residue (mod pitch)``.

    Returns ``(new_residue, new_modulus)`` or ``None`` when the two classes
    contradict each other (the moduli need not be coprime).
    """
    common = gcd(modulus, pitch)
    delta = residue - current
    if delta % common:
        return None
    reduced_pitch = pitch // common
    if reduced_pitch == 1:
        shift = 0
    else:
        reduced_modulus = modulus // common
        quotient = delta // common
        inverse = pow(reduced_modulus % reduced_pitch, -1, reduced_pitch)
        shift = (quotient * inverse) % reduced_pitch
    new_modulus = modulus * reduced_pitch
    new_residue = (current + modulus * shift) % new_modulus
    return new_residue, new_modulus


def solve_class(constraints):
    """Merge all constraints.  Returns ``(residue, modulus)`` or ``None`` on conflict."""
    residue, modulus = 0, 1
    for constraint in constraints:
        merged = combine_congruences(residue, modulus,
                                     constraint['residue'], constraint['pitch'])
        if merged is None:
            return None
        residue, modulus = merged
    return residue, modulus


def enumerate_window(residue, modulus, low, high, limit):
    """List the class members inside the closed window, capped at ``limit``."""
    first = low + (residue - low) % modulus
    if first > high:
        return [], 0, first
    total = (high - first) // modulus + 1
    if total > limit:
        return [first + index * modulus for index in range(limit)], total, first
    return [first + index * modulus for index in range(total)], total, first


def build_constraints(book, run_name):
    rows = samples(book, run_name)
    constraints = []
    ignored = {'masked': [], 'unread': []}
    for row in rows:
        if row['state'] != 'present':
            ignored[row['state']].append({'wheel': row['wheel'], 'frame': row['frame']})
            continue
        registry = Wheel.parse(book.need('wheel', row['wheel']))
        constraints.append({
            'wheel': row['wheel'], 'sensor': registry.sensor, 'frame': row['frame'],
            'phase': row['phase'], 'pitch': row['pitch'], 'residue': row['residue'],
            'offset': registry.offset, 'sense': registry.sense,
        })
    return constraints, ignored


def locate_run(book, run_name, limit=512):
    """Compute the absolute candidate slots for a run from all valid phases."""
    rail = read_rail(book)
    run = read_run(book, {'run': run_name})
    low, high = run['window']
    constraints, ignored = build_constraints(book, run_name)
    base = {'run': run_name, 'rail': rail.name, 'window': [low, high],
            'marker': run['marker'], 'constraints': constraints, 'ignored': ignored}
    if not constraints:
        return dict(base, status='insufficient', candidates=[], candidate_count=0,
                    congruence=None, reason='no present tooth phase; masked and unread readings constrain nothing')
    solved = solve_class(constraints)
    if solved is None:
        return dict(base, status='conflict', candidates=[], candidate_count=0,
                    congruence=None, reason='valid tooth phases are mutually incompatible')
    residue, modulus = solved
    candidates, total, first = enumerate_window(residue, modulus, low, high, limit)
    congruence = {'residue': residue, 'modulus': modulus, 'first_in_window': first}
    if total == 0:
        return dict(base, status='conflict', candidates=[], candidate_count=0,
                    congruence=congruence,
                    reason='phase class has no slot inside the registered physical window')
    if total > limit:
        return dict(base, status='many', candidates=candidates, candidate_count=total,
                    truncated=True, congruence=congruence,
                    reason='more candidates than the enumeration limit; read the gate sector or raise limit')
    status = 'unique' if total == 1 else 'multiple'
    return dict(base, status=status, candidates=candidates, candidate_count=total,
                truncated=False, congruence=congruence, reason=None)


def tooth_locate(book, request):
    run_name = request.get('run')
    if not isinstance(run_name, str):
        raise OperatorError('run needs a run identifier')
    limit = number(request.get('limit', 512), 'limit', 1, 10000)
    return locate_run(book, run_name, limit)

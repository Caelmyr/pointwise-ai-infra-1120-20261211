from fractions import Fraction
from random import Random
from statistics import quantiles
from time import perf_counter_ns
import tracemalloc

from .inputs import OperatorError, number


def normal(line, run='supply'):
    line.perform('rail-set', {'rail': 'yard', 'bounds': [0, 52], 'initial': 28, 'service_gate': 0, 'tick_mm': [1, 2]})
    line.perform('tooth-enroll', {'wheel': 'drive', 'pitch': 13, 'sense': 1, 'offset': 0, 'sensor': 'spur-a'})
    line.perform('tooth-run', {'run': run, 'window': [33, 37], 'marker': 'core'})
    line.perform('tooth-ship', {'run': run, 'shard': 'one', 'rows': [{'wheel': 'drive', 'frame': 'pulse', 'phase': 8}]})
    target = 34
    check = line.perform('tooth-point', {'run': run, 'physical': target})
    line.perform('datum-set', {'epoch': 'working', 'anchor': 36, 'raw_at_anchor': 0, 'direction': -1, 'scale': 2,
                               'gauge': 'linear-mark', 'observed_physical': 28, 'observed_raw': 16})
    move = f'{run}-move'
    line.perform('move-plan', {'run': run, 'move': move, 'physical': target, 'purpose': 'scan'})
    sent = line.perform('move-go', {'move': move, 'controller': 'bus'})
    seen = line.perform('move-arrive', {'move': move, 'observed_raw': 4, 'gauge': 'position-head'})
    line.perform('camera-set', {'camera': 'glass', 'ceiling': 100, 'minimum_pixels': 2, 'minimum_mean': [75, 1]})
    evidence = line.perform('camera-snap', {'run': run, 'move': move, 'exposure': f'{run}-pulse', 'marker': 'core',
                                           'camera': 'glass', 'physical': target, 'pixels': [80, None, 70]})
    return {'phase_check': check, 'dispatch': sent, 'arrival': seen, 'exposure': evidence,
            'travel': line.perform('move-cost', {'run': run})}


def measure(line, rounds):
    number(rounds, 'rounds', 2, 2000)
    normal(line, 'timing')
    work = [('tooth-point', {'run': 'timing', 'physical': 34}), ('camera-receipt', {'exposure': 'timing-pulse'})]
    timings = []
    tracemalloc.start()
    try:
        for _ in range(rounds):
            start = perf_counter_ns()
            for action, value in work:
                line.perform(action, value)
            timings.append(perf_counter_ns() - start)
        _, peak = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()
    p95 = quantiles(timings, n=100, method='inclusive')[94]
    return {'pairs': rounds, 'requests_per_second': float(Fraction(2*rounds*10**9, sum(timings))),
            'p95_pair_us': p95 / 1000, 'peak_bytes': peak}


def misfeed(line, seed):
    number(seed, 'seed', 0, 10**8)
    normal(line, 'fault')
    randomizer = Random(seed)
    variants = [('tooth-ship', {'run': 'fault', 'shard': 'duplicate', 'rows': [
        {'wheel': 'drive', 'frame': 'extra', 'phase': 1},
        {'wheel': 'drive', 'frame': 'pulse', 'phase': randomizer.randrange(0, 8)}]}),
        ('datum-point', {'raw': 1}), ('camera-assay', {'camera': 'glass', 'pixels': [None, 1]})]
    randomizer.shuffle(variants)
    before = line.health()
    blocked = {}
    for action, payload in variants:
        try:
            line.perform(action, payload)
        except OperatorError as exc:
            blocked[action] = str(exc)
    return {'seed': seed, 'blocked': blocked, 'unchanged': before == line.health()}

"""Nominal, exhaustive endpoint corners, and seeded Monte Carlo."""

from itertools import product
import random
import statistics

from . import __version__
from .faults import fault_coverage
from .runner import Runner
from .spec import Spec

MAX_CORNER_ELEMENTS = 10
DEFAULT_MC = 200
DEFAULT_SEED = 0


def sample_changes(spec, count, seed, distribution):
    rng = random.Random(seed)
    for _ in range(count):
        changes = {}
        for key, tolerance in sorted(spec.tolerances.items()):
            if distribution == 'uniform':
                offset = rng.uniform(-tolerance, tolerance)
            else:
                offset = max(-tolerance, min(tolerance, rng.gauss(0, tolerance / 3)))
            changes[key] = spec.netlist.elements[key].value * (1 + offset)
        yield changes


def verify(spec: Spec, runner: Runner, mc=DEFAULT_MC, seed=DEFAULT_SEED,
           distribution='uniform', no_faults=False) -> dict:
    if type(mc) is not int or mc < 0:
        raise ValueError('mc must be a nonnegative integer')
    if type(seed) is not int:
        raise ValueError('seed must be an integer')
    if distribution not in ('uniform', 'gauss'):
        raise ValueError('distribution must be uniform or gauss')
    notes, errors = spec.notes.copy(), []
    report = {
        'schema_version': 1, 'tool_version': __version__, 'name': spec.name,
        'analysis': spec.analysis, 'ngspice_version': runner.version,
        'config': {'mc_samples': mc, 'seed': seed, 'distribution': distribution,
                   'tolerances': spec.tolerances, 'fault_targets': spec.fault_targets,
                   'faults_enabled': not no_faults, 'analysis_settings': spec.settings},
        'notes': notes, 'errors': errors, 'measures': {},
        'tolerance_coverage': spec.tolerance_coverage,
        'partial': bool(spec.tolerance_coverage['skipped']),
    }
    nominal = runner.run(spec, spec.netlist.render())
    if nominal.error:
        errors.append({'phase': 'nominal', 'message': nominal.error})
    nominal_failed = any(m.fails(nominal.values[key]) for key, m in spec.measures.items()
                         if key in nominal.values)
    report['nominal'] = {'failed': nominal_failed, 'error': nominal.error}
    for key, measure in spec.measures.items():
        report['measures'][key] = {
            'expr': measure.expr, 'meas': measure.meas,
            'min': measure.minimum, 'max': measure.maximum, 'judged': measure.judged,
            'nominal': nominal.values.get(key),
            'corners': {'min': None, 'max': None, 'min_combination': None,
                        'max_combination': None, 'fail_count': 0},
            'mc': {},
        }

    keys = sorted(spec.tolerances)
    skipped = len(keys) > MAX_CORNER_ELEMENTS
    corners = {'elements': len(keys), 'runs': 0, 'fail_count': 0, 'error_count': 0,
               'skipped': skipped}
    report['corners'] = corners
    if skipped:
        notes.append(f'Skipped corners: {len(keys)} toleranced elements exceed the limit of 10. Monte Carlo still runs; verdict covers performed analyses only.')
    else:
        for index, signs in enumerate(product((-1, 1), repeat=len(keys))):
            changes = {key: spec.netlist.elements[key].value * (1 + sign * spec.tolerances[key])
                       for key, sign in zip(keys, signs)}
            result = runner.run(spec, spec.netlist.render(changes))
            corners['runs'] += 1
            if result.error:
                corners['error_count'] += 1
                errors.append({'phase': 'corners', 'index': index,
                               'combination': changes, 'message': result.error})
                continue
            failed = False
            for key, measure in spec.measures.items():
                value = result.values[key]
                stats = report['measures'][key]['corners']
                for extremum, compare in (('min', lambda a, b: a < b), ('max', lambda a, b: a > b)):
                    if stats[extremum] is None or compare(value, stats[extremum]):
                        stats[extremum] = value
                        stats[extremum + '_combination'] = changes
                if measure.fails(value):
                    stats['fail_count'] += 1
                    failed = True
            corners['fail_count'] += int(failed)

    samples = {key: [] for key in spec.measures}
    fail_counts = {key: 0 for key in spec.measures}
    mc_stats = {'runs': mc, 'fail_count': 0, 'error_count': 0, 'rule_of_three_upper_95': None}
    report['monte_carlo'] = mc_stats
    for index, changes in enumerate(sample_changes(spec, mc, seed, distribution)):
        result = runner.run(spec, spec.netlist.render(changes))
        if result.error:
            mc_stats['error_count'] += 1
            errors.append({'phase': 'mc', 'index': index, 'message': result.error})
            continue
        failed = False
        for key, measure in spec.measures.items():
            value = result.values[key]
            samples[key].append(value)
            if measure.fails(value):
                fail_counts[key] += 1
                failed = True
        mc_stats['fail_count'] += int(failed)
    for key, values in samples.items():
        report['measures'][key]['mc'] = {
            'count': len(values), 'min': min(values) if values else None,
            'max': max(values) if values else None,
            'mean': statistics.mean(values) if values else None,
            'std': statistics.pstdev(values) if values else None,
            'fail_count': fail_counts[key],
        }
    if mc and not mc_stats['fail_count'] and not mc_stats['error_count']:
        mc_stats['rule_of_three_upper_95'] = min(1.0, 3 / mc)
        notes.append(f'Monte Carlo observed 0 failures in {mc} samples. The approximate 95% upper failure-rate bound is 3/N (capped at 1); this does not mean the circuit never fails.')
    if mc == 0:
        notes.append('Monte Carlo disabled (--mc 0); no statistical failure-rate bound is available.')

    report['verdict'] = ('ERROR' if errors else 'FAIL' if nominal_failed else
                         'FRAGILE' if corners['fail_count'] or mc_stats['fail_count'] else 'PASS')
    report['faults'] = fault_coverage(spec, runner) if not no_faults else {'enabled': False}
    if not no_faults and report['faults']['undetected']:
        notes.append('Undetected faults mean the specification is blind to those faults; they are not a bug in this tool.')
    if not no_faults and report['faults']['errors']:
        notes.append('Fault simulation errors count as detected and are labeled error, with diagnostics; they do not change the tolerance verdict.')
    if not no_faults and not report['faults']['total']:
        notes.append('No supported fault targets; fault coverage is undefined.')
    return report

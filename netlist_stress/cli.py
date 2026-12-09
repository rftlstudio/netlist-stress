"""Command-line entry point."""

import argparse
from pathlib import Path
import sys

from . import __version__
from .analyses import DEFAULT_MC, DEFAULT_SEED, verify
from .netlist import NetlistError
from .report import write_reports
from .runner import Runner, RunnerError
from .spec import SpecError, load_spec


def _nonnegative(value):
    number = int(value)
    if number < 0:
        raise argparse.ArgumentTypeError('must be nonnegative')
    return number


def main(argv=None):
    parser = argparse.ArgumentParser(description='Verify SPICE tolerances and specification fault coverage.')
    commands = parser.add_subparsers(dest='command', required=True)
    command = commands.add_parser('verify', help='run nominal, corners, Monte Carlo, and faults')
    command.add_argument('spec', type=Path)
    command.add_argument('--no-faults', action='store_true')
    command.add_argument('--mc', type=_nonnegative, default=DEFAULT_MC)
    command.add_argument('--seed', type=int, default=DEFAULT_SEED)
    command.add_argument('--dist', choices=('uniform', 'gauss'), default='uniform')
    command.add_argument('--json', type=Path)
    command.add_argument('--md', type=Path)
    args = parser.parse_args(argv)
    version = 'unavailable (ngspice --version not run)'
    name = args.spec.stem
    try:
        spec = load_spec(args.spec)
        name = spec.name
        runner = Runner()
        version = runner.version
        report = verify(spec, runner, args.mc, args.seed, args.dist, args.no_faults)
    except (SpecError, NetlistError, RunnerError, OSError, UnicodeError) as exc:
        report = {'schema_version': 1, 'tool_version': __version__, 'name': name,
                  'verdict': 'ERROR', 'ngspice_version': version,
                  'errors': [{'phase': 'setup', 'message': str(exc)}], 'notes': []}
    try:
        write_reports(report, args.json, args.md)
    except (OSError, UnicodeError) as exc:
        print(f'ERROR: cannot write report: {exc}', file=sys.stderr)
        return 2
    qualifiers = []
    if report.get('partial'):
        coverage = report['tolerance_coverage']
        qualifiers.append(f"partial: {coverage['toleranced']}/{coverage['eligible']} elements toleranced")
    sweep_errors = [error for error in report.get('errors', [])
                    if error['phase'] in ('corners', 'mc')]
    if sweep_errors:
        first = sweep_errors[0]
        qualifiers.append(f"errors: corners={report['corners']['error_count']}, "
                          f"MC={report['monte_carlo']['error_count']}; "
                          f"first: {first['phase']}: {first['message']}")
    detail = f" ({'; '.join(qualifiers)})" if qualifiers else ''
    print(f"{report['verdict']}{detail}: {report['name']}")
    print(report['ngspice_version'])
    faults = report.get('faults', {})
    if faults.get('enabled'):
        coverage = faults['coverage_percent']
        percentage = f'{coverage:.6g}%' if coverage is not None else 'undefined'
        print(f"Fault coverage: {faults['detected']}/{faults['total']} ({percentage})")
    for error in report.get('errors', []):
        print(f"ERROR [{error['phase']}]: {error['message']}", file=sys.stderr)
    return {'PASS': 0, 'FRAGILE': 1, 'FAIL': 1, 'ERROR': 2}[report['verdict']]

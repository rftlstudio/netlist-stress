"""Stable JSON (six significant digits) and readable Markdown reports."""

import json
import math
from pathlib import Path


def to_json(value) -> str:
    # A small recursive encoder keeps floats numeric while controlling their
    # literal spelling; json.dumps handles all string escaping.
    def encode(item, level=0):
        if isinstance(item, float):
            if not math.isfinite(item):
                raise ValueError('non-finite report value')
            return format(item, '.6g') if item else '0'
        if isinstance(item, dict):
            if not item:
                return '{}'
            entries = [' ' * (level + 2) + json.dumps(key, ensure_ascii=False) + ': ' + encode(item[key], level + 2)
                       for key in sorted(item)]
            return '{\n' + ',\n'.join(entries) + '\n' + ' ' * level + '}'
        if isinstance(item, (list, tuple)):
            if not item:
                return '[]'
            return '[\n' + ',\n'.join(' ' * (level + 2) + encode(v, level + 2) for v in item) + '\n' + ' ' * level + ']'
        return json.dumps(item, ensure_ascii=False, allow_nan=False)
    return encode(value) + '\n'


def _fmt(value):
    if value is None:
        return '—'
    if isinstance(value, float):
        return format(value, '.6g')
    return str(value)


def _cell(value):
    return _fmt(value).replace('|', '\\|').replace('\n', ' ')


def to_markdown(report):
    lines = [f"# {report['name']}", '', f"**Verdict: {report['verdict']}**", '']
    if report.get('partial'):
        coverage = report['tolerance_coverage']
        skipped = ', '.join(coverage['skipped'])
        lines += [f"**Verdict covers {coverage['toleranced']} of {coverage['eligible']} eligible elements; "
                  f"skipped: {skipped} (reasons below).**", '']
    lines += ['## ngspice version', '', '```text', report['ngspice_version'], '```', '']
    if 'config' in report:
        config = report['config']
        lines += [f"Analysis: {report['analysis']}; Monte Carlo: {config['mc_samples']} samples; seed: {config['seed']}; distribution: {config['distribution']}.", '']
    if report.get('measures'):
        lines += ['## Measurements', '',
                  '| Measure | Limits | Nominal | Corner min | Corner max | MC min | MC max | MC mean | MC std | MC failures |',
                  '| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |']
        for key, measure in report['measures'].items():
            corner, mc = measure['corners'], measure['mc']
            limits = f"{_fmt(measure['min'])} … {_fmt(measure['max'])}" if measure['judged'] else 'reported only'
            row = [key, limits, measure['nominal'], corner['min'], corner['max'],
                   mc['min'], mc['max'], mc['mean'], mc['std'], mc['fail_count']]
            lines.append('| ' + ' | '.join(_cell(v) for v in row) + ' |')
        lines += ['', 'Corner combinations (actual element values in base units):', '']
        for key, measure in report['measures'].items():
            corner = measure['corners']
            for side in ('min', 'max'):
                combo = corner[side + '_combination']
                label = ', '.join(f'{k}={_fmt(v)}' for k, v in sorted(combo.items())) if combo else 'none'
                lines.append(f'- {key} {side}: {label}')
        lines += ['', f"Corners: {report['corners']['runs']} runs, {report['corners']['fail_count']} failures, {report['corners']['error_count']} errors; skipped: {report['corners']['skipped']}.",
                  f"Monte Carlo: {report['monte_carlo']['fail_count']} failing runs, {report['monte_carlo']['error_count']} errors.", '']
        bound = report['monte_carlo']['rule_of_three_upper_95']
        if bound is not None:
            lines += [f'Zero observed MC failures: approximate 95% upper failure-rate bound 3/N = {_fmt(100 * bound)}% (capped at 100%). This is not a guarantee of zero failures.', '']
    faults = report.get('faults', {})
    if faults.get('enabled'):
        lines += ['## Specification fault coverage', '',
                  f"Coverage: {faults['detected']}/{faults['total']} = {_fmt(faults['coverage_percent'])}% (errors count as detected).", '',
                  '| Element | open | short | drift_up | drift_down |',
                  '| --- | --- | --- | --- | --- |']
        for key, row in faults['matrix'].items():
            lines.append('| ' + ' | '.join([key] + [row[f]['status'] for f in ('open', 'short', 'drift_up', 'drift_down')]) + ' |')
        lines += ['', 'Fault details:', '']
        for key, row in faults['matrix'].items():
            for fault, result in row.items():
                values = ', '.join(f'{k}={_fmt(v)}' for k, v in result['values'].items()) or 'no values'
                reason = result['error'] or ', '.join(result['failed_measures']) or 'no limit violated'
                lines.append(f'- {key} {fault}: {result["status"]}; {values}; {reason}')
        lines.append('')
    elif 'faults' in report:
        lines += ['Fault injection disabled.', '']
    if report.get('errors'):
        lines += ['## Errors', '']
        lines += [f'- {error["phase"]}: {error["message"]}' for error in report['errors']]
        lines.append('')
    if report.get('notes'):
        lines += ['## Notes', ''] + [f'- {note}' for note in report['notes']] + ['']
    return '\n'.join(lines)


def write_reports(report, json_path=None, md_path=None):
    for destination, text in ((json_path, to_json(report)), (md_path, to_markdown(report))):
        if destination:
            path = Path(destination)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding='utf-8', newline='\n')

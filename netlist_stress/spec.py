"""Load and validate a small, explicit verification specification."""

from dataclasses import dataclass
from pathlib import Path
import re

import yaml

from .netlist import Netlist
from .units import parse_value


class SpecError(ValueError):
    pass


class _UniqueLoader(yaml.SafeLoader):
    pass


def _mapping(loader, node):
    result = {}
    for key_node, value_node in node.value:
        key = loader.construct_object(key_node)
        if not isinstance(key, str):
            raise SpecError("YAML mapping keys must be strings")
        if key in result:
            raise SpecError(f"duplicate YAML key: {key}")
        result[key] = loader.construct_object(value_node)
    return result


_UniqueLoader.add_constructor(yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG, _mapping)


def mapping(value, label, allowed=None):
    if not isinstance(value, dict):
        raise SpecError(f"{label} must be a mapping")
    if allowed is not None:
        unknown = set(value) - set(allowed)
        if unknown:
            raise SpecError(f"unknown {label} field(s): {', '.join(sorted(unknown))}")
    return value


def number(value, label):
    try:
        return parse_value(value)
    except ValueError as exc:
        raise SpecError(f"{label}: {exc}") from exc


def single_line(value, label):
    if not isinstance(value, str) or not value.strip() or any(c in value for c in '\r\n;'):
        raise SpecError(f"{label} must be a nonempty single-line expression without semicolons")
    return value.strip()


@dataclass(frozen=True)
class Measure:
    name: str
    expr: str | None
    meas: str | None
    minimum: float | None
    maximum: float | None

    @property
    def judged(self):
        return self.minimum is not None or self.maximum is not None

    def fails(self, value):
        return ((self.minimum is not None and value < self.minimum) or
                (self.maximum is not None and value > self.maximum))


@dataclass
class Spec:
    name: str
    netlist: Netlist
    analysis: str
    settings: dict
    measures: dict[str, Measure]
    tolerances: dict[str, float]
    fault_targets: list[str]
    notes: list[str]
    tolerance_coverage: dict


def load_spec(path: str | Path) -> Spec:
    path = Path(path).resolve()
    try:
        raw = yaml.load(path.read_text(encoding='utf-8-sig'), Loader=_UniqueLoader)
    except yaml.YAMLError as exc:
        raise SpecError(f"invalid YAML: {exc}") from exc
    raw = mapping(raw, 'spec', {'name', 'netlist', 'analysis', 'tran', 'ac',
                               'tolerances', 'measures', 'fault_targets'})
    name = raw.get('name')
    if not isinstance(name, str) or not name.strip():
        raise SpecError('name must be a nonempty string')
    netlist_name = raw.get('netlist')
    if not isinstance(netlist_name, str) or not netlist_name.strip():
        raise SpecError('netlist must be a path string, relative to the spec file')
    netlist = Netlist.load(path.parent / netlist_name)
    analysis = raw.get('analysis')
    if analysis not in ('op', 'ac', 'tran'):
        raise SpecError('analysis must be op, ac, or tran')
    settings = {}
    for mode in ('ac', 'tran'):
        if mode != analysis and raw.get(mode) is not None:
            raise SpecError(f'{mode} must be null or omitted for analysis {analysis}')
    if analysis in ('ac', 'tran'):
        fields = {'points_per_decade', 'start', 'stop'} if analysis == 'ac' else {'step', 'stop'}
        values = mapping(raw.get(analysis), analysis, fields)
        if set(values) != fields:
            raise SpecError(f'{analysis} requires {", ".join(sorted(fields))}')
        for key, value in values.items():
            if key == 'points_per_decade':
                if type(value) is not int or value <= 0:
                    raise SpecError('ac.points_per_decade must be a positive integer')
                settings[key] = value
            else:
                settings[key] = number(value, f'{analysis}.{key}')
                if settings[key] <= 0:
                    raise SpecError(f'{analysis}.{key} must be positive')
        if analysis == 'ac' and settings['start'] >= settings['stop']:
            raise SpecError('ac.start must be less than ac.stop')
        if analysis == 'tran' and settings['step'] > settings['stop']:
            raise SpecError('tran.step must not exceed tran.stop')

    measures = {}
    for key, data in mapping(raw.get('measures'), 'measures').items():
        if not re.fullmatch(r'[A-Za-z][A-Za-z0-9_]*', key):
            raise SpecError(f'invalid measure name: {key!r}')
        if key.lower() in {m.lower() for m in measures}:
            raise SpecError(f'duplicate measure name (case insensitive): {key}')
        data = mapping(data, f'measure {key}', {'expr', 'meas', 'min', 'max'})
        if ('expr' in data) == ('meas' in data):
            raise SpecError(f'measure {key} requires exactly one of expr or meas')
        expr = single_line(data['expr'], f'{key}.expr') if 'expr' in data else None
        meas = single_line(data['meas'], f'{key}.meas') if 'meas' in data else None
        if analysis == 'op' and expr is None:
            raise SpecError(f'op measure {key} requires expr')
        if analysis != 'op':
            if meas is None:
                raise SpecError(f'{analysis} measure {key} requires meas')
            parts = meas.split(maxsplit=2)
            if len(parts) != 3 or parts[0].lower() != analysis or parts[1].lower() != key.lower():
                raise SpecError(f'{key}.meas must start with "{analysis} {key} "')
        low = number(data['min'], f'{key}.min') if 'min' in data else None
        high = number(data['max'], f'{key}.max') if 'max' in data else None
        if low is not None and high is not None and low > high:
            raise SpecError(f'{key}.min must not exceed max')
        measures[key] = Measure(key, expr, meas, low, high)
    if not measures:
        raise SpecError('measures must not be empty')

    tolerances = mapping(raw.get('tolerances', {}), 'tolerances', {'R', 'C', 'L', 'overrides'})
    prefixes = {}
    for kind in 'RCL':
        prefixes[kind] = number(tolerances.get(kind, 0), f'tolerances.{kind}')
        if not 0 <= prefixes[kind] < 1:
            raise SpecError(f'tolerances.{kind} must be in [0, 1)')
    overrides = {}
    for key, value in mapping(tolerances.get('overrides', {}), 'overrides').items():
        upper = key.upper()
        if upper not in netlist.elements:
            raise SpecError(f'unknown top-level passive element in overrides: {key}')
        if upper in overrides:
            raise SpecError(f'duplicate override (case insensitive): {key}')
        overrides[upper] = number(value, f'override {key}')
        if not 0 <= overrides[upper] < 1:
            raise SpecError(f'override {key} must be in [0, 1)')

    targets = raw.get('fault_targets', 'auto')
    if targets == 'auto':
        targets = sorted(netlist.elements)
    elif isinstance(targets, list) and all(isinstance(key, str) for key in targets):
        targets = [key.upper() for key in targets]
        if len(set(targets)) != len(targets):
            raise SpecError('duplicate fault target (case insensitive)')
        for key in targets:
            if key not in netlist.elements:
                raise SpecError(f'unknown top-level passive fault target: {key}')
    else:
        raise SpecError('fault_targets must be auto or a list of passive element names')

    notes, selected_tolerances, selected_targets = netlist.notes.copy(), {}, []
    eligible, skipped = 0, []
    for key, element in sorted(netlist.elements.items()):
        tolerance = overrides.get(key, prefixes[element.kind])
        if tolerance > 0:
            eligible += 1
        if element.value is None:
            if tolerance > 0:
                skipped.append(element.name)
            if tolerance > 0 or key in targets:
                notes.append(f'Skipped {element.name}: {element.reason}.')
            continue
        if tolerance > 0:
            selected_tolerances[key] = tolerance
        if key in targets:
            selected_targets.append(key)
    if not any(m.judged for m in measures.values()):
        notes.append('No measure has limits; values are reported but no specification constraint is judged.')
    return Spec(name, netlist, analysis, settings, measures,
                selected_tolerances, selected_targets, notes,
                {'eligible': eligible, 'toleranced': len(selected_tolerances), 'skipped': skipped})

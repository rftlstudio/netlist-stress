from dataclasses import replace
import json
import math
from pathlib import Path
import subprocess
import sys

import pytest

from netlist_stress.analyses import verify
from netlist_stress.spec import load_spec

pytestmark = pytest.mark.integration
ROOT = Path(__file__).resolve().parents[1]


def test_divider_known_answers(divider, runner):
    report = verify(divider, runner)
    assert report['verdict'] == 'FRAGILE'
    assert report['partial'] is False
    assert report['tolerance_coverage'] == {'eligible': 2, 'toleranced': 2, 'skipped': []}
    measure = report['measures']['vout']
    assert measure['nominal'] == pytest.approx(3.3333, rel=1e-3)
    assert measure['corners']['min'] == pytest.approx(3.2203, rel=1e-3)
    assert measure['corners']['max'] == pytest.approx(3.4426, rel=1e-3)
    assert measure['corners']['min_combination'] == {'R1': 10500, 'R2': 19000}
    assert measure['corners']['max_combination'] == {'R1': 9500, 'R2': 21000}
    assert report['faults']['coverage_percent'] == 75
    matrix = report['faults']['matrix']
    for key in ('R1', 'R2'):
        for fault in ('open', 'short'):
            assert matrix[key][fault]['status'] == 'detected'
    assert matrix['R1']['drift_down']['status'] == 'detected'
    assert matrix['R2']['drift_up']['status'] == 'detected'
    assert matrix['R1']['drift_up']['status'] == 'undetected'
    assert matrix['R2']['drift_down']['status'] == 'undetected'
    for key, fault, expected in [('R1', 'drift_down', 3.571), ('R2', 'drift_up', 3.529),
                                 ('R1', 'drift_up', 3.125), ('R2', 'drift_down', 3.077)]:
        assert matrix[key][fault]['values']['vout'] == pytest.approx(expected, rel=1e-3)
    assert not report['errors']
    assert report['faults']['errors'] == 0


@pytest.mark.parametrize('low,high,verdict', [(3, 3.5, 'PASS'), (3.4, 3.6, 'FAIL')])
def test_divider_other_windows(divider, runner, low, high, verdict):
    divider.measures['vout'] = replace(divider.measures['vout'], minimum=low, maximum=high)
    report = verify(divider, runner, mc=20, no_faults=True)
    assert report['verdict'] == verdict
    if verdict == 'PASS':
        assert report['monte_carlo']['rule_of_three_upper_95'] == pytest.approx(3 / 20)


def test_rc_known_answer(runner):
    spec = load_spec(ROOT / 'examples/rc_lowpass/spec.yaml')
    report = verify(spec, runner, mc=20)
    assert report['verdict'] == 'FRAGILE'
    assert report['measures']['fc']['nominal'] == pytest.approx(994.7, rel=.005)
    expected = 1 / (2 * math.pi * 1600 * 100e-9)
    assert report['measures']['fc']['nominal'] == pytest.approx(expected, rel=1e-3)
    assert report['measures']['fc']['corners']['min'] == pytest.approx(expected / (1.05 * 1.1), rel=1e-3)
    assert report['measures']['fc']['corners']['max'] == pytest.approx(expected / (.95 * .9), rel=1e-3)


def test_cli_byte_identical_json(runner, tmp_path):
    paths = [tmp_path / f'report-{i}.json' for i in range(2)]
    for path in paths:
        result = subprocess.run([sys.executable, '-m', 'netlist_stress', 'verify',
                                 str(ROOT / 'examples/divider/spec.yaml'), '--mc', '20', '--seed', '42',
                                 '--json', str(path), '--md', str(path.with_suffix('.md'))],
                                cwd=ROOT, capture_output=True, text=True)
        assert result.returncode == 1, result.stdout + result.stderr
        assert 'ngspice' in result.stdout.lower()
        assert path.with_suffix('.md').exists()
    assert paths[0].read_bytes() == paths[1].read_bytes()
    assert json.loads(paths[0].read_text())['verdict'] == 'FRAGILE'


def test_parameter_subcircuit_and_control(make_spec, runner):
    text = ('Title\n.param rval=10k\nV1 in 0 5\nR1 in out {rval}\nR2 out 0 20k\n'
            '.subckt cell a b\nRlocal a b 1meg\n.ends cell\nX1 in 0 cell\n'
            '.control\nthis_command_must_not_run\n.endc\n.end\n')
    spec = make_spec(text)
    report = verify(spec, runner, mc=2)
    assert report['verdict'] != 'ERROR'
    assert report['measures']['vout']['nominal'] == pytest.approx(10 / 3, rel=1e-3)
    assert any('Skipped R1' in note for note in report['notes'])
    assert any('cell/Rlocal' in note for note in report['notes'])
    assert any('Removed existing .control' in note for note in report['notes'])


def test_transient_measure(make_spec, runner):
    text = 'RC step\nV1 in 0 PULSE(0 1 0 1n 1n 10m 20m)\nR1 in out 1k\nC1 out 0 1u\n.end\n'
    spec = make_spec(text, analysis='tran', tran={'step': '10u', 'stop': '5m'},
                     tolerances={}, fault_targets=[],
                     measures={'final': {'meas': 'tran final FIND v(out) AT=5m', 'min': .99, 'max': .995}})
    report = verify(spec, runner, mc=0)
    assert report['verdict'] == 'PASS', report['errors']
    assert report['measures']['final']['nominal'] == pytest.approx(1 - math.exp(-5), rel=1e-3)


def test_relative_include(make_spec, runner, tmp_path):
    (tmp_path / 'parts.inc').write_text('R2 out 0 20k\n')
    spec = make_spec('Title\nV1 in 0 5\nR1 in out 10k\n.include "parts.inc"\n.end\n')
    result = runner.run(spec, spec.netlist.render())
    assert result.error is None
    assert result.values['vout'] == pytest.approx(10 / 3, rel=1e-3)


def test_actual_missing_measure_is_error(make_spec, runner):
    spec = make_spec(measures={'vout': {'expr': 'v(nonexistent)', 'min': 0}})
    report = verify(spec, runner, mc=0, no_faults=True)
    assert report['verdict'] == 'ERROR'
    assert any('missing measure' in error['message'] for error in report['errors'])


@pytest.mark.parametrize('literal', [
    '10Ohm', '2kohm', '100nF', '1mF', '1Meg', '1F', '10kOhm', '4.7uH', '2milOhm',
])
def test_literal_parser_matches_ngspice(literal, make_spec, runner):
    from netlist_stress.units import parse_value
    # A source passes the original literal straight to ngspice. Reading its
    # voltage avoids resistance floors and independently exercises SPICE parsing.
    spec = make_spec(f'Literal probe\nV1 out 0 DC {literal}\nR1 out 0 1k\n.end\n',
                     tolerances={}, fault_targets=[], measures={'vout': {'expr': 'v(out)'}})
    result = runner.run(spec, spec.netlist.render())
    assert result.error is None
    # No absolute tolerance: 1F must not accidentally pass as zero or one.
    assert parse_value(literal) == pytest.approx(result.values['vout'], rel=1e-12, abs=0)


def test_unit_suffix_and_parameter_repro(make_spec, runner, tmp_path, capsys):
    from netlist_stress.cli import main
    text = ('Review repro\n.param rval=20k\nV1 in 0 DC 5\nR1 in out 10kOhm\n'
            'R2 out 0 {rval}\nC1 out 0 100nF\nRload out 0 1MEG\n.end\n')
    spec = make_spec(text, tolerances={'R': .05, 'C': .1})
    json_path, md_path = tmp_path / 'report.json', tmp_path / 'report.md'
    assert main(['verify', str(tmp_path / 'spec.yaml'), '--mc', '5', '--no-faults',
                 '--json', str(json_path), '--md', str(md_path)]) == 0
    report = json.loads(json_path.read_text(encoding='utf-8'))
    # At 5%, omitting R2's variation still passes this window, but is partial.
    assert report['verdict'] == 'PASS'
    assert report['partial'] is True
    assert report['tolerance_coverage'] == {'eligible': 4, 'toleranced': 3, 'skipped': ['R2']}
    assert set(report['config']['tolerances']) == {'R1', 'C1', 'RLOAD'}
    assert report['measures']['vout']['corners']['max'] < 3.4
    assert any('Skipped R2' in note and '{rval}' in note for note in report['notes'])
    assert capsys.readouterr().out.splitlines()[0] == 'PASS (partial: 3/4 elements toleranced): test'
    md = md_path.read_text(encoding='utf-8')
    assert '**Verdict: PASS**\n\n**Verdict covers 3 of 4 eligible elements; skipped: R2 (reasons below).**' in md

    # Resolving the same nominal R2 value exposes its tolerance contribution.
    resolved = make_spec(text.replace('R2 out 0 {rval}', 'R2 out 0 20k'),
                         tolerances={'R': .05, 'C': .1})
    complete = verify(resolved, runner, mc=0, no_faults=True)
    assert complete['verdict'] == 'FRAGILE'
    assert complete['partial'] is False
    assert complete['tolerance_coverage'] == {'eligible': 4, 'toleranced': 4, 'skipped': []}
    assert complete['measures']['vout']['corners']['max'] > 3.4

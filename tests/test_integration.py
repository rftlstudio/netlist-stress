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

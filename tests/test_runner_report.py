import json
import subprocess
from types import SimpleNamespace

import pytest

from netlist_stress import runner as runner_module
from netlist_stress.cli import main
from netlist_stress.report import to_json
from netlist_stress.runner import Runner, RunnerError, parse_output, prepare_circuit


def test_output_errors_and_precision():
    assert parse_output('vout = 3.33333333333333\n', {'out': 'vout'}, 0).values['out'] == pytest.approx(10 / 3)
    assert parse_output('', {'out': 'vout'}, 0).error == 'missing measure: out'
    assert 'non-finite' in parse_output('vout = nan', {'out': 'vout'}, 0).error
    assert 'status 1' in parse_output('vout = 3.2', {'out': 'vout'}, 1).error
    assert 'doAnalyses' in parse_output('doAnalyses: TRAN: timestep too small\nvout = 1', {'out': 'vout'}, 0).error
    assert '<netlist>' in parse_output('Error in C:/tmp/run.cir', {}, 0, 'C:/tmp/run.cir').error


def test_timeout_and_invocation(monkeypatch, divider):
    monkeypatch.setattr(runner_module, 'find_ngspice', lambda: 'ngspice')
    calls = []
    def invoke(command, **kwargs):
        calls.append((command, kwargs))
        if '--version' in command:
            return SimpleNamespace(returncode=0, stdout='ngspice-42\n', stderr='')
        raise subprocess.TimeoutExpired(command, 30)
    monkeypatch.setattr(runner_module.subprocess, 'run', invoke)
    result = Runner().run(divider, divider.netlist.render())
    assert '30 seconds' in result.error
    command, kwargs = calls[-1]
    assert command[1:3] == ['-n', '-b']
    assert kwargs['timeout'] == 30
    assert kwargs['cwd'] == divider.netlist.path.parent


def test_missing_binary_error_and_cli_report(monkeypatch, tmp_path, capsys):
    monkeypatch.setattr(runner_module, 'find_ngspice', lambda: None)
    with pytest.raises(RunnerError, match='missing from PATH'):
        Runner()
    root = __import__('pathlib').Path(__file__).resolve().parents[1]
    destination = tmp_path / 'error.json'
    assert main(['verify', str(root / 'examples/divider/spec.yaml'), '--json', str(destination)]) == 2
    assert json.loads(destination.read_text())['verdict'] == 'ERROR'
    assert 'missing from PATH' in capsys.readouterr().err


def test_json_numeric_precision_and_order():
    text = to_json({'z': 1 / 3, 'a': [1e-9, -0.0, 'Ã¼']})
    assert text.index('"a"') < text.index('"z"')
    assert '0.333333' in text
    assert json.loads(text) == {'a': [1e-9, 0, 'Ã¼'], 'z': .333333}
    with pytest.raises(ValueError):
        to_json({'x': float('nan')})


def test_generated_control(divider):
    text, aliases = prepare_circuit(divider, divider.netlist.render())
    assert text.count('.control') == 1
    assert text.endswith('.endc\n.end\n')
    assert aliases == {'vout': 'nls_measure_0'}


def test_circuit_title_is_not_an_error():
    result = parse_output('Circuit: error amplifier with failed load\nvout = 3.2', {'out': 'vout'}, 0)
    assert result.error is None
    assert result.values == {'out': 3.2}


@pytest.mark.parametrize('value,verdict,exit_code', [(3.3, 'PASS', 0), (5, 'FAIL', 1)])
def test_partial_cli_and_markdown_preserve_verdict(make_spec, monkeypatch, capsys, tmp_path, value, verdict, exit_code):
    from netlist_stress import cli
    from netlist_stress.runner import RunResult
    spec = make_spec('Title\nR1 a 0 {r}\nR2 a 0 {r}\nR3 a 0 1k\n.end\n')
    monkeypatch.setattr(cli, 'load_spec', lambda path: spec)
    monkeypatch.setattr(cli, 'Runner', lambda: SimpleNamespace(
        version='test double', run=lambda spec, text: RunResult({'vout': value})))
    md_path = tmp_path / 'report.md'
    json_path = tmp_path / 'report.json'
    assert main(['verify', 'unused.yaml', '--mc', '0', '--no-faults',
                 '--md', str(md_path), '--json', str(json_path)]) == exit_code
    assert capsys.readouterr().out.splitlines()[0] == f'{verdict} (partial: 1/3 elements toleranced): test'
    assert json.loads(json_path.read_text())['partial'] is True
    assert '**Verdict covers 1 of 3 eligible elements; skipped: R1, R2 (reasons below).**' in md_path.read_text(encoding='utf-8')


@pytest.mark.parametrize('error_run,phase,counts', [
    (0, 'nominal', None), (1, 'corners', 'corners=1, MC=0'), (5, 'mc', 'corners=0, MC=1'),
])
def test_cli_explains_sweep_errors(divider, monkeypatch, capsys, error_run, phase, counts):
    from netlist_stress import cli
    from netlist_stress.runner import RunResult
    results = [RunResult({'vout': 3.3}) for _ in range(6)]
    results[error_run] = RunResult(error='test convergence failure')
    runs = iter(results)
    monkeypatch.setattr(cli, 'load_spec', lambda path: divider)
    monkeypatch.setattr(cli, 'Runner', lambda: SimpleNamespace(
        version='test double', run=lambda spec, text: next(runs)))
    assert main(['verify', 'unused.yaml', '--mc', '1', '--no-faults']) == 2
    captured = capsys.readouterr()
    first_line = captured.out.splitlines()[0]
    if counts is not None:
        assert first_line == (f'ERROR (errors: {counts}; first: {phase}: test convergence failure): '
                              'divider_5v_to_3v3')
    else:
        assert first_line == 'ERROR: divider_5v_to_3v3'
    assert f'ERROR [{phase}]: test convergence failure' in captured.err

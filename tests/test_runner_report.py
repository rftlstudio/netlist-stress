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

from dataclasses import replace
import random

import pytest

from netlist_stress.analyses import sample_changes, verify
from netlist_stress.runner import RunResult


class ConstantRunner:
    version = 'test double (not simulator evidence)'

    def __init__(self, result=None):
        self.result = result or RunResult({'vout': 10 / 3})
        self.calls = 0

    def run(self, spec, text):
        self.calls += 1
        return self.result


def test_corner_cap_still_runs_mc(make_spec):
    text = 'Title\n' + ''.join(f'R{i} a 0 1k\n' for i in range(11)) + '.end\n'
    spec = make_spec(text)
    runner = ConstantRunner()
    report = verify(spec, runner, mc=3, no_faults=True)
    assert runner.calls == 4
    assert report['corners']['skipped']
    assert report['monte_carlo']['runs'] == 3
    assert any('exceed the limit of 10' in note for note in report['notes'])


@pytest.mark.parametrize('distribution', ['uniform', 'gauss'])
def test_sampling_reproducibility_bounds_and_independent_rng(divider, distribution):
    state = random.getstate()
    first = list(sample_changes(divider, 200, 0, distribution))
    assert first == list(sample_changes(divider, 200, 0, distribution))
    assert first != list(sample_changes(divider, 200, 1, distribution))
    assert random.getstate() == state
    for changes in first:
        for key, value in changes.items():
            nominal = divider.netlist.elements[key].value
            assert nominal * .95 <= value <= nominal * 1.05


def test_rule_of_three_and_mc_zero(divider):
    report = verify(divider, ConstantRunner(), mc=200, no_faults=True)
    assert report['monte_carlo']['rule_of_three_upper_95'] == .015
    report = verify(divider, ConstantRunner(), mc=0, no_faults=True)
    assert report['monte_carlo']['rule_of_three_upper_95'] is None
    assert report['measures']['vout']['mc']['mean'] is None


def test_errors_take_precedence_over_pass_and_fail(divider):
    report = verify(divider, ConstantRunner(RunResult({'vout': 5}, 'simulation failed')), mc=2, no_faults=True)
    assert report['verdict'] == 'ERROR'
    assert report['corners']['error_count'] == 4
    assert report['monte_carlo']['error_count'] == 2
    assert report['monte_carlo']['rule_of_three_upper_95'] is None


def test_fault_errors_are_detected_separately(divider):
    class FaultErrors(ConstantRunner):
        def run(self, spec, text):
            self.calls += 1
            return RunResult(error='fault convergence failure') if self.calls > 5 else RunResult({'vout': 10 / 3})
    report = verify(divider, FaultErrors(), mc=0)
    assert report['verdict'] == 'PASS'
    assert report['faults']['errors'] == 8
    assert report['faults']['coverage_percent'] == 100
    assert report['faults']['matrix']['R1']['open']['status'] == 'error'


def test_no_targets_and_no_tolerances(make_spec):
    spec = make_spec(tolerances={}, fault_targets=[])
    report = verify(spec, ConstantRunner(), mc=0)
    assert report['corners']['runs'] == 1
    assert report['faults']['coverage_percent'] is None
    assert report['partial'] is False
    assert report['tolerance_coverage'] == {'eligible': 0, 'toleranced': 0, 'skipped': []}


def test_mc_detects_nonmonotonic_interior_failure(make_spec):
    spec = make_spec(tolerances={'R': .05, 'overrides': {'R2': 0}})
    class Nonmonotonic(ConstantRunner):
        def run(self, spec, text):
            self.calls += 1
            return RunResult({'vout': 5 if self.calls == 4 else 3.3})
    report = verify(spec, Nonmonotonic(), mc=2, no_faults=True)
    assert report['verdict'] == 'FRAGILE'
    assert report['corners']['fail_count'] == 0
    assert report['monte_carlo']['fail_count'] == 1
    assert report['measures']['vout']['mc']['fail_count'] == 1

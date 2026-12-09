import os
from pathlib import Path

import pytest
import yaml

from netlist_stress.runner import Runner, find_ngspice
from netlist_stress.spec import load_spec

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope='session')
def runner():
    if find_ngspice() is None:
        if os.environ.get('NETLIST_STRESS_REQUIRE_NGSPICE') == '1':
            pytest.fail('ngspice required for this test run but missing from PATH')
        pytest.skip('ngspice is not installed; set NETLIST_STRESS_REQUIRE_NGSPICE=1 to require integration tests')
    return Runner()


@pytest.fixture
def divider():
    return load_spec(ROOT / 'examples/divider/spec.yaml')


@pytest.fixture
def make_spec(tmp_path):
    def make(text=None, **updates):
        (tmp_path / 'test.cir').write_text(text or 'Divider\nV1 in 0 DC 5\nR1 in out 10k\nR2 out 0 20k\n.end\n')
        data = {'name': 'test', 'netlist': 'test.cir', 'analysis': 'op',
                'tolerances': {'R': 0.05},
                'measures': {'vout': {'expr': 'v(out)', 'min': 3, 'max': 3.4}}}
        data.update(updates)
        path = tmp_path / 'spec.yaml'
        path.write_text(yaml.safe_dump(data, sort_keys=False))
        return load_spec(path)
    return make

import pytest

from netlist_stress.spec import SpecError, load_spec


@pytest.mark.parametrize('update,match', [
    ({'analysis': 'dc'}, 'analysis'),
    ({'measures': {'vout': {'min': 0}}}, 'exactly one'),
    ({'measures': {'vout': {'expr': 'v(out)', 'meas': 'op vout'}}}, 'exactly one'),
    ({'measures': {}}, 'must not be empty'),
    ({'measures': {'vout': {'expr': 'v(out)', 'min': 4, 'max': 3}}}, 'must not exceed'),
    ({'measures': {'vout': {'expr': 'v(out)\nquit'}}}, 'single-line'),
    ({'measures': {'vout': {'expr': 'v(out)', 'min': float('nan')}}}, 'unsupported'),
    ({'tolerances': {'V': .1}}, 'unknown'),
    ({'tolerances': {'R': 1}}, r'\[0, 1\)'),
    ({'tolerances': {'R': -.1}}, r'\[0, 1\)'),
    ({'tolerances': {'R': True}}, 'boolean'),
    ({'tolerances': {'overrides': {'R99': .01}}}, 'unknown'),
    ({'tolerances': {'overrides': {'R1': .01, 'r1': .02}}}, 'duplicate'),
    ({'fault_targets': ['V1']}, 'unknown'),
    ({'fault_targets': ['R1', 'r1']}, 'duplicate'),
    ({'fault_targets': 'everything'}, 'must be auto'),
    ({'ac': {'start': 10}}, 'must be null'),
    ({'typo': 'yes'}, 'unknown'),
    ({'analysis': 'ac', 'ac': {'points_per_decade': 0, 'start': 10, 'stop': 100}}, 'positive integer'),
    ({'analysis': 'tran', 'tran': {'step': '2m', 'stop': '1m'}}, 'must not exceed'),
])
def test_invalid_spec(make_spec, update, match):
    with pytest.raises(SpecError, match=match):
        make_spec(**update)


def test_overrides_and_unjudged(make_spec):
    spec = make_spec(tolerances={'R': .05, 'overrides': {'r1': .01, 'R2': 0}},
                     measures={'vout': {'expr': 'v(out)'}}, fault_targets=['r1'])
    assert spec.tolerances == {'R1': .01}
    assert spec.fault_targets == ['R1']
    assert not spec.measures['vout'].judged
    assert 'No measure has limits' in spec.notes[-1]


def test_skipped_parameters(make_spec):
    spec = make_spec('Title\n.param rval=10k\nV1 in 0 5\nR1 in out {rval}\nR2 out 0 20k\n.end\n')
    assert spec.tolerances == {'R2': .05}
    assert spec.fault_targets == ['R2']
    assert any('Skipped R1' in note for note in spec.notes)


def test_duplicate_yaml_keys(tmp_path):
    path = tmp_path / 'duplicate.yaml'
    path.write_text('name: one\nname: two\n')
    with pytest.raises(SpecError, match='duplicate YAML key'):
        load_spec(path)

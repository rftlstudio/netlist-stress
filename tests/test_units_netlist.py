import pytest

from netlist_stress.netlist import Netlist, NetlistError
from netlist_stress.units import format_value, parse_value
from netlist_stress.faults import mutate


@pytest.mark.parametrize('text,value', [
    ('1M', .001), ('1MEG', 1e6), ('1mEg', 1e6), ('4.7K', 4700),
    ('2mil', 50.8e-6), ('3MIL', 76.2e-6), ('1F', 1e-15), ('1P', 1e-12),
    ('1N', 1e-9), ('1U', 1e-6), ('1G', 1e9), ('1T', 1e12),
    ('-2.5e-3', -.0025), ('+.5k', 500), ('0', 0), ('2e2u', 2e-4),
])
def test_spice_suffixes(text, value):
    assert parse_value(text) == pytest.approx(value)
    assert parse_value(format_value(value)) == pytest.approx(value)


@pytest.mark.parametrize('text', ['{param}', '10kohm', 'nan', 'inf', '1e999', '1x', True])
def test_reject_unknown_values(text):
    with pytest.raises(ValueError):
        parse_value(text)


def test_preserve_unknown_lines_and_title():
    text = ('R title that is not a resistor\nV1 in 0 5\nR1 in out 10k $ keep\n'
            'R2 out 0 {r}\nR3 in 0 1k\n+ tc=0.01\n'
            '.subckt cell a b\nRnested a b 5k\n.ends\n'
            'X1 in 0 cell\n.model d D\n.end\n')
    netlist = Netlist.parse(text)
    assert set(netlist.elements) == {'R1', 'R2', 'R3'}
    assert netlist.elements['R2'].value is None
    assert netlist.elements['R3'].value is None
    assert netlist.render() == text
    assert netlist.render({'R1': 1234}) == text.replace('10k', '1234')
    assert 'cell/Rnested' in netlist.notes[0]


def test_remove_control_only():
    text = 'Title\nR1 in 0 1k\n.control\necho hello\n.endc\n.end\n'
    netlist = Netlist.parse(text)
    assert netlist.render() == 'Title\nR1 in 0 1k\n.end\n'
    assert 'Removed existing .control' in netlist.notes[0]
    with pytest.raises(NetlistError, match='unterminated'):
        Netlist.parse('Title\n.control\nop\n')
    with pytest.raises(NetlistError, match='duplicate'):
        Netlist.parse('Title\nR1 a 0 1k\nr1 b 0 2k\n')


@pytest.mark.parametrize('kind', ['R', 'C', 'L'])
@pytest.mark.parametrize('fault', ['open', 'short', 'drift_up', 'drift_down'])
def test_fault_mutations(kind, fault):
    netlist = Netlist.parse(f'Title\n{kind}1 a b 10\n.end\n')
    changed = Netlist.parse(mutate(netlist, f'{kind}1', fault))
    element, = changed.elements.values()
    expected = {'open': 1e-18 if kind == 'C' else 1e12,
                'short': 1e-3, 'drift_up': 12, 'drift_down': 8}[fault]
    assert element.value == pytest.approx(expected)
    assert element.nodes == ('a', 'b')
    assert element.kind == ('R' if kind == 'L' and fault in ('open', 'short') or kind == 'C' and fault == 'short' else kind)


def test_fault_name_collision():
    netlist = Netlist.parse('Title\nC1 a b 1u\nR_NLS_FAULT_C1 a 0 1k\n.end\n')
    changed = Netlist.parse(mutate(netlist, 'C1', 'short'))
    assert len(changed.elements) == 2
    assert 'R_NLS_FAULT_C1_' in changed.elements

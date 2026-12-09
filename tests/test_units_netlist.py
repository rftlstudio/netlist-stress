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


@pytest.mark.parametrize('text', ['{param}', '10kohm2', 'nan', 'inf', '1e999', '1x2', True, '10k\u03a9', '1\u212a', '1k\u017f', '1u\u0130', '100nF2', '1megOhm3', '10k Ohm'])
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


@pytest.mark.parametrize('literal,expected', [
    ('10Ohm', 10), ('2kohm', 2000), ('100nF', 1e-7),
    ('1mF', 1e-3), ('1Meg', 1e6), ('1F', 1e-15),
    ('10kOhm', 10000), ('4.7uH', 4.7e-6), ('2milOhm', 50.8e-6),
    ('1xyz', 1), ('2e3Ohm', 2000),
])
def test_trailing_unit_letters(literal, expected):
    assert parse_value(literal) == pytest.approx(expected, rel=1e-12, abs=0)


def test_unit_letters_remain_editable():
    netlist = Netlist.parse('Title\nR1 in out 10kOhm\nC1 out 0 100nF\nL1 in 0 4.7uH\n.end\n')
    assert all(element.value is not None for element in netlist.elements.values())
    changed = Netlist.parse(netlist.render({'R1': 10500, 'C1': 110e-9, 'L1': 5e-6}))
    assert changed.elements['R1'].value == 10500
    assert changed.elements['C1'].value == pytest.approx(110e-9, rel=1e-12, abs=0)
    assert changed.elements['L1'].value == pytest.approx(5e-6, rel=1e-12, abs=0)

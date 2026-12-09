"""Single-fault nominal runs, measuring the specification's coverage."""

FAULTS = ('open', 'short', 'drift_up', 'drift_down')


def mutate(netlist, key, fault):
    element = netlist.elements[key]
    if fault not in FAULTS:
        raise ValueError(f'unknown fault: {fault}')
    if fault == 'drift_up':
        return netlist.render({key: element.value * 1.2})
    if fault == 'drift_down':
        return netlist.render({key: element.value * 0.8})
    value = 1e-3 if fault == 'short' else (1e-18 if element.kind == 'C' else 1e12)
    replace_with_resistor = element.kind == 'L' or (element.kind == 'C' and fault == 'short')
    if replace_with_resistor:
        name = f'R_NLS_FAULT_{key}'
        while name.upper() in netlist.elements:
            name += '_'
        return netlist.render(replacement=(key, name, value))
    return netlist.render({key: value})


def fault_coverage(spec, runner):
    matrix, total, detected, errors = {}, 0, 0, 0
    for key in spec.fault_targets:
        row = {}
        for fault in FAULTS:
            result = runner.run(spec, mutate(spec.netlist, key, fault))
            failed = [name for name, measure in spec.measures.items()
                      if name in result.values and measure.fails(result.values[name])]
            status = 'error' if result.error else 'detected' if failed else 'undetected'
            row[fault] = {'status': status, 'failed_measures': failed,
                          'values': result.values, 'error': result.error}
            total += 1
            detected += status != 'undetected'
            errors += status == 'error'
        matrix[key] = row
    return {'enabled': True, 'matrix': matrix, 'total': total, 'detected': detected,
            'undetected': total - detected, 'errors': errors,
            'coverage_percent': 100 * detected / total if total else None}

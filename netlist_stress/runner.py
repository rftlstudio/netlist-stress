"""Run ngspice in batch mode and extract scalar measurements."""

from dataclasses import dataclass, field
import math
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile

from .spec import Spec
from .units import format_value

TIMEOUT_SECONDS = 30


class RunnerError(RuntimeError):
    pass


@dataclass
class RunResult:
    values: dict[str, float] = field(default_factory=dict)
    error: str | None = None


def find_ngspice() -> str | None:
    # Official Windows packages name the console executable ngspice_con.exe.
    return shutil.which('ngspice_con') or shutil.which('ngspice')


def _invoke(binary, arguments, **kwargs):
    environment = os.environ.copy()
    environment.update(LC_ALL='C', OMP_NUM_THREADS='1')
    return subprocess.run([binary, *arguments], capture_output=True, text=True,
                          encoding='utf-8', errors='replace', timeout=TIMEOUT_SECONDS,
                          env=environment, **kwargs)


class Runner:
    def __init__(self):
        self.binary = find_ngspice()
        if self.binary is None:
            raise RunnerError('ngspice is missing from PATH. Install ngspice (Windows: ngspice_con.exe) and add its bin directory to PATH.')
        try:
            version = _invoke(self.binary, ['--version'])
        except subprocess.TimeoutExpired as exc:
            raise RunnerError('ngspice --version timed out after 30 seconds') from exc
        except OSError as exc:
            raise RunnerError(f'cannot execute ngspice: {exc.strerror}') from exc
        if version.returncode:
            raise RunnerError(f'ngspice --version failed (exit {version.returncode})')
        self.version = '\n'.join(line.rstrip() for line in (version.stdout + version.stderr).strip().splitlines())
        if not self.version:
            raise RunnerError('ngspice --version returned no version information')

    def run(self, spec: Spec, text: str) -> RunResult:
        circuit, aliases = prepare_circuit(spec, text)
        with tempfile.TemporaryDirectory(prefix='netlist-stress-') as directory:
            path = Path(directory) / 'run.cir'
            path.write_text(circuit, encoding='utf-8')
            try:
                result = _invoke(self.binary, ['-n', '-b', str(path)], cwd=spec.netlist.path.parent)
            except subprocess.TimeoutExpired:
                return RunResult(error='ngspice timed out after 30 seconds')
            except OSError as exc:
                return RunResult(error=f'cannot execute ngspice: {exc.strerror}')
            output = result.stdout + '\n' + result.stderr
            return parse_output(output, aliases, result.returncode, str(path))


def prepare_circuit(spec: Spec, text: str) -> tuple[str, dict[str, str]]:
    lines = text.splitlines()
    # Only the top-level .end is replaced; .ends and unknown lines survive.
    body = [line for index, line in enumerate(lines)
            if index == 0 or not re.match(r'^\s*\.end(?:\s|$)', line, re.I)]
    commands = ['.control', 'set noaskquit', 'set numdgt=15', 'set nomoremode']
    if spec.analysis == 'op':
        commands.append('op')
    elif spec.analysis == 'ac':
        settings = spec.settings
        commands.append(f"ac dec {settings['points_per_decade']} {format_value(settings['start'])} {format_value(settings['stop'])}")
    else:
        commands.append(f"tran {format_value(spec.settings['step'])} {format_value(spec.settings['stop'])}")
    aliases = {}
    for index, (key, measure) in enumerate(spec.measures.items()):
        if measure.expr is not None:
            alias = f'nls_measure_{index}'
            commands.extend([f'let {alias} = {measure.expr}', f'print {alias}'])
        else:
            alias = key.lower()
            commands.append(f'meas {measure.meas}')
        aliases[key] = alias
    commands.extend(['quit', '.endc', '.end'])
    return '\n'.join(body + commands) + '\n', aliases


def parse_output(output: str, aliases: dict[str, str], returncode: int, path: str = '') -> RunResult:
    values, errors = {}, []
    if returncode:
        errors.append(f'ngspice exited with status {returncode}')
    for line in output.splitlines():
        if re.search(r'^\s*(?:error(?:\s+(?:on|in)\b|:)|fatal\b|doAnalyses:|simulation interrupted\b)|timestep too small|no convergence|simulation\(s\) aborted', line, re.I):
            message = line.strip()
            if path:
                message = message.replace(path, '<netlist>').replace(path.replace('\\', '/'), '<netlist>')
            # Keep diagnostic context without embedding temporary filenames.
            errors.append(message)
    for name, alias in aliases.items():
        match = re.search(r'^\s*' + re.escape(alias) + r'\s*=\s*([^\s]+)', output, re.I | re.M)
        if match:
            try:
                value = float(match[1])
                if math.isfinite(value):
                    values[name] = value
                else:
                    errors.append(f'non-finite measure: {name}')
            except ValueError:
                errors.append(f'invalid scalar measure: {name}')
        else:
            errors.append(f'missing measure: {name}')
    return RunResult(values, '; '.join(dict.fromkeys(errors)) if errors else None)

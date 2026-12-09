"""Conservative editing of top-level, two-terminal numeric R/C/L lines."""

from dataclasses import dataclass
from pathlib import Path
import re

from .units import format_value, parse_value


class NetlistError(ValueError):
    pass


@dataclass(frozen=True)
class Element:
    name: str
    kind: str
    nodes: tuple[str, str]
    line: int
    value: float | None
    value_span: tuple[int, int] | None
    reason: str | None = None


@dataclass
class Netlist:
    path: Path
    lines: list[str]
    elements: dict[str, Element]
    notes: list[str]

    @classmethod
    def load(cls, path: Path) -> "Netlist":
        return cls.parse(path.read_text(encoding="utf-8-sig"), path)

    @classmethod
    def parse(cls, text: str, path: Path = Path("circuit.cir")) -> "Netlist":
        original = text.splitlines(keepends=True)
        if not original:
            raise NetlistError("netlist is empty; a SPICE title line is required")
        lines, notes, in_control = [], [], False
        for number, line in enumerate(original):
            directive = line.strip().lower().split()
            head = directive[0] if directive else ""
            # The first line is always the SPICE title, never a device/directive.
            if number and head == ".control":
                if in_control:
                    raise NetlistError("nested .control block")
                in_control = True
                if "Removed existing .control block(s)." not in notes:
                    notes.append("Removed existing .control block(s).")
            elif number and head == ".endc":
                if not in_control:
                    raise NetlistError(".endc without .control")
                in_control = False
            elif not in_control:
                lines.append(line)
        if in_control:
            raise NetlistError("unterminated .control block")

        elements, scopes = {}, []
        for index, line in enumerate(lines[1:], start=1):
            tokens = list(re.finditer(r"\S+", line))
            if not tokens:
                continue
            name = tokens[0][0]
            if name.lower() == ".subckt":
                scopes.append(tokens[1][0] if len(tokens) > 1 else "?")
                continue
            if name.lower() == ".ends":
                if scopes:
                    scopes.pop()
                continue
            if name[0].upper() not in "RCL":
                continue
            if scopes:
                notes.append(f"Skipped subcircuit element {'/'.join(scopes)}/{name}: subcircuits are not edited.")
                continue
            key = name.upper()
            if key in elements:
                raise NetlistError(f"duplicate element name: {name}")
            reason, value, span = None, None, None
            nodes = tuple(t[0] for t in tokens[1:3])
            if len(tokens) < 4:
                reason = "not a two-terminal passive with a plain numeric value"
            else:
                suffix = line[tokens[3].end():].strip()
                if suffix and not suffix.startswith(("$", ";")):
                    reason = "extra device parameters or model syntax"
                elif index + 1 < len(lines) and lines[index + 1].lstrip().startswith("+"):
                    reason = "device has continuation lines"
                else:
                    try:
                        value = parse_value(tokens[3][0])
                        span = tokens[3].span()
                    except ValueError:
                        reason = f"unsupported value {tokens[3][0]!r}"
            elements[key] = Element(name, key[0], nodes, index, value, span, reason)
        return cls(path.resolve(), lines, elements, notes)

    def render(self, changes: dict[str, float] | None = None,
               replacement: tuple[str, str, float] | None = None) -> str:
        lines = self.lines.copy()
        for key, value in (changes or {}).items():
            element = self.elements[key.upper()]
            if element.value_span is None:
                raise NetlistError(f"cannot edit {element.name}: {element.reason}")
            start, end = element.value_span
            line = lines[element.line]
            lines[element.line] = line[:start] + format_value(value) + line[end:]
        if replacement:
            key, new_name, value = replacement
            element = self.elements[key.upper()]
            if element.value is None:
                raise NetlistError(f"cannot replace {element.name}: {element.reason}")
            lines[element.line] = f"{new_name} {' '.join(element.nodes)} {format_value(value)}\n"
        return "".join(lines)

# Specification format

A YAML spec describes one netlist, one analysis, and one or more scalar measures.
Paths are relative to the spec file. Element names are case insensitive; YAML
field names are case sensitive. Duplicate keys and unknown fields are rejected.

```yaml
name: divider_5v_to_3v3
netlist: divider.cir
analysis: op
tran: null
ac: null
tolerances:
  R: 0.05
  C: 0.10
  L: 0.10
  overrides: {R2: 0.01}
measures:
  vout:
    expr: "v(out)"
    min: 3.0
    max: 3.4
fault_targets: auto
```

## Analyses and measures

`analysis` is required: `op`, `ac`, or `tran`. The unrelated `ac`/`tran` settings
must be omitted or null. All settings in the chosen analysis are required.

- `op`: each measure has an `expr`, such as `v(out)` or `i(V1)`. It must evaluate
  to one real scalar, printed by ngspice.
- `ac`: `ac: {points_per_decade: 200, start: 10, stop: 100k}` requests a logarithmic
  decade sweep. The point count is a positive integer; start and stop are
  positive, with start less than stop.
- `tran`: `tran: {step: 1u, stop: 5m}` requests a transient analysis. Both numbers
  are positive; step must not exceed stop. No initial-condition override is added.

For AC and transient, use ngspice control-command measurement syntax **without**
the leading `meas` or `.meas`. The analysis and measure name must match the spec:

```yaml
measures:
  fc:
    meas: "ac fc WHEN vdb(out)=-3.0103"
    min: 900
    max: 1100
```

```yaml
measures:
  final:
    meas: "tran final FIND v(out) AT=5m"
    min: 0.99
```

Measure names start with a letter and contain only letters, digits, and
underscores. Exactly one of `expr` and `meas` is required. Expressions must be
nonempty single lines without semicolons. Measurements execute in YAML order,
so a later ngspice measurement can reference a preceding one.

`min` and `max` are optional, inclusive, finite limits in the measure's units.
A measure with neither limit is reported without being judged. A missing or
non-finite measure is still an error. A specification with no judged measures
has no electrical acceptance constraints; its report explicitly says so.

## Numeric values and supported devices

Numeric literals support signs, decimal points, scientific notation, and the
case-insensitive SPICE suffixes `f p n u m k meg g t mil`. `1M` means 0.001;
`1MEG` means 1,000,000; `1mil` means 25.4e-6. Like ngspice, the parser reads a
number, consumes an optional scale factor (`meg` and `mil` before single-letter
scales), then ignores any remaining ASCII letters. Thus `10Ohm` is 10,
`2kohm` is 2000, `100nF` is 1e-7, and `4.7uH` is 4.7e-6. Unit letters do not
need to match the element kind; ngspice does not dimension-check them.

**The `1F` trap:** `F` is the femto scale factor, so `1F` means **1e-15**, not
one farad. `1mF` is 1e-3 because `m` supplies the scale and the remaining `F`
is ignored. Use a bare `1` for a one-farad capacitor. Expressions (`{param}`),
non-ASCII suffixes (such as `kΩ`), punctuation, and digits after suffix letters
(such as `100nF2`) are rejected.

Only top-level, two-terminal R/C/L lines with a plain numeric value are editable.
Optional trailing `$` or `;` comments are preserved. A device with extra model
syntax, extra parameters, or a continuation line is left unchanged. Unknown
lines, sources, models, subcircuit definitions, instances, and included files
are passed to ngspice unchanged. Their internal devices are not expanded or
modified. A standard SPICE title line is required as the first line.

Existing `.control` blocks are removed and reported in `notes`. The verifier
inserts its own analysis and measurement commands before the final `.end`.
The working directory is the netlist's directory, so relative includes resolve
from there. Local `.spiceinit` files are disabled with ngspice `-n`.

## Tolerances and fault targets

Only `R`, `C`, `L`, and `overrides` are allowed under `tolerances`. Omitted
prefixes default to zero tolerance. Fractions must satisfy `0 <= t < 1`;
this prevents a tolerance from changing a positive component through zero.
Overrides win, including an explicit zero override. Unknown element overrides
are errors. Sources and semiconductor model parameters are outside this scope.

`fault_targets` defaults to `auto`: all supported top-level R/C/L elements.
A list selects named top-level passives; `[]` disables all targets. An unknown
name or a duplicate name is an error. Unsupported selected values, such as
`{param}`, are skipped with a note. Subcircuit passive names are listed in notes;
they cannot be selected by a top-level override or target.

Every verification report includes `tolerance_coverage`:

- `eligible`: number of top-level R/C/L elements selected for a positive
  tolerance by kind or override, including unsupported values/model syntax.
  Overrides are applied first; a zero override intentionally opts an element out.
- `toleranced`: number of those elements actually varied in the analyses.
- `skipped`: names of eligible elements that could not be edited, sorted by
  case-insensitive element name. Their reasons remain in `notes`.

`partial` is true exactly when this skipped list is nonempty. It qualifies the
existing verdict without changing its word or exit code. For example, a PASS
with one editable and two unsupported eligible elements is printed as:

```text
PASS (partial: 1/3 elements toleranced): example
```

Markdown places a bold coverage and skipped-name line immediately below the
verdict. Complete examples have `partial: false`. With no requested positive
tolerances, both counts are zero and the skipped list is empty.

This coverage is specifically about requested top-level passive tolerances.
Subcircuits and included-file internals remain outside its denominator, with
subcircuit skips still documented in notes. Fault-only skips do not set this
flag. Corner-limit skips are reported separately. `partial: false` is not a
claim that every possible circuit parameter or analysis has been covered.

## CLI and report contract

```text
python -m netlist_stress verify spec.yaml
  [--no-faults] [--mc N] [--seed S] [--dist uniform|gauss]
  [--json out.json] [--md out.md]
```

Defaults: 200 MC samples, seed 0, uniform distribution, faults enabled. `--mc 0`
disables sampling. Seeds are integers; sample counts are nonnegative integers.
Output directories are created if necessary. File reports are optional; stdout
always contains the verdict and simulator version when available.

JSON has a schema version, tool and ngspice versions, analysis/configuration,
per-measure values and statistics, analysis error counts, notes, and a fault
matrix. Bounds and values use base units. Corner combinations contain actual
element values, not multiplier signs. MC standard deviation is the population
standard deviation of successful runs. Invalid runs do not enter statistics;
error counts make that exclusion explicit. Any tolerance-analysis error yields
`ERROR`. When corner or MC runs error, the CLI verdict line also gives both
error counts and the first sweep error; full diagnostics remain on stderr and
in file reports. This does not change verdict precedence. A setup failure
writes a smaller `ERROR` report with a diagnostic and
an explicit unavailable version if ngspice could not be queried.

JSON keys are sorted, numeric floats have six significant digits, UTF-8 files
use LF line endings, and no timestamp is added. The simulations and limit
comparisons use full precision before report rounding. A value displayed right
on a limit can therefore still be outside that limit at full precision.

Exit codes: **0** PASS, **1** FRAGILE or FAIL, **2** ERROR (including validation,
missing ngspice, output-writing failure, timeout, or missing measurements).

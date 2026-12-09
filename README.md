# netlist-stress

Verify SPICE netlists under component tolerances and injected faults, with
reproducible simulations and explicit specification coverage.

A circuit can pass at nominal values and fail with real tolerance-rated parts.
`netlist-stress` reports **FRAGILE** when nominal passes but a tested tolerance
corner or Monte Carlo sample fails. It runs ngspice directly, with no PySpice.
This first core contains the verifier and two original examples; circuit
generation and dataset construction are separate future work.

## Install

Python 3.10+ and an ngspice executable on PATH are required. The only runtime
Python dependency is PyYAML.

Linux / WSL (Ubuntu or Debian):

```sh
sudo apt-get update
sudo apt-get install ngspice
python -m pip install -e '.[dev]'
ngspice --version
```

macOS:

```sh
brew install ngspice
python -m pip install -e '.[dev]'
ngspice --version
```

Windows: download and extract the console binary from the
[official ngspice downloads](https://ngspice.sourceforge.io/download.html), then
add its `bin` directory to PATH. Official Windows packages call the console
binary `ngspice_con.exe`; the verifier recognizes this name and prefers it to
the GUI executable. Alternatively use the Linux commands in WSL.

```powershell
# Replace this example path with the directory containing ngspice_con.exe.
$env:PATH = "C:\Spice64\bin;" + $env:PATH
python -m pip install -e ".[dev]"
ngspice_con --version
```

Omit `[dev]` to install without pytest. A missing ngspice executable produces a
clear ERROR and exit code 2.

## Run the divider

```sh
python -m netlist_stress verify examples/divider/spec.yaml \
  --json reports/divider.json --md reports/divider.md
```

The example is a 5 V source with R1=10 kohm, R2=20 kohm, both +/-5%, and a
3.0-3.4 V output window. **Exit code 1 is expected** for this FRAGILE example.

The following is actual report output, measured locally with ngspice-41,
200 uniform Monte Carlo samples and seed 0. The full simulator version/build,
fault values and diagnostics are in the checked-in
[JSON](examples/divider/report.json) and [Markdown](examples/divider/report.md).

**Verdict: FRAGILE**

| Measure | Limits | Nominal | Corner min | Corner max | MC min | MC max | MC mean | MC std | MC failures |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| vout | 3 … 3.4 | 3.33333 | 3.22034 | 3.44262 | 3.23525 | 3.43006 | 3.33033 | 0.0434544 | 13 |

Minimum corner: R1=10.5 kohm, R2=19 kohm. Maximum corner: R1=9.5 kohm,
R2=21 kohm. Nominal passes; the maximum corner exceeds 3.4 V.

**Fault coverage: 6/8 = 75%.**

| Element | open | short | drift_up | drift_down |
| --- | --- | --- | --- | --- |
| R1 | detected | detected | undetected | detected |
| R2 | detected | detected | detected | undetected |

R1 drift_up gives 3.125 V and R2 drift_down gives 3.07692 V: both remain within
the specification. These undetected faults mean the specification is blind to
those faults; they are not bugs in the tool.

Changing the output window to 3.0-3.5 V yields PASS; changing it to 3.4-3.6 V
yields FAIL. The tests assert all three verdicts against the real simulator.

## RC example and options

```sh
python -m netlist_stress verify examples/rc_lowpass/spec.yaml \
  --json reports/rc_lowpass.json --md reports/rc_lowpass.md
python -m netlist_stress verify examples/divider/spec.yaml \
  --mc 500 --seed 7 --dist gauss --no-faults
```

The [RC report](examples/rc_lowpass/report.md) measures a nominal cutoff of
994.718 Hz. Its 900-1100 Hz window deliberately rejects tolerance corners with
R +/-5% and C +/-10%, giving FRAGILE. Missing fault measurements are labeled
`error` and count as detected; the report preserves the reason.

Defaults: 200 MC samples, seed 0, uniform tolerances, all supported passive fault
targets. `--mc 0` disables sampling and `--no-faults` disables fault injection.
Corners enumerate every endpoint combination up to ten toleranced elements;
above ten, they are explicitly skipped while MC still runs. Each ngspice call
has a 30-second timeout. Unbounded measures are reported without being judged.
Numeric device values accept ngspice unit letters, such as `10kOhm`, `100nF`,
and `4.7uH`; `1F` still means femto (1e-15).

When eligible top-level elements cannot be edited (for example `{param}`
values), JSON records `tolerance_coverage` and `partial: true`. The CLI shows
how many eligible elements were toleranced, and Markdown highlights the skipped
names under the verdict. Verdict words and exit codes stay unchanged. The two
complete examples above have `partial: false` and unchanged measurement output.
For corner/MC errors, the CLI line includes error counts and the first error.

| Exit | Verdict | Meaning |
| --- | --- | --- |
| 0 | PASS | All performed nominal and tolerance runs satisfy the limits |
| 1 | FRAGILE | Nominal passes; at least one tolerance run fails |
| 1 | FAIL | Nominal fails |
| 2 | ERROR | Invalid spec, simulation error, timeout, or missing measure |

With zero MC failures, the report gives the approximate 95% upper failure-rate
bound `3/N`, rather than claiming the circuit never fails. See
[SPEC](docs/SPEC.md) for the complete format and [METHOD](docs/METHOD.md) for
sampling assumptions, verdict precedence, fault definitions, and limitations.

## How this differs

[kicad-happy](https://github.com/aklofas/kicad-happy) is a design-review toolkit
for KiCad projects. `netlist-stress` focuses on judging standalone SPICE
netlists against explicit electrical limits, without requiring KiCad. Fixed
random seeds and stable JSON make repeated verification comparable; fault
coverage shows which injected faults the specification can see. These workflows
can complement one another. No comparative performance claim is made here.

## Development and CI

```sh
python -m pip install -e '.[dev]'
pytest
```

Integration tests use a real ngspice process. If ngspice is absent, pytest
explicitly skips those tests; set `NETLIST_STRESS_REQUIRE_NGSPICE=1` to make that
a failure. GitHub Actions sets this variable, installs ngspice, prints its
version, tests Python 3.10 and 3.13, verifies both examples, checks their expected
FRAGILE verdicts and the divider's 75% coverage, and uploads both report formats.

JSON determinism is tested with two separate CLI invocations and a byte-for-byte
comparison. Other tests cover SPICE suffixes (including `M` versus `MEG`),
validation, mutation formulas, all known divider faults, RC cutoff, transient
measurements, relative includes, parameter/subcircuit skips, and error handling.

## License

Code, tests, workflow and documentation: [Apache-2.0](LICENSE).
Example netlists/specifications and recorded report data:
[CC BY 4.0](LICENSE-DATA), attributed to netlist-stress contributors.
See [NOTICE](NOTICE). No third-party netlists or simulator binaries are included.

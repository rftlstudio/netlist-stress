# Verification method and limits

This verifier judges a supplied electrical specification. It does not generate
circuits or prove that the specification captures the designer's intent.

## Nominal and corners

The nominal netlist runs once. For each editable element with nonzero tolerance,
the corner analysis chooses its minimum or maximum value independently and runs
all `2^N` combinations. At `N = 0`, the single empty combination is nominal.
At `N <= 10`, all corners run; above ten elements they are skipped with a note.
The limit bounds the corner sweep at 1,024 runs; MC still runs after a skip.
A PASS with skipped corners only describes the analyses actually performed.
Uneditable eligible top-level elements also qualify the verdict: reports record
`tolerance_coverage` and set `partial: true` when any such element is skipped.
The CLI and Markdown make that limited coverage explicit. Eligibility uses the
requested positive tolerance after overrides; intentionally zero-tolerance
parts and subcircuit internals are outside this count. See [SPEC](SPEC.md).

For a monotonic divider, endpoint corners bound the output. For a non-monotonic
circuit, a worst case can occur inside the tolerance box; corner analysis can
miss it. Neither finite corners nor finite random samples prove robustness for
an arbitrary nonlinear circuit. Each measure records its extrema and the first
corner combination attaining each (stable lexical element order, low before
high, for deterministic ties).

## Monte Carlo

The default is 200 independent samples drawn in Python with a local
`random.Random(seed)` generator, seed 0. Elements are visited in lexical order.
Each value is multiplied by `1 + offset`. Uniform offsets cover the stated
`[-tolerance, +tolerance]` range. Uniform is the more pessimistic default for
parts with only a stated tolerance: compared with a centered Gaussian of the
same three-sigma width, it puts more samples near the tolerance limits. This
is a distribution assumption, not a universal guarantee for every circuit or
manufacturing process. Element variations are assumed independent.

`--dist gauss` draws a zero-mean Gaussian with sigma equal to tolerance/3, then
clips it to the tolerance range. Clipping is not rejection sampling: probability
outside the interval becomes probability at its endpoints. No temperature,
correlation, aging distribution, or semiconductor model spread is modeled.

Each measure has MC min/max/mean/population standard deviation and a count of
out-of-limit samples. The overall count counts each failing run once, even if
several measures fail. Errored runs are counted separately and excluded from
statistics. Zero samples produces null statistics and no probability bound.

For `N` successful samples and **zero observed failures**, the report states the
approximate 95% upper failure-rate bound `3/N`, capped at 1 for small N. At the
default 200 samples this is 1.5%. This rule of three follows the independent
Bernoulli-trial approximation `(1-p)^N ~= exp(-Np)`. It is not an assertion that
the circuit never fails; it is conditional on the specified sampling model and
limits. No bound is emitted when there is a failed or errored sample. A corner
failure can coexist with zero MC failures.

## Verdict and failures

| Verdict | Condition |
| --- | --- |
| ERROR | Any nominal, corner, or MC run errors, fails to converge, or lacks a finite scalar measure |
| FAIL | Nominal violates any judged limit |
| FRAGILE | Nominal passes, but a performed corner or MC run violates a limit |
| PASS | Every performed nominal, corner, and MC run satisfies every judged limit |

ERROR takes precedence over FAIL and FRAGILE. Bounds are inclusive. Comparisons
use full simulator output precision with no added acceptance epsilon. The
known-answer tests use relative tolerance `1e-3`; the RC nominal additionally
has the requested 0.5% check. These test tolerances do not widen user limits.
Each invocation has a 30-second timeout. The full `ngspice --version` output is
recorded, including build information; `-n` suppresses local initialization,
`LC_ALL=C` stabilizes numeric locale, and `OMP_NUM_THREADS=1` limits threading.

## Specification fault coverage

Each target receives one fault at a time, with all other elements at nominal.
Faults are fixed stress probes, not random failures or physical failure-rate
estimates. The finite replacements approximate opens and shorts while avoiding
infinite/zero numerical values:

| Fault | Resistor | Capacitor | Inductor |
| --- | --- | --- | --- |
| open | 1e12 ohm | 1e-18 F | Replace with a 1e12 ohm resistor |
| short | 1e-3 ohm | Replace with a 1e-3 ohm resistor | Replace with a 1e-3 ohm resistor |
| drift_up | value x 1.2 | value x 1.2 | value x 1.2 |
| drift_down | value x 0.8 | value x 0.8 | value x 0.8 |

Drift probes are fixed +/-20%, independent of the selected manufacturing
tolerances. Replacement resistors retain the same nodes and receive unique
names. These approximations can behave differently from ideal faults in extreme
impedance ranges; their values are part of the method, not physical constants.

A fault is detected if any judged measure violates a limit **or** the simulation
errors. The matrix distinguishes `detected`, `undetected`, and `error`, stores
the measured values, failed measure names, and error diagnostics. Coverage is
`100 * (detected + error) / total`, with each injected fault counted once.
When there are no supported targets, coverage is null, not 0% or 100%.
Fault-run errors do not change the tolerance verdict.

An undetected fault means the **specification is blind to that fault**; it is
not a bug in the verifier. Coverage measures these probes against these limits.
It is not a circuit reliability score, a fault probability, an exhaustive
physical fault model, or a substitute for design review. High coverage can also
result from overly narrow limits; read it alongside the nominal verdict.

## Reproducibility

For the same inputs, seed, Python runtime, and ngspice build, the JSON report is
byte identical. No timestamps, runtimes, or random temporary paths are stored.
Six significant digits and sorted keys control numeric spelling and key order.
Build/version differences and simulator numerical behavior can change results;
recording the full version makes this visible. Cross-version Python random
implementation changes and platform floating-point differences are outside the
byte-identity guarantee. README results are measured examples, not performance
claims. The tests compare two separate CLI invocations byte for byte.

## Known examples

The divider uses 5 V, 10 kohm and 20 kohm, each +/-5%. Its output is
`5 * R2 / (R1 + R2)`. The window 3.0-3.4 V admits nominal but excludes the maximum
corner. Widening it to 3.0-3.5 V gives PASS; 3.4-3.6 V gives FAIL.

For the RC low-pass, `fc = 1 / (2*pi*R*C)`. R=1.6 kohm and C=100 nF give about
994.7 Hz. R +/-5% and C +/-10% give endpoint values about 861-1163 Hz, outside
the example's 900-1100 Hz window. The AC sweep uses 200 points/decade from 10 Hz
to 100 kHz to keep interpolation error small at the -3.0103 dB crossing.

Generator/data construction, external LLM scoring, KiCad import, transistor
model tolerances, temperature sweeps, other simulators, and a web UI are out of
scope for this core.

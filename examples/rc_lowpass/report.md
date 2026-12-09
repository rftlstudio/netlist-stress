# rc_lowpass_cutoff

**Verdict: FRAGILE**

## ngspice version

```text
******
** ngspice-41 : Circuit level simulation program
** The U. C. Berkeley CAD Group
** Copyright 1985-1994, Regents of the University of California.
** Copyright 2001-2023, The ngspice team.
** Please get your ngspice manual from https://ngspice.sourceforge.io/docs.html
** Please file your bug-reports at https://ngspice.sourceforge.io/bugrep.html
** Creation Date: Mar 25 2024   19:11:16
******
```

Analysis: ac; Monte Carlo: 200 samples; seed: 0; distribution: uniform.

## Measurements

| Measure | Limits | Nominal | Corner min | Corner max | MC min | MC max | MC mean | MC std | MC failures |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| fc | 900 … 1100 | 994.718 | 861.228 | 1163.41 | 868.686 | 1153.69 | 993.646 | 66.8489 | 33 |

Corner combinations (actual element values in base units):

- fc min: C1=1.1e-07, R1=1680
- fc max: C1=9e-08, R1=1520

Corners: 4 runs, 2 failures, 0 errors; skipped: False.
Monte Carlo: 33 failing runs, 0 errors.

## Specification fault coverage

Coverage: 8/8 = 100% (errors count as detected).

| Element | open | short | drift_up | drift_down |
| --- | --- | --- | --- | --- |
| C1 | error | error | detected | detected |
| R1 | error | error | detected | detected |

Fault details:

- C1 open: error; no values; Error: measure  fc  when(WHEN) : out of interval; missing measure: fc
- C1 short: error; no values; Error: measure  fc  when(WHEN) : out of interval; missing measure: fc
- C1 drift_up: detected; fc=828.932; fc
- C1 drift_down: detected; fc=1243.4; fc
- R1 open: error; no values; Error: measure  fc  when(WHEN) : out of interval; missing measure: fc
- R1 short: error; no values; Error: measure  fc  when(WHEN) : out of interval; missing measure: fc
- R1 drift_up: detected; fc=828.932; fc
- R1 drift_down: detected; fc=1243.4; fc

## Notes

- Fault simulation errors count as detected and are labeled error, with diagnostics; they do not change the tolerance verdict.

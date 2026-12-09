# divider_5v_to_3v3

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

Analysis: op; Monte Carlo: 200 samples; seed: 0; distribution: uniform.

## Measurements

| Measure | Limits | Nominal | Corner min | Corner max | MC min | MC max | MC mean | MC std | MC failures |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| vout | 3 … 3.4 | 3.33333 | 3.22034 | 3.44262 | 3.23525 | 3.43006 | 3.33033 | 0.0434544 | 13 |

Corner combinations (actual element values in base units):

- vout min: R1=10500, R2=19000
- vout max: R1=9500, R2=21000

Corners: 4 runs, 1 failures, 0 errors; skipped: False.
Monte Carlo: 13 failing runs, 0 errors.

## Specification fault coverage

Coverage: 6/8 = 75% (errors count as detected).

| Element | open | short | drift_up | drift_down |
| --- | --- | --- | --- | --- |
| R1 | detected | detected | undetected | detected |
| R2 | detected | detected | detected | undetected |

Fault details:

- R1 open: detected; vout=1e-07; vout
- R1 short: detected; vout=5; vout
- R1 drift_up: undetected; vout=3.125; no limit violated
- R1 drift_down: detected; vout=3.57143; vout
- R2 open: detected; vout=5; vout
- R2 short: detected; vout=5e-07; vout
- R2 drift_up: detected; vout=3.52941; vout
- R2 drift_down: undetected; vout=3.07692; no limit violated

## Notes

- Undetected faults mean the specification is blind to those faults; they are not a bug in this tool.

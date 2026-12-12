# Which term dominates a peak force?

Use one stable CSV with externally supplied, signed Cartesian components
in the same units, atom order by ID, frame and coordinate basis. Verify the
identity of the frame, potential, constraints and bias history independently.
A log, energy column or list of norms cannot supply this decomposition.

```sh
mdoctor forces frame.csv --total net --terms bare bias wall --unit eV/angstrom --tolerance 1e-5 --replace wall trial
```

A minimal synthetic `frame.csv` for that command follows.

```csv
id,net_x,net_y,net_z,bare_x,bare_y,bare_z,bias_x,bias_y,bias_z,wall_x,wall_y,wall_z,trial_x,trial_y,trial_z
10,6,8,0,1,0,0,-1,0,0,6,8,0,3,4,0
11,0,6,0,0,6,0,0,0,0,0,0,0,0,0,0
```

The total reaches 10 at atom 10. The wall has norm 10 there. The first
two vectors cancel. Substituting the trial vector leaves a peak of 6 at
atom 11. Always compare the peak atom with the global maxima of individual
terms, which may occur on different atoms.

The reader accepts up to one million unique positive integer IDs and
2–32 distinct terms. Each selected prefix needs `_x`, `_y` and `_z`.
Set the absolute tolerance for this calculation's precision and rounding.
If any component residual exceeds it, attribution and the alternative peak
are withheld. Closure cannot reveal cancelling errors or double counting.
A substitution assumes every other term is unchanged at this geometry.
No engine runs, unit conversion, cause assignment or prediction of the next
step follows. Cross-check against independent single-point results if available.

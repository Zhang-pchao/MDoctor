# MDoctor

[![Tests](https://github.com/Zhang-pchao/MDoctor/actions/workflows/tests.yml/badge.svg?branch=main)](https://github.com/Zhang-pchao/MDoctor/actions/workflows/tests.yml)
[![Release](https://img.shields.io/github/v/release/Zhang-pchao/MDoctor)](https://github.com/Zhang-pchao/MDoctor/releases/latest)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)

**Read-only diagnostics for molecular dynamics and enhanced sampling.**
Find why a run stopped, check whether a growing file is advancing and test
whether apparent state returns survive a change in collective variable (CV)
or minimum residence time.

MDoctor reads local text files. The core needs Python 3.11+ and the standard
library. It runs offline without a GPU, simulation engine or AI service.

## Install and try

In a Python environment of your choice, install the
[release wheel](https://github.com/Zhang-pchao/MDoctor/releases/latest) and run two synthetic examples.

```sh
python -m pip install https://github.com/Zhang-pchao/MDoctor/releases/download/v0.8.1/mdoctor-0.8.1-py3-none-any.whl
mdoctor demo
mdoctor assess --example
```

The demo deliberately reports conflicting records at the same time.
The second example shows how a change in the state boundary removes a return.

## Inspect your run

```sh
mdoctor diagnose RUN
mdoctor diagnose RUN --table COLVAR --format html > diagnosis.html
```

Replace `RUN` with your directory. Save reports outside it. If several
tables are present, select the one you intend to inspect.

| Question | Command |
|---|---|
| [What will the inputs record?](docs/start.md) | `mdoctor start RUN` |
| [Did the simulation stop early?](docs/diagnose.md) | `mdoctor diagnose RUN/log.lammps` |
| [Is the output advancing?](docs/watch.md) | `mdoctor watch RUN/COLVAR --field q --interval 1 --count 2 --every 5` |
| [Do two CVs agree on a window?](docs/joint.md) | `mdoctor joint RUN/COLVAR a.json b.json --rows 1000` |
| [Do bias terms and OPES deposits agree?](docs/bias.md) | `mdoctor bias plan.json RUN/COLVAR --kernels RUN/KERNELS` |
| [Which files need review after a run?](docs/checks.md) | `mdoctor check RUN` |

Use your field name and saved interval in the table's own units. A clean
file check cannot establish physical stability or free-energy convergence.

[User guide](docs/README.md) · [Python extensions](docs/extensions.md) ·
[Optional Agent Skill and MCP](docs/integration.md) · [MIT license](LICENSE)

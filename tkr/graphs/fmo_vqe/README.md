# FMO-VQE workflow graphs

The full example 3 composes parallel fragment solves and FMO2 reduction. See
[the full workflow](#full-fmo2-workflow-example-3) for its run command and interfaces.

## Single-fragment optimizer

`optimize_ansatz_qk()` takes `PairUCCData`, an explicit ansatz parameter guess,
and `OptimizerSettings` as runtime inputs. It initializes state once and runs
nested amplitude, orbital, and macro loops. Fragment discovery and FMO energy
aggregation belong to the calling workflow.

Compose it into a graph with `wf.eval()`:

```python
from fmo_puccd_worker import (
    default_optimizer_settings,
    initial_guess,
    pucc_from_fcidump_filepath,
)
from fmo_vqe.vqe_graph import OptimizeAnsatzInputs, optimize_ansatz_qk

# wf.inputs.fcidump is a TKR[str]; alternatively pass existing fragment data.
data = wf.task(pucc_from_fcidump_filepath(wf.inputs.fcidump))
params = wf.task(initial_guess(data))
settings = wf.task(default_optimizer_settings())
result = wf.eval(optimize_ansatz_qk(), OptimizeAnsatzInputs(data, params, settings))
# Feed result.energy, result.state, and convergence flags into the parent outputs.
```

Callers can instead supply their own parameter and settings ports. Settings are
one struct with these fields; the default helper supplies all fields:

| Field | Default |
| --- | --- |
| `maxiter_macro` | 20 |
| `maxiter_amps` | 1000 |
| `maxiter_orbs` | 1000 |
| `thresh_macro` | 1e-7 |
| `thresh_amps` | 1e-5 |
| `thresh_orbs` | 1e-10 |
| `amplitude_chunk_size` | 20 |
| `orbital_chunk_size` | 20 |
| `alpha` | 0.01 |
| `diag` | false |

Outputs are `state`, `energy`, `macro_iterations`, `converged`,
`amplitude_converged`, and `orbital_converged`. The inner flags describe the
last macro pass. Macro convergence means the absolute energy change is below
`thresh_macro`; it does not require either inner flag. Reaching a budget alone
does not imply convergence, and convergence is checked on the final allowed pass.

Amplitude budgets count objective evaluations, excluding replay and the extra
measurement that synchronizes the selected optimum's state. Each chunk replays
COBYLA from the same starting parameters; history is reset when orbitals change.
The first chunk needs at least `number_of_parameters + 2` evaluations, even if
its requested chunk size is smaller. The total amplitude budget must accommodate
that minimum. Orbital budgets count actual rotations; an already-converged
orbital state consumes zero updates. All energies include the fragment's nuclear
constant and use its current integrals. Worker errors propagate to the runtime.

`simple_vqe()` remains the MP2-initialized, single-pass convenience graph used
by examples 1 and 2. Its amplitude tolerance now follows the reference macro
optimizer's default of `1e-5`.

Install workers and regenerate their APIs after signature changes:

```sh
uv sync --group workers
just stubs
```

Run regression tests with the worker dependencies installed:

```sh
OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 \
  .venv/bin/python -m unittest discover -s tests -v
```

Tests include an isolated runtime using temporary assets and history. Optional
monomer/dimer comparisons require a separate `chemistry_he` checkout:

```sh
OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 \
  CHEMISTRY_HE_REFERENCE=../chemistry_he \
  .venv/bin/python -m unittest discover -s tests -p test_fragment_reference.py -v
```

The comparisons use bounded budgets (two macro passes, 23 amplitude evaluations,
two orbital rotations, diagonal Hessian) and an energy tolerance of `1e-7`
Hartree. They remeasure the reference amplitude optimum before orbital updates
so both solvers use moments corresponding to their selected parameters.

## Full FMO2 workflow (example 3)

Run the bundled four-monomer, six-dimer calculation from the project root:

```sh
uv sync --group workers
just run
# Equivalent command:
uv run --group workers tkr run -g fmo_vqe.examples:example_3 \
  -i examples/example_3_He4_input.json --profile local --timeout 86400 -o
```

The input contains `manifest` and the complete optimizer `settings` struct shown
above. The bundled input uses the reference defaults. These are full iteration
budgets; the optional tests below use smaller budgets to check numerical parity.

The graphs can also be evaluated separately from larger workflows:

| Graph | Inputs | Outputs |
| --- | --- | --- |
| `fragment_vqe()` | `fragment`, `settings` | `result` |
| `solve_fragments()` | `fragments`, `settings` | `fragment_results` |
| `fmo2_vqe()` | `fragments`, `settings` | `energy`, `fragment_results`, `all_converged` |
| `example_3()` | `manifest`, `settings` | Same as `fmo2_vqe()` |

For example, a parent graph with `fragments` and `settings` input ports can use:

```python
from fmo_vqe.fmo_graph import FMO2Inputs, fmo2_vqe

result = wf.eval(fmo2_vqe(), FMO2Inputs(wf.inputs.fragments, wf.inputs.settings))
```

`FragmentSpec` is a struct with `identifier`, `monomers`, and `filepath`:

```json
[
  {"identifier": "m1", "monomers": ["m1"], "filepath": "/shared/m1.FCIDUMP"},
  {"identifier": "m2", "monomers": ["m2"], "filepath": "/shared/m2.FCIDUMP"},
  {"identifier": "d1", "monomers": ["m1", "m2"], "filepath": "/shared/d1.FCIDUMP"}
]
```

Directly supplied relative paths follow the worker's working directory. The
manifest loader resolves its `directory` relative to the manifest file, then
resolves each entry's `file` within that directory. It produces absolute paths.
The bundled manifest therefore uses `"directory": "He4"`. Its
`reference_revision` field is informational.

Identifiers must be unique; monomers reference themselves and dimers reference
two distinct supplied monomers. Duplicate dimer pairs are rejected. A selected
subset of pairs is allowed. Connectivity is checked before fragment solves.

All fragments share settings and run in one map, allowing monomers and dimers
to execute independently. Each solve loads its FCIDUMP, generates an MP2 guess,
and evaluates `optimize_ansatz_qk()`. Returned records preserve descriptor order
and contain `identifier`, `monomers`, `energy`, `macro_iterations`, `converged`,
`amplitude_converged`, and `orbital_converged`. Optimizer states remain internal
to each solve; use `optimize_ansatz_qk()` directly when its full state is needed.

The reduction associates results by identifier and calculates:

```text
E_FMO2 = sum(E_monomer) + sum(E_dimer - E_monomer_a - E_monomer_b)
```

Fragment energies already contain nuclear contributions. `all_converged` means
every fragment met the macro energy criterion; inner convergence flags remain
available in each record. Nonconverged fragments contribute their final energies.
Worker failures propagate instead of yielding a partial total.

With `CHEMISTRY_HE_REFERENCE` set, the optional reference suite also runs the
complete He4 graph and compares all ten fragment energies and the FMO2 total
against the reference script's connectivity. Acceptance tolerances are `1e-7`
Hartree per fragment and `1e-6` Hartree for the total under the bounded settings
listed above. This comparison checks numerical parity under those settings,
not full-budget convergence.

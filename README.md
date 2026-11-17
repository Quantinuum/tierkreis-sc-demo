# Tierkreis Workflow Demo

This repository contains the openQSE demo examples implemented with the [Tierkreis](https://github.com/Quantinuum/tierkreis/) workflow manager.
The workflows are implemented as computational graphs, that can be run on [QFw-SLURM-Cluster](https://github.com/openQSE/QFw-SLURM-Cluster/).
For detailed instructions see the [instructions](https://github.com/openQSE/QFw-SLURM-Cluster/blob/main/docs/recipes/run-tierkreis-sqd.md)

## Overview

The project is follows a default Tierkreis project created with `tkr init project`.
1. Examples: Contains workflow inputs (`*_input.json`) and FCIDUMPs. For the fmo workflow they were generated with GAMESS.
2. Resource profiles: Profiles are the Tierkreis mechanism to choose on which hardware to run. *Local* runs on a laptop, while *qfw-slurm* is used for the cluster.
3. Src: Shared models and types. Tierkreis is typed to ensure correct construction of worklflow graphs. 
These classes are used to model inputs and outputs of tasks.
4. Tests: An end-to-end benchmark implementation.
5. Tkr: The main tierkreis logic  
   - Graphs: the implementation of the workflow graphs 
   - Qfw: a small wrapper script for the qfw-slurm adapter
   - Workers: Independent packages for bundled logic. In principle, they can be installed separteley, only the api definition is necessary to define the graphs.
   This mechanism makes it easier to deploy custom logic and separate it from workflows. See [docs](https://quantinuum.github.io/tierkreis/worker/index.html).

Typed implementations of the three examples in
[openQSE/chemistry_he](https://github.com/openQSE/chemistry_he), pinned to
`afcd8f7cda176114c4ce6db2cd9f92d79bc2d9a0`. Python builds the graphs and
implements the workers; orchestration runs in Rust.

A second workflow, [SQD with the SBD solver](#sqd-with-the-sbd-solver), ports
qcsc-prefect's closed-loop `riken_sqd_de` from Prefect to Tierkreis,
retaining its ffsim/Qiskit circuit path.

**For cluster setup, all run commands, Slurm/QPU flags and the QFw
execution path, see [CLUSTER.md](CLUSTER.md).**

## Examples

### FMO

This is a fully parallelizable VQE application.
Multiple parallel VQE omptimization rounds can be launched through a `map` node.
The workflow showcases the parallelization capabilities of Tierkreis.
The inputs are generated from an GAMESS FCIDUMP, which could be part of the workflow but isn't due to licenssing reasons.


| Upstream example | Project input | Computation |
| --- | --- | --- |
| [1: He from PySCF](https://github.com/openQSE/chemistry_he/blob/afcd8f7cda176114c4ce6db2cd9f92d79bc2d9a0/example_1_He.py) | [example_1_He_input.json](examples/example_1_He_input.json) | He atom, cc-pVDZ, RHF integrals, MP2 guess, amplitude optimization, then orbital optimization |
| [2: He2 from FCIDUMP](https://github.com/openQSE/chemistry_he/blob/afcd8f7cda176114c4ce6db2cd9f92d79bc2d9a0/example_2_He2_from_FCIDUMP.py) | [example_2_He2_input.json](examples/example_2_He2_input.json) | One supplied dimer FCIDUMP, alternating amplitude/orbital optimization |
| [3: He4 FMO-VQE](https://github.com/openQSE/chemistry_he/blob/afcd8f7cda176114c4ce6db2cd9f92d79bc2d9a0/example_3_He4_FMO_VQE.py) | [example_3_He4_input.json](examples/example_3_He4_input.json) | Four monomers and six dimers, independent solves, FMO2 reduction |

| Worker | Local executor | Cluster context / executor |
| --- | --- | --- |
| [Control](tkr/workers/fmo_control_worker/README.md): manifest loading, optimizer feedback, convergence, FMO2 | `subprocess` | `control` / `subprocess` |
| [Chemistry](tkr/workers/fmo_chemistry_worker/README.md): PySCF, FCIDUMP, contraction, derivatives, rotations | `subprocess` | `chemistry` / `slurm` |
| [Quantum](tkr/workers/fmo_quantum_worker/README.md): circuit/job preparation | `subprocess` | `control` / `subprocess` |
| Quantum: measurements | `subprocess` | `quantum` / `slurm` |


### SQD

This workflow adapts a simple SQD implementation.
It showcases the use of HPC resources and the use of a C++ native binary inside the workflow by eposing its API.

[tkr/graphs/sqd.py](tkr/graphs/sqd.py) ports qcsc-prefect's
[`sqd`](https://github.com/qiskit-community/qcsc-prefect/blob/bf820ee7ed866ae5e867e48c5996076f6248b939/algorithms/sbd/sbd/main.py#L117)
([QFw-Slurm tutorial](https://github.com/qiskit-community/qcsc-prefect/blob/bf820ee7ed866ae5e867e48c5996076f6248b939/docs/tutorials/run_sbd_closed_loop_workflow_qfw-slurm.md)).



| Worker | Context | Local | qfw-slurm |
| --- | --- | --- | --- |
| [SQD control](tkr/workers/sqd_control_worker/README.md): PySCF, DE, recovery, subspace | `control` | subprocess | subprocess |
| [SQD quantum](tkr/workers/sqd_quantum_worker/README.md): LUCJ via ffsim/Qiskit; Aer or QFw | `sqd_quantum` | subprocess | Slurm + QFw |
| [SBD](tkr/workers/sqd_sbd_worker/README.md): native MPI worker with a TypeSpec graph API | `sbd` | subprocess | Slurm, `srun` |

##  Setup and execution

To set up the project 
```sh
git clone ...
uv sync
```

Currently running is only supported on the qfw cluster

To run from the project root
```sh
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1
uv run tkr run -g tkr.graphs.he:workflow -i examples/example_1_He_input.json --profile qfw-slurm  --timeout 86400 -o
uv run tkr run -g tkr.graphs.he2:workflow -i examples/example_2_He2_input.json --profile qfw-slurm  --timeout 86400 -o
uv run tkr run -g tkr.graphs.he4:workflow -i examples/example_3_He4_input.json --profile qfw-slurm  --timeout 86400 -o
uv run tkr run -g tkr.graphs.sqd:workflow -i examples/sqd_he2_input.json --profile qfw-slurm --timeout 86400 -o
```

The runs are configured in `runtime.toml` and uses the local `.runtime` directory to store the workflow states.
Clearing `.runtime` resets history; the next workflow run recreates it.
Stop workflows and the viewer before clearing runtime state. Unfinished runs
in a retained database may resume when the runtime starts.
Task assets and logs persist in `.runtime`.
Use `-o` to print outputs. Single-system outputs contain the final state;
example 3 outputs the FMO2
result with fragment energies and convergence diagnostics.

## Visualizer 

To use the interactive visualizer run
```sh
uv run tkr serve
# Optional: --port 3001
```
and open <http://localhost:3000>. 

## Configuration

[runtime.toml](runtime.toml) registers each executor once.
Resource Profiles configure execution contexts.
The [local profile](resource_profiles/local) maps all three
to subprocess, while [qfw-slurm](resource_profiles/qfw-slurm) maps chemistry
and measurements to Slurm. 
`--profile qfw-slurm`
To change the compilation setting for the SQD workflow change the [sqd_he_input.json](examples/sqd_he2_input.json)
```json
    "compilation": "qfw",
```
To
```json
    "compilation": "mqt",
```

To change from NWQSim to another **QFw-supported provider**, edit
[qfw-slurm/quantum.toml](resource_profiles/qfw-slurm/quantum.toml):

```toml
[extra_scheduler_args]
"--qpu" = "SITE-PROVIDER"
"--max-qubits" = "10"
"--max-depth" = "1000"
"--max-shots" = "4096"
```

Change the existing entries, not add a second table. Slurm/QFw reserves the
selected resource and SPANK supplies `QFW_RESERVATIONS` to the worker.
`QFwBackend()` binds the sole reserved QPM without a duplicate provider string.
Multiple reserved QPMs are intentionally unsupported by this worker and QFw
rejects that ambiguous selection. Keep `TKR_QUANTUM_BACKEND=qfw`.
The operator must provision the matching QPM/adapter, authorization and protected
credentials. A rename alone does not enable hardware or target compilation.
Set `settings.shots` in each input JSON to a positive value within the
reservation limit (for example, 4096).

`OTEL_EXPORTER_OTLP_ENDPOINT` selects the deployment's worker collector. The coordinator endpoint is configured in
`logging_config.otel_endpoint` in [runtime.toml](runtime.toml); it is independent
of worker profiles. To change collectors, update the runtime logging endpoint
and profile environments.

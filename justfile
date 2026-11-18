set export
UV_PROJECT_ENVIRONMENT := justfile_directory() / ".venv"
VIRTUAL_ENV := UV_PROJECT_ENVIRONMENT
OMP_NUM_THREADS := "1"
OPENBLAS_NUM_THREADS := "1"
MKL_NUM_THREADS := "1"

setup:
    uv sync --locked

# Build the protocol-aware SBD MPI worker.
build-sbd:
    tkr/workers/sqd_sbd_worker/native/build_sbd.sh

stubs:
    uv run --group workers tkr init stubs --worker-directory tkr/workers
    uv sync --group workers --reinstall-package tkr-fmo-pyscf-worker --reinstall-package tkr-fmo-puccd-worker --reinstall-package tkr-sqd-control-worker --reinstall-package tkr-sqd-quantum-worker --reinstall-package tkr-sqd-sbd-worker

run:
    uv run --group workers tkr run -g fmo_vqe.examples:example_3 -i examples/example_3_He4_input.json --profile local --timeout 86400 -o

lint:
    uv run ruff check src tkr/graphs tkr/workers
    uv run ruff format --check src tkr/graphs tkr/workers
    uv run pyright

visualize:
    uv run tkr serve

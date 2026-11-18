from math import isfinite
from typing import NamedTuple

import numpy as np
import scipy
from numpy import pi
from pyscf.gto import mole
from scipy.optimize import minimize
from tierkreis.data.models import portmapping
from tierkreis.worker import Worker
from tkr_fmo_puccd_worker_impl.puccd import (
    of2qiskit,
    pairUCC,
    puccd_finalize,
    puccd_initialize,
)

worker = Worker("fmo_puccd_worker")


class OptimizerSettings(NamedTuple):
    maxiter_macro: int = 20
    maxiter_amps: int = 1000
    maxiter_orbs: int = 1000
    thresh_macro: float = 1e-7
    thresh_amps: float = 1e-5
    thresh_orbs: float = 1e-10
    amplitude_chunk_size: int = 20
    orbital_chunk_size: int = 20
    alpha: float = 0.01
    diag: bool = False


@worker.task()
def default_optimizer_settings() -> OptimizerSettings:
    """Reference settings, suitable for passing into a nested workflow."""
    return OptimizerSettings()


def validate_settings(settings: OptimizerSettings, n_params: int) -> None:
    for value in (
        settings.maxiter_macro,
        settings.maxiter_amps,
        settings.maxiter_orbs,
        settings.amplitude_chunk_size,
        settings.orbital_chunk_size,
    ):
        if value <= 0:
            raise ValueError("Iteration budgets and chunk sizes must be positive")
    for value in (
        settings.thresh_macro,
        settings.thresh_amps,
        settings.thresh_orbs,
        settings.alpha,
    ):
        if not isfinite(value) or value <= 0:
            raise ValueError("Tolerances and alpha must be finite and positive")
    if settings.maxiter_amps < n_params + 2:
        raise ValueError("Amplitude budget must be at least the parameter count + 2")


class PairUCCData(NamedTuple):
    """The information required to construct a `pairUCC` object"""

    n_elec_pairs: int
    h1mo: list[list[float]]
    h2mo: list[list[list[list[float]]]]
    enuc: float


class PairUCCState(NamedTuple):
    """The information that is mutated by `pairUCC` methods."""

    curr_e: float
    vqe_params: list[float]
    # TODO: we could serialize these as numpy arrays directly if needed
    gmo: list[list[float]]
    h1mo: list[list[float]]
    h2mo: list[list[list[list[float]]]]

    evs: dict[str, float]
    stds: dict[str, float]

    @classmethod
    def from_puccd(cls, puccd: pairUCC) -> "PairUCCState":
        if isinstance(puccd.vqe_params, list):
            vqe_params = puccd.vqe_params
        else:
            vqe_params = puccd.vqe_params.tolist()

        return PairUCCState(
            curr_e=puccd.curr_e,
            vqe_params=vqe_params,
            gmo=puccd.gmo.tolist(),
            h1mo=puccd.h1mo.tolist(),
            h2mo=puccd.h2mo.tolist(),
            evs=puccd.evs,
            stds=puccd.stds,
        )


def rehydrate(data: PairUCCData, state: PairUCCState | None) -> pairUCC:
    puccd = pairUCC(
        data.n_elec_pairs, np.array(data.h1mo), np.array(data.h2mo), data.enuc
    )

    if state is not None:
        puccd.curr_e = state.curr_e
        puccd.vqe_params = np.array(state.vqe_params)
        puccd.gmo = np.array(state.gmo)
        puccd.h1mo = np.array(state.h1mo)
        puccd.h2mo = np.array(state.h2mo)
        puccd.evs = state.evs
        puccd.stds = state.stds

    return puccd


@worker.task()
def pucc_from_pyscf_str(mol_str: str) -> PairUCCData:
    mol = mole.loads(mol_str)
    puccd = pairUCC.from_pyscf_Mole(mol)
    return PairUCCData(
        n_elec_pairs=puccd.n_elec_pairs,
        h1mo=puccd.h1mo.tolist(),
        h2mo=puccd.h2mo.tolist(),
        enuc=puccd.enuc,
    )


@worker.task()
def pucc_from_fcidump_filepath(filepath: str) -> PairUCCData:
    puccd = pairUCC.from_FCIDUMP(filepath)
    return PairUCCData(
        n_elec_pairs=puccd.n_elec_pairs,
        h1mo=puccd.h1mo.tolist(),
        h2mo=puccd.h2mo.tolist(),
        enuc=puccd.enuc,
    )


@worker.task()
def pauli_ham(data: PairUCCData) -> dict[str, float]:
    puccd = rehydrate(data, None)
    pauli_ham = of2qiskit(puccd.ham_qubit(), puccd.n_qubits)
    return {
        # Convert to native float for easier visualisation.
        pauli_str: float(expectation)
        for pauli_str, expectation in pauli_ham.items()
    }


@worker.task()
def initial_guess(data: PairUCCData) -> list[float]:
    puccd = rehydrate(data, None)
    guess = puccd.initial_guess_mp2d()
    # Convert to native float for easier visualisation.
    return [float(param) for param in guess.tolist()]


@portmapping
class ComputeEnergyOutput(NamedTuple):
    guess_energy: float
    state: PairUCCState


@worker.task()
def compute_energy_qk(
    data: PairUCCData,
    guess: list[float],
) -> ComputeEnergyOutput:
    puccd = rehydrate(data, None)

    if len(guess) != puccd.n_vqe_params or not np.all(np.isfinite(guess)):
        raise ValueError("Expected a finite guess matching the ansatz parameter count")
    puccd_initialize()
    try:
        puccd.curr_e = float(puccd.compute_energy_qk(guess))
        puccd.vqe_params = list(guess)
    finally:
        puccd_finalize()
    return ComputeEnergyOutput(
        guess_energy=puccd.curr_e, state=PairUCCState.from_puccd(puccd)
    )


@worker.task()
def initialize_optimizer(
    data: PairUCCData,
    params: list[float],
    settings: OptimizerSettings,
) -> PairUCCState:
    validate_settings(settings, len(params))
    return compute_energy_qk(data, params).state


@worker.task()
def vqe_parameters(state: PairUCCState) -> list[float]:
    return state.vqe_params


@portmapping
class ExpectationValues(NamedTuple):
    guess_energy2: float
    guess_orb_grad: list[float]
    guess_orb_hess: list[list[float]]


@worker.task()
def expectation_values(
    data: PairUCCData,
    state: PairUCCState,
) -> ExpectationValues:
    puccd = rehydrate(data, state)

    guess_energy2 = puccd.expected_energy()
    guess_orb_grad = puccd.orb_grad_qk()
    guess_orb_hess = puccd.orb_hess_qk()
    return ExpectationValues(
        guess_energy2=guess_energy2,
        guess_orb_grad=guess_orb_grad,
        guess_orb_hess=guess_orb_hess.tolist(),
    )


@portmapping
class MinimizeAmpsStepOutput(NamedTuple):
    next_params: list[float]
    state: PairUCCState
    x_history: list[float]
    current_iteration: int
    converged: bool
    should_continue: bool


@worker.task()
def minimize_amps_step(
    data: PairUCCData,
    state: PairUCCState,
    params: list[float],
    x_history: list[float],
    settings: OptimizerSettings,
) -> MinimizeAmpsStepOutput:
    """Replay COBYLA from its fixed starting point, then extend its search.

    History belongs to one objective (fixed orbitals) and one starting point.
    State synchronization measurements are not search evaluations.
    """
    validate_settings(settings, len(params))
    puccd = rehydrate(data, state)
    cursor = 0
    history = list(x_history)
    history_len = len(history)
    allowance = min(
        settings.maxiter_amps,
        max(len(params) + 2, history_len + settings.amplitude_chunk_size),
    )
    if history_len >= settings.maxiter_amps:
        raise ValueError("Amplitude budget already exhausted")

    def objective(proposal: list[float]) -> float:
        nonlocal cursor
        if cursor < history_len:
            value = history[cursor]
        else:
            value = float(puccd.compute_energy_qk(proposal))
            history.append(value)
        cursor += 1
        return value

    puccd_initialize()
    try:
        result = minimize(
            objective,
            params,
            method="COBYLA",
            tol=settings.thresh_amps,
            bounds=[(-pi, pi)] * len(params),
            options={"maxiter": allowance},
        )
        puccd.vqe_params = [float(param) for param in result.x]
        puccd.curr_e = float(puccd.compute_energy_qk(puccd.vqe_params))
    finally:
        puccd_finalize()
    converged = bool(result.success)
    return MinimizeAmpsStepOutput(
        next_params=puccd.vqe_params,
        state=PairUCCState.from_puccd(puccd),
        x_history=history,
        current_iteration=len(history),
        converged=converged,
        should_continue=not converged and len(history) < settings.maxiter_amps,
    )


@worker.task()
def compute_energy(
    data: PairUCCData,
    params: list[float],
) -> float:
    puccd = rehydrate(data, None)
    return puccd.energy(params)


@worker.task()
def compute_orb_grad(
    data: PairUCCData,
    params: list[float],
) -> list[float]:
    puccd = rehydrate(data, None)
    return puccd.orb_grad(params).tolist()


@worker.task()
def minimize_orbs_converged(
    data: PairUCCData,
    state: PairUCCState,
    grad_norm_thresh: float,
) -> bool:
    puccd = rehydrate(data, state)

    curr_grad = puccd.orb_grad_qk()
    grad_norm = scipy.linalg.norm(curr_grad)
    return abs(grad_norm) < grad_norm_thresh


@portmapping
class MinimizeOrbsStepOutput(NamedTuple):
    state: PairUCCState
    current_iteration: int
    converged: bool
    should_continue: bool


@worker.task()
def minimize_orbs_step(
    data: PairUCCData,
    state: PairUCCState,
    current_iteration: int,
    settings: OptimizerSettings,
) -> MinimizeOrbsStepOutput:
    puccd = rehydrate(data, state)
    remaining = settings.maxiter_orbs - current_iteration
    if remaining <= 0:
        raise ValueError("Orbital budget already exhausted")
    # Stop between actual updates, including when the input is already converged.
    steps = min(settings.orbital_chunk_size, remaining)
    updates = 0
    converged = bool(scipy.linalg.norm(puccd.orb_grad_qk()) < settings.thresh_orbs)
    while updates < steps and not converged:
        puccd.optimize_orbs_qk(
            diag=settings.diag,
            alpha=settings.alpha,
            grad_norm_thresh=settings.thresh_orbs,
            maxiter=1,
        )
        updates += 1
        converged = bool(scipy.linalg.norm(puccd.orb_grad_qk()) < settings.thresh_orbs)
    puccd.curr_e = float(puccd.expected_energy())
    iteration = current_iteration + updates
    return MinimizeOrbsStepOutput(
        state=PairUCCState.from_puccd(puccd),
        current_iteration=iteration,
        converged=converged,
        should_continue=not converged and iteration < settings.maxiter_orbs,
    )


@portmapping
class MacroConvergence(NamedTuple):
    energy: float
    macro_iterations: int
    converged: bool
    should_continue: bool


@worker.task()
def macro_convergence(
    previous_state: PairUCCState,
    state: PairUCCState,
    macro_iterations: int,
    settings: OptimizerSettings,
) -> MacroConvergence:
    iterations = macro_iterations + 1
    converged = abs(state.curr_e - previous_state.curr_e) < settings.thresh_macro
    return MacroConvergence(
        energy=state.curr_e,
        macro_iterations=iterations,
        converged=converged,
        should_continue=not converged and iterations < settings.maxiter_macro,
    )


@worker.task()
def state_energy(state: PairUCCState) -> float:
    return state.curr_e


class FragmentSpec(NamedTuple):
    """One FCIDUMP and its monomer identifiers, independent of execution order."""

    identifier: str
    monomers: list[str]
    filepath: str


class FragmentResult(NamedTuple):
    identifier: str
    monomers: list[str]
    energy: float
    macro_iterations: int
    converged: bool
    amplitude_converged: bool
    orbital_converged: bool


def _validate_connectivity(
    fragments: list[FragmentSpec] | list[FragmentResult],
) -> None:
    if not fragments:
        raise ValueError("At least one monomer fragment is required")
    identifiers: set[str] = set()
    monomers: set[str] = set()
    dimers: set[frozenset[str]] = set()
    for fragment in fragments:
        if not fragment.identifier or fragment.identifier in identifiers:
            raise ValueError("Fragment identifiers must be nonempty and unique")
        identifiers.add(fragment.identifier)
        if len(fragment.monomers) == 1:
            if fragment.monomers != [fragment.identifier]:
                raise ValueError("A monomer must reference its own identifier")
            monomers.add(fragment.identifier)
        elif len(fragment.monomers) == 2:
            pair = frozenset(fragment.monomers)
            if len(pair) != 2:
                raise ValueError("A dimer must reference two distinct monomers")
            if pair in dimers:
                raise ValueError("Duplicate dimer pair")
            dimers.add(pair)
        else:
            raise ValueError("Fragments must contain one or two monomer references")
    for pair in dimers:
        if not pair <= monomers:
            raise ValueError("Dimer references an unknown monomer")


@worker.task()
def validate_fragments(fragments: list[FragmentSpec]) -> list[FragmentSpec]:
    """Validate connectivity before starting any fragment optimizations."""
    _validate_connectivity(fragments)
    return fragments


@worker.task()
def load_fmo_manifest(manifest: str) -> list[FragmentSpec]:
    """Resolve manifest paths relative to the manifest, preserving entry order."""
    import json
    from pathlib import Path

    path = Path(manifest).expanduser().resolve(strict=True)
    contents = json.loads(path.read_text())
    directory = Path(contents["directory"]).expanduser()
    if not directory.is_absolute():
        directory = path.parent / directory
    fragments = [
        FragmentSpec(
            identifier=entry["identifier"],
            monomers=entry["monomers"],
            filepath=str((directory / entry["file"]).resolve()),
        )
        for entry in contents["fragments"]
    ]
    return validate_fragments(fragments)


@worker.task()
def fragment_filepath(fragment: FragmentSpec) -> str:
    return fragment.filepath


@worker.task()
def pack_fragment_result(
    fragment: FragmentSpec,
    energy: float,
    macro_iterations: int,
    converged: bool,
    amplitude_converged: bool,
    orbital_converged: bool,
) -> FragmentResult:
    return FragmentResult(
        identifier=fragment.identifier,
        monomers=fragment.monomers,
        energy=energy,
        macro_iterations=macro_iterations,
        converged=converged,
        amplitude_converged=amplitude_converged,
        orbital_converged=orbital_converged,
    )


@portmapping
class FMO2Reduction(NamedTuple):
    energy: float
    all_converged: bool


@worker.task()
def aggregate_fmo2(fragment_results: list[FragmentResult]) -> FMO2Reduction:
    """Sum monomers and pair corrections; fragment energies include nuclei."""
    from math import fsum

    _validate_connectivity(fragment_results)
    monomers = {
        fragment.identifier: fragment.energy
        for fragment in fragment_results
        if len(fragment.monomers) == 1
    }
    corrections = [
        fragment.energy
        - monomers[fragment.monomers[0]]
        - monomers[fragment.monomers[1]]
        for fragment in fragment_results
        if len(fragment.monomers) == 2
    ]
    return FMO2Reduction(
        energy=fsum([*monomers.values(), *corrections]),
        all_converged=all(fragment.converged for fragment in fragment_results),
    )

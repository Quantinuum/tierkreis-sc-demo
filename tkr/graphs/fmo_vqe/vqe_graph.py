"""Composable single-fragment orbital-optimized pUCCD workflows."""

from typing import NamedTuple

from fmo_puccd_worker import (
    OptimizerSettings,
    PairUCCData,
    PairUCCState,
    default_optimizer_settings,
    initial_guess,
    initialize_optimizer,
    macro_convergence,
    minimize_amps_step,
    minimize_orbs_step,
    state_energy,
    vqe_parameters,
)
from tierkreis.builder import Graph
from tierkreis.data.models import TKR
from tierkreis.data.types import Workflow


class OptimizeAmpsInputs(NamedTuple):
    data: TKR[PairUCCData]
    state: TKR[PairUCCState]
    # Fixed COBYLA starting point, retained unchanged during replay.
    params: TKR[list[float]]
    x_history: TKR[list[float]]
    settings: TKR[OptimizerSettings]


class OptimizeAmpsOutputs(NamedTuple):
    state: TKR[PairUCCState]
    params: TKR[list[float]]
    x_history: TKR[list[float]]
    current_iteration: TKR[int]
    converged: TKR[bool]
    should_continue: TKR[bool]


def optimize_amps() -> Workflow[OptimizeAmpsInputs, OptimizeAmpsOutputs]:
    wf = Graph(OptimizeAmpsInputs, OptimizeAmpsOutputs)
    step = wf.task(minimize_amps_step(*wf.inputs))
    return wf.finish_with_outputs(
        OptimizeAmpsOutputs(
            state=step.state,
            params=wf.inputs.params,
            x_history=step.x_history,
            current_iteration=step.current_iteration,
            converged=step.converged,
            should_continue=step.should_continue,
        )
    )


class OptimizeOrbsInputs(NamedTuple):
    data: TKR[PairUCCData]
    state: TKR[PairUCCState]
    current_iteration: TKR[int]
    settings: TKR[OptimizerSettings]


class OptimizeOrbsOutputs(NamedTuple):
    state: TKR[PairUCCState]
    current_iteration: TKR[int]
    converged: TKR[bool]
    should_continue: TKR[bool]


def optimize_orbs() -> Workflow[OptimizeOrbsInputs, OptimizeOrbsOutputs]:
    wf = Graph(OptimizeOrbsInputs, OptimizeOrbsOutputs)
    step = wf.task(minimize_orbs_step(*wf.inputs))
    return wf.finish_with_outputs(
        OptimizeOrbsOutputs(
            state=step.state,
            current_iteration=step.current_iteration,
            converged=step.converged,
            should_continue=step.should_continue,
        )
    )


class VQEInputs(NamedTuple):
    data: TKR[PairUCCData]
    state: TKR[PairUCCState]
    settings: TKR[OptimizerSettings]


class VQEOutputs(NamedTuple):
    state: TKR[PairUCCState]
    vqe_energy: TKR[float]
    oo_vqe_energy: TKR[float]
    amplitude_converged: TKR[bool]
    orbital_converged: TKR[bool]


def fmo_vqe() -> Workflow[VQEInputs, VQEOutputs]:
    """One macro pass, retaining the incoming orbitals and parameters."""
    wf = Graph(VQEInputs, VQEOutputs)
    params = wf.task(vqe_parameters(wf.inputs.state))
    amps = wf.loop(
        optimize_amps(),
        OptimizeAmpsInputs(
            wf.inputs.data, wf.inputs.state, params, wf.const([]), wf.inputs.settings
        ),
        name="amplitudes",
    )
    energy = wf.task(state_energy(amps.state))
    orbs = wf.loop(
        optimize_orbs(),
        OptimizeOrbsInputs(wf.inputs.data, amps.state, wf.const(0), wf.inputs.settings),
        name="orbitals",
    )
    oo_energy = wf.task(state_energy(orbs.state))
    return wf.finish_with_outputs(
        VQEOutputs(orbs.state, energy, oo_energy, amps.converged, orbs.converged)
    )


class SimpleVQEInputs(NamedTuple):
    data: TKR[PairUCCData]


class SimpleVQEOutputs(NamedTuple):
    vqe_energy: TKR[float]
    oo_vqe_energy: TKR[float]


def simple_vqe() -> Workflow[SimpleVQEInputs, SimpleVQEOutputs]:
    """Generate an MP2 guess and perform one amplitude/orbital pass."""
    wf = Graph(SimpleVQEInputs, SimpleVQEOutputs)
    settings = wf.task(default_optimizer_settings())
    params = wf.task(initial_guess(wf.inputs.data))
    state = wf.task(initialize_optimizer(wf.inputs.data, params, settings))
    result = wf.eval(fmo_vqe(), VQEInputs(wf.inputs.data, state, settings))
    return wf.finish_with_outputs(
        SimpleVQEOutputs(result.vqe_energy, result.oo_vqe_energy)
    )


class MacroOptimizeInputs(NamedTuple):
    data: TKR[PairUCCData]
    state: TKR[PairUCCState]
    macro_iterations: TKR[int]
    settings: TKR[OptimizerSettings]


class MacroOptimizeOutputs(NamedTuple):
    state: TKR[PairUCCState]
    energy: TKR[float]
    macro_iterations: TKR[int]
    converged: TKR[bool]
    amplitude_converged: TKR[bool]
    orbital_converged: TKR[bool]
    should_continue: TKR[bool]


def macro_optimize() -> Workflow[MacroOptimizeInputs, MacroOptimizeOutputs]:
    wf = Graph(MacroOptimizeInputs, MacroOptimizeOutputs)
    step = wf.eval(
        fmo_vqe(), VQEInputs(wf.inputs.data, wf.inputs.state, wf.inputs.settings)
    )
    convergence = wf.task(
        macro_convergence(
            wf.inputs.state, step.state, wf.inputs.macro_iterations, wf.inputs.settings
        )
    )
    return wf.finish_with_outputs(
        MacroOptimizeOutputs(
            step.state,
            convergence.energy,
            convergence.macro_iterations,
            convergence.converged,
            step.amplitude_converged,
            step.orbital_converged,
            convergence.should_continue,
        )
    )


class OptimizeAnsatzInputs(NamedTuple):
    data: TKR[PairUCCData]
    params: TKR[list[float]]
    settings: TKR[OptimizerSettings]


class OptimizeAnsatzOutputs(NamedTuple):
    state: TKR[PairUCCState]
    energy: TKR[float]
    macro_iterations: TKR[int]
    converged: TKR[bool]
    amplitude_converged: TKR[bool]
    orbital_converged: TKR[bool]


def optimize_ansatz_qk() -> Workflow[OptimizeAnsatzInputs, OptimizeAnsatzOutputs]:
    """Initialize once, then alternate amplitudes and orbitals to convergence.

    The caller supplies a guess and runtime settings. Use the worker tasks
    ``initial_guess`` and ``default_optimizer_settings`` for reference defaults.
    Macro convergence uses energy change; inner solver flags are independent.
    """
    wf = Graph(OptimizeAnsatzInputs, OptimizeAnsatzOutputs)
    state = wf.task(initialize_optimizer(*wf.inputs))
    result = wf.loop(
        macro_optimize(),
        MacroOptimizeInputs(wf.inputs.data, state, wf.const(0), wf.inputs.settings),
        name="macro",
    )
    return wf.finish_with_outputs(
        OptimizeAnsatzOutputs(
            result.state,
            result.energy,
            result.macro_iterations,
            result.converged,
            result.amplitude_converged,
            result.orbital_converged,
        )
    )

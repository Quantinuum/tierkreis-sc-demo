"""Fragment solves, parallel collection solves, and FMO2 composition."""

from typing import NamedTuple

from fmo_puccd_worker import (
    FragmentResult,
    FragmentSpec,
    OptimizerSettings,
    aggregate_fmo2,
    fragment_filepath,
    initial_guess,
    pack_fragment_result,
    pucc_from_fcidump_filepath,
    validate_fragments,
)
from fmo_vqe.vqe_graph import OptimizeAnsatzInputs, optimize_ansatz_qk
from tierkreis.builder import Graph
from tierkreis.data.models import TKR
from tierkreis.data.types import Workflow


class FragmentVQEInputs(NamedTuple):
    fragment: TKR[FragmentSpec]
    settings: TKR[OptimizerSettings]


class FragmentVQEOutputs(NamedTuple):
    result: TKR[FragmentResult]


def fragment_vqe() -> Workflow[FragmentVQEInputs, FragmentVQEOutputs]:
    """Load a fragment, generate an MP2 guess, and solve its oo-VQE problem."""
    wf = Graph(FragmentVQEInputs, FragmentVQEOutputs)
    filepath = wf.task(fragment_filepath(wf.inputs.fragment))
    data = wf.task(pucc_from_fcidump_filepath(filepath))
    params = wf.task(initial_guess(data))
    result = wf.eval(
        optimize_ansatz_qk(), OptimizeAnsatzInputs(data, params, wf.inputs.settings)
    )
    record = wf.task(
        pack_fragment_result(
            wf.inputs.fragment,
            result.energy,
            result.macro_iterations,
            result.converged,
            result.amplitude_converged,
            result.orbital_converged,
        )
    )
    return wf.finish_with_outputs(FragmentVQEOutputs(record))


class SolveFragmentsInputs(NamedTuple):
    fragments: TKR[list[FragmentSpec]]
    settings: TKR[OptimizerSettings]


class SolveFragmentsOutputs(NamedTuple):
    fragment_results: TKR[list[FragmentResult]]


def solve_fragments() -> Workflow[SolveFragmentsInputs, SolveFragmentsOutputs]:
    """Solve all fragments independently, preserving descriptor order."""
    wf = Graph(SolveFragmentsInputs, SolveFragmentsOutputs)
    fragments = wf.task(validate_fragments(wf.inputs.fragments))
    jobs = wf.map(
        lambda fragment: FragmentVQEInputs(fragment, wf.inputs.settings), fragments
    )
    results = wf.map(fragment_vqe(), jobs)
    records = wf.map(lambda output: output.result, results)
    return wf.finish_with_outputs(SolveFragmentsOutputs(records))


FMO2Inputs = SolveFragmentsInputs


class FMO2Outputs(NamedTuple):
    energy: TKR[float]
    fragment_results: TKR[list[FragmentResult]]
    all_converged: TKR[bool]


def fmo2_vqe() -> Workflow[FMO2Inputs, FMO2Outputs]:
    """Solve an explicit fragment collection and calculate its FMO2 energy."""
    wf = Graph(FMO2Inputs, FMO2Outputs)
    results = wf.eval(solve_fragments(), wf.inputs)
    total = wf.task(aggregate_fmo2(results.fragment_results))
    return wf.finish_with_outputs(
        FMO2Outputs(total.energy, results.fragment_results, total.all_converged)
    )

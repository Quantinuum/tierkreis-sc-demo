from typing import NamedTuple

from fmo_puccd_worker import (
    OptimizerSettings,
    load_fmo_manifest,
    pucc_from_fcidump_filepath,
    pucc_from_pyscf_str,
)
from fmo_pyscf_worker import build_He_atom, fci_energy
from fmo_vqe.fmo_graph import FMO2Inputs, FMO2Outputs, fmo2_vqe
from fmo_vqe.vqe_graph import SimpleVQEInputs, simple_vqe
from tierkreis.builder import Graph
from tierkreis.data.core import EmptyModel
from tierkreis.data.models import TKR
from tierkreis.data.types import Workflow


class Example1Outputs(NamedTuple):
    exact_energy: TKR[float]
    vqe_energy: TKR[float]
    oo_vqe_energy: TKR[float]


def example_1() -> Workflow[EmptyModel, Example1Outputs]:
    wf = Graph(EmptyModel, Example1Outputs)

    mol_str = wf.task(build_He_atom())
    exact_energy = wf.task(fci_energy(mol_str))
    data = wf.task(pucc_from_pyscf_str(mol_str))

    vqe_out = wf.eval(simple_vqe(), SimpleVQEInputs(data))

    return wf.finish_with_outputs(
        outputs=Example1Outputs(
            exact_energy=exact_energy,
            vqe_energy=vqe_out.vqe_energy,
            oo_vqe_energy=vqe_out.oo_vqe_energy,
        )
    )


class FCIDumpInputs(NamedTuple):
    fcidump: TKR[str]


class Example2Outputs(NamedTuple):
    vqe_energy: TKR[float]
    oo_vqe_energy: TKR[float]


def example_2() -> Workflow[FCIDumpInputs, Example2Outputs]:
    wf = Graph(FCIDumpInputs, Example2Outputs)

    data = wf.task(pucc_from_fcidump_filepath(wf.inputs.fcidump))

    vqe_out = wf.eval(simple_vqe(), SimpleVQEInputs(data))

    return wf.finish_with_outputs(
        outputs=Example2Outputs(
            vqe_energy=vqe_out.vqe_energy,
            oo_vqe_energy=vqe_out.oo_vqe_energy,
        )
    )


class Example3Inputs(NamedTuple):
    manifest: TKR[str]
    settings: TKR[OptimizerSettings]


def example_3() -> Workflow[Example3Inputs, FMO2Outputs]:
    """Load an FMO manifest, solve its fragments, and return the FMO2 total."""
    wf = Graph(Example3Inputs, FMO2Outputs)
    fragments = wf.task(load_fmo_manifest(wf.inputs.manifest))
    result = wf.eval(fmo2_vqe(), FMO2Inputs(fragments, wf.inputs.settings))
    return wf.finish_with_outputs(result)

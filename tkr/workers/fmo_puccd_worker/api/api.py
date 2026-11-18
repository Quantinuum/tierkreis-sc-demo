"""Code generated from fmo_puccd_worker namespace. Please do not edit."""

from typing import NamedTuple, Protocol

from tierkreis.data.models import TKR
from tierkreis.data.types import Struct


class PairUCCState(Struct, Protocol):
    curr_e: float
    evs: dict[str, float]
    gmo: list[list[float]]
    h1mo: list[list[float]]
    h2mo: list[list[list[list[float]]]]
    stds: dict[str, float]
    vqe_params: list[float]


class ComputeEnergyOutput(NamedTuple):
    guess_energy: TKR[float]
    state: TKR[PairUCCState]


class ExpectationValues(NamedTuple):
    guess_energy2: TKR[float]
    guess_orb_grad: TKR[list[float]]
    guess_orb_hess: TKR[list[list[float]]]


class FMO2Reduction(NamedTuple):
    all_converged: TKR[bool]
    energy: TKR[float]


class FragmentResult(Struct, Protocol):
    amplitude_converged: bool
    converged: bool
    energy: float
    identifier: str
    macro_iterations: int
    monomers: list[str]
    orbital_converged: bool


class FragmentSpec(Struct, Protocol):
    filepath: str
    identifier: str
    monomers: list[str]


class MacroConvergence(NamedTuple):
    converged: TKR[bool]
    energy: TKR[float]
    macro_iterations: TKR[int]
    should_continue: TKR[bool]


class MinimizeAmpsStepOutput(NamedTuple):
    converged: TKR[bool]
    current_iteration: TKR[int]
    next_params: TKR[list[float]]
    should_continue: TKR[bool]
    state: TKR[PairUCCState]
    x_history: TKR[list[float]]


class MinimizeOrbsStepOutput(NamedTuple):
    converged: TKR[bool]
    current_iteration: TKR[int]
    should_continue: TKR[bool]
    state: TKR[PairUCCState]


class OptimizerSettings(Struct, Protocol):
    alpha: float
    amplitude_chunk_size: int
    diag: bool
    maxiter_amps: int
    maxiter_macro: int
    maxiter_orbs: int
    orbital_chunk_size: int
    thresh_amps: float
    thresh_macro: float
    thresh_orbs: float


class PairUCCData(Struct, Protocol):
    enuc: float
    h1mo: list[list[float]]
    h2mo: list[list[list[list[float]]]]
    n_elec_pairs: int


class default_optimizer_settings(NamedTuple):
    @staticmethod
    def out() -> type[TKR[OptimizerSettings]]:
        return TKR[OptimizerSettings]

    @property
    def namespace(self) -> str:
        return "fmo_puccd_worker"


class pucc_from_pyscf_str(NamedTuple):
    mol_str: TKR[str]

    @staticmethod
    def out() -> type[TKR[PairUCCData]]:
        return TKR[PairUCCData]

    @property
    def namespace(self) -> str:
        return "fmo_puccd_worker"


class pucc_from_fcidump_filepath(NamedTuple):
    filepath: TKR[str]

    @staticmethod
    def out() -> type[TKR[PairUCCData]]:
        return TKR[PairUCCData]

    @property
    def namespace(self) -> str:
        return "fmo_puccd_worker"


class pauli_ham(NamedTuple):
    data: TKR[PairUCCData]

    @staticmethod
    def out() -> type[TKR[dict[str, float]]]:
        return TKR[dict[str, float]]

    @property
    def namespace(self) -> str:
        return "fmo_puccd_worker"


class initial_guess(NamedTuple):
    data: TKR[PairUCCData]

    @staticmethod
    def out() -> type[TKR[list[float]]]:
        return TKR[list[float]]

    @property
    def namespace(self) -> str:
        return "fmo_puccd_worker"


class compute_energy_qk(NamedTuple):
    data: TKR[PairUCCData]
    guess: TKR[list[float]]

    @staticmethod
    def out() -> type[ComputeEnergyOutput]:
        return ComputeEnergyOutput

    @property
    def namespace(self) -> str:
        return "fmo_puccd_worker"


class initialize_optimizer(NamedTuple):
    data: TKR[PairUCCData]
    params: TKR[list[float]]
    settings: TKR[OptimizerSettings]

    @staticmethod
    def out() -> type[TKR[PairUCCState]]:
        return TKR[PairUCCState]

    @property
    def namespace(self) -> str:
        return "fmo_puccd_worker"


class vqe_parameters(NamedTuple):
    state: TKR[PairUCCState]

    @staticmethod
    def out() -> type[TKR[list[float]]]:
        return TKR[list[float]]

    @property
    def namespace(self) -> str:
        return "fmo_puccd_worker"


class expectation_values(NamedTuple):
    data: TKR[PairUCCData]
    state: TKR[PairUCCState]

    @staticmethod
    def out() -> type[ExpectationValues]:
        return ExpectationValues

    @property
    def namespace(self) -> str:
        return "fmo_puccd_worker"


class minimize_amps_step(NamedTuple):
    data: TKR[PairUCCData]
    state: TKR[PairUCCState]
    params: TKR[list[float]]
    x_history: TKR[list[float]]
    settings: TKR[OptimizerSettings]

    @staticmethod
    def out() -> type[MinimizeAmpsStepOutput]:
        return MinimizeAmpsStepOutput

    @property
    def namespace(self) -> str:
        return "fmo_puccd_worker"


class compute_energy(NamedTuple):
    data: TKR[PairUCCData]
    params: TKR[list[float]]

    @staticmethod
    def out() -> type[TKR[float]]:
        return TKR[float]

    @property
    def namespace(self) -> str:
        return "fmo_puccd_worker"


class compute_orb_grad(NamedTuple):
    data: TKR[PairUCCData]
    params: TKR[list[float]]

    @staticmethod
    def out() -> type[TKR[list[float]]]:
        return TKR[list[float]]

    @property
    def namespace(self) -> str:
        return "fmo_puccd_worker"


class minimize_orbs_converged(NamedTuple):
    data: TKR[PairUCCData]
    state: TKR[PairUCCState]
    grad_norm_thresh: TKR[float]

    @staticmethod
    def out() -> type[TKR[bool]]:
        return TKR[bool]

    @property
    def namespace(self) -> str:
        return "fmo_puccd_worker"


class minimize_orbs_step(NamedTuple):
    data: TKR[PairUCCData]
    state: TKR[PairUCCState]
    current_iteration: TKR[int]
    settings: TKR[OptimizerSettings]

    @staticmethod
    def out() -> type[MinimizeOrbsStepOutput]:
        return MinimizeOrbsStepOutput

    @property
    def namespace(self) -> str:
        return "fmo_puccd_worker"


class macro_convergence(NamedTuple):
    previous_state: TKR[PairUCCState]
    state: TKR[PairUCCState]
    macro_iterations: TKR[int]
    settings: TKR[OptimizerSettings]

    @staticmethod
    def out() -> type[MacroConvergence]:
        return MacroConvergence

    @property
    def namespace(self) -> str:
        return "fmo_puccd_worker"


class state_energy(NamedTuple):
    state: TKR[PairUCCState]

    @staticmethod
    def out() -> type[TKR[float]]:
        return TKR[float]

    @property
    def namespace(self) -> str:
        return "fmo_puccd_worker"


class validate_fragments(NamedTuple):
    fragments: TKR[list[FragmentSpec]]

    @staticmethod
    def out() -> type[TKR[list[FragmentSpec]]]:
        return TKR[list[FragmentSpec]]

    @property
    def namespace(self) -> str:
        return "fmo_puccd_worker"


class load_fmo_manifest(NamedTuple):
    manifest: TKR[str]

    @staticmethod
    def out() -> type[TKR[list[FragmentSpec]]]:
        return TKR[list[FragmentSpec]]

    @property
    def namespace(self) -> str:
        return "fmo_puccd_worker"


class fragment_filepath(NamedTuple):
    fragment: TKR[FragmentSpec]

    @staticmethod
    def out() -> type[TKR[str]]:
        return TKR[str]

    @property
    def namespace(self) -> str:
        return "fmo_puccd_worker"


class pack_fragment_result(NamedTuple):
    fragment: TKR[FragmentSpec]
    energy: TKR[float]
    macro_iterations: TKR[int]
    converged: TKR[bool]
    amplitude_converged: TKR[bool]
    orbital_converged: TKR[bool]

    @staticmethod
    def out() -> type[TKR[FragmentResult]]:
        return TKR[FragmentResult]

    @property
    def namespace(self) -> str:
        return "fmo_puccd_worker"


class aggregate_fmo2(NamedTuple):
    fragment_results: TKR[list[FragmentResult]]

    @staticmethod
    def out() -> type[FMO2Reduction]:
        return FMO2Reduction

    @property
    def namespace(self) -> str:
        return "fmo_puccd_worker"

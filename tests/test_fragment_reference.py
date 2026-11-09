"""Optional comparisons with an independent chemistry_he checkout.

Set CHEMISTRY_HE_REFERENCE to its directory to enable these numerical tests.
"""

import asyncio
import importlib.util
import json
import os
import unittest
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import numpy as np
from fmo_vqe.examples import example_3
from runtime_support import run_graph
from tierkreis.data.types import bytes_from_ptype, ptype_from_bytes
from tkr_fmo_puccd_worker_impl import impl


@unittest.skipUnless(
    os.environ.get("CHEMISTRY_HE_REFERENCE"),
    "Set CHEMISTRY_HE_REFERENCE for upstream comparisons",
)
class FragmentReferenceTests(unittest.TestCase):
    def test_monomer_and_dimer(self):
        source = Path(os.environ["CHEMISTRY_HE_REFERENCE"]) / "puccd.py"
        spec = importlib.util.spec_from_file_location("reference_puccd", source)
        reference = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(reference)
        original_amplitudes = reference.pairUCC.optimize_amps_qk

        def synchronized_amplitudes(pair, *args, **kwargs):
            energy = original_amplitudes(pair, *args, **kwargs)
            # Upstream retains moments from the last evaluation rather than x*.
            pair.curr_e = float(pair.compute_energy_qk(pair.vqe_params))
            return energy

        settings = impl.OptimizerSettings(
            maxiter_macro=2,
            maxiter_amps=23,
            maxiter_orbs=2,
            amplitude_chunk_size=7,
            orbital_chunk_size=1,
            diag=True,
            thresh_macro=1e-14,
        )
        root = Path(__file__).resolve().parents[1]
        for fragment in ("He1-4.FCIDUMP-1-1", "He1-4.FCIDUMP-2-1"):
            with self.subTest(fragment=fragment), redirect_stdout(StringIO()):
                path = str(root / "examples/He4" / fragment)
                data = impl.pucc_from_fcidump_filepath(path)
                params = impl.initial_guess(data)
                state = impl.initialize_optimizer(data, params, settings)
                for iteration in range(settings.maxiter_macro):
                    previous = state
                    start = state.vqe_params
                    history = []
                    while True:
                        amps = impl.minimize_amps_step(
                            data, state, start, history, settings
                        )
                        state, history = amps.state, amps.x_history
                        if not amps.should_continue:
                            break
                    orbital_iteration = 0
                    while True:
                        orbs = impl.minimize_orbs_step(
                            data, state, orbital_iteration, settings
                        )
                        state, orbital_iteration = orbs.state, orbs.current_iteration
                        if not orbs.should_continue:
                            break
                    if not impl.macro_convergence(
                        previous, state, iteration, settings
                    ).should_continue:
                        break
                pair = reference.pairUCC.from_FCIDUMP(path)
                reference.puccd_initialize()
                try:
                    with patch.object(
                        reference.pairUCC, "optimize_amps_qk", synchronized_amplitudes
                    ):
                        energy = pair.optimize_ansatz_qk(
                            params,
                            maxiter_macro=settings.maxiter_macro,
                            thresh_macro=settings.thresh_macro,
                            thresh_amps=settings.thresh_amps,
                            maxiter_amps=settings.maxiter_amps,
                            thresh_orbs=settings.thresh_orbs,
                            maxiter_orbs=settings.maxiter_orbs,
                            alpha=settings.alpha,
                            diag=settings.diag,
                        )
                finally:
                    reference.puccd_finalize()
                self.assertAlmostEqual(state.curr_e, energy, delta=1e-7)
                np.testing.assert_allclose(state.vqe_params, pair.vqe_params, atol=1e-7)
                np.testing.assert_allclose(state.h1mo, pair.h1mo, atol=1e-7)
                self.assertFalse(np.allclose(state.h1mo, data.h1mo, atol=1e-12, rtol=0))

    def test_full_he4_workflow(self):
        """Run all ten mapped solves and compare against the script's reduction."""
        source = Path(os.environ["CHEMISTRY_HE_REFERENCE"]) / "puccd.py"
        spec = importlib.util.spec_from_file_location("reference_he4_puccd", source)
        reference = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(reference)
        original_amplitudes = reference.pairUCC.optimize_amps_qk

        def synchronized_amplitudes(pair, *args, **kwargs):
            energy = original_amplitudes(pair, *args, **kwargs)
            pair.curr_e = float(pair.compute_energy_qk(pair.vqe_params))
            return energy

        settings = impl.OptimizerSettings(
            maxiter_macro=2,
            maxiter_amps=23,
            maxiter_orbs=2,
            amplitude_chunk_size=7,
            orbital_chunk_size=1,
            diag=True,
            thresh_macro=1e-14,
        )
        root = Path(__file__).resolve().parents[1]
        with TemporaryDirectory() as directory:
            inputs = {
                "manifest": json.dumps(
                    str(root / "examples/he4_manifest.json")
                ).encode(),
                "settings": bytes_from_ptype(settings, impl.OptimizerSettings),
            }
            raw = asyncio.run(run_graph(example_3(), inputs, directory, timeout=1200))
        records = ptype_from_bytes(raw["fragment_results"], list[impl.FragmentResult])
        self.assertEqual(
            [r.identifier for r in records],
            ["m1", "m2", "m3", "m4", "d1", "d2", "d3", "d4", "d5", "d6"],
        )
        self.assertEqual(
            ptype_from_bytes(raw["all_converged"], bool),
            all(r.converged for r in records),
        )
        reference_energies = []
        with (
            redirect_stdout(StringIO()),
            patch.object(
                reference.pairUCC, "optimize_amps_qk", synchronized_amplitudes
            ),
        ):
            for index, record in enumerate(records):
                order = 1 if index < 4 else 2
                number = index + 1 if index < 4 else index - 3
                pair = reference.pairUCC.from_FCIDUMP(
                    str(root / "examples/He4" / f"He1-4.FCIDUMP-{order}-{number}")
                )
                reference.puccd_initialize()
                try:
                    energy = pair.optimize_ansatz_qk(
                        pair.initial_guess_mp2d(),
                        maxiter_macro=settings.maxiter_macro,
                        thresh_macro=settings.thresh_macro,
                        thresh_amps=settings.thresh_amps,
                        maxiter_amps=settings.maxiter_amps,
                        thresh_orbs=settings.thresh_orbs,
                        maxiter_orbs=settings.maxiter_orbs,
                        alpha=settings.alpha,
                        diag=settings.diag,
                    )
                finally:
                    reference.puccd_finalize()
                reference_energies.append(energy)
                with self.subTest(fragment=record.identifier):
                    self.assertAlmostEqual(record.energy, energy, delta=1e-7)
        # Independent connectivity from example_3_He4_FMO_VQE.py.
        pairs = ((2, 0), (2, 1), (3, 0), (3, 1), (3, 2), (1, 0))
        expected = sum(reference_energies[:4])
        reported = sum(record.energy for record in records[:4])
        for index, (a, b) in enumerate(pairs):
            expected += (
                reference_energies[index + 4]
                - reference_energies[a]
                - reference_energies[b]
            )
            reported += (
                records[index + 4].energy - records[a].energy - records[b].energy
            )
        total = ptype_from_bytes(raw["energy"], float)
        self.assertAlmostEqual(total, reported, delta=1e-10)
        self.assertAlmostEqual(total, expected, delta=1e-6)
        print(
            f"He4 FMO2: workflow={total:.12f}, reference={expected:.12f}, error={abs(total - expected):.3g} Ha",
            flush=True,
        )

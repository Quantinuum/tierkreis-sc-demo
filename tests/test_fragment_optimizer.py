"""Regression checks for the composable single-fragment optimizer.

Run with: OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 .venv/bin/python -m unittest discover -s tests -v
"""

import asyncio
import json
import os
import unittest
from contextlib import redirect_stdout
from io import StringIO
from itertools import pairwise
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import numpy as np
from fmo_vqe.examples import example_1, example_2
from fmo_vqe.vqe_graph import (
    OptimizeAnsatzInputs,
    OptimizeAnsatzOutputs,
    optimize_ansatz_qk,
    simple_vqe,
)
from scipy.optimize import minimize
from tierkreis.builder import Graph
from tierkreis.data.graph import GraphData
from tierkreis.data.types import bytes_from_ptype, ptype_from_bytes
from tierkreis.runtime import load_runtime_config, new_from_config
from tkr_fmo_puccd_worker_impl import impl

ROOT = Path(__file__).resolve().parents[1]


class QuadraticPair:
    """Deterministic objective with serializable measurement state."""

    def __init__(self):
        self.vqe_params = [0.8]
        self.curr_e = 0.0
        self.gmo = np.eye(2)
        self.h1mo = np.eye(2)
        self.h2mo = np.zeros((2, 2, 2, 2))
        self.evs = {}
        self.stds = {}

    def compute_energy_qk(self, params):
        self.evs = {"Z": float(params[0])}
        return float((params[0] - 0.2) ** 2)


class FragmentOptimizerTests(unittest.TestCase):
    def setUp(self):
        self.pair = QuadraticPair()
        self.data = impl.PairUCCData(
            1, self.pair.h1mo.tolist(), self.pair.h2mo.tolist(), 0.0
        )
        self.state = impl.PairUCCState.from_puccd(self.pair)

    def test_graphs_serialize_and_optimizer_embeds(self):
        for factory in (optimize_ansatz_qk, simple_vqe, example_1, example_2):
            graph = factory().data
            restored = ptype_from_bytes(bytes_from_ptype(graph), GraphData)
            self.assertEqual(graph.graph_inputs, restored.graph_inputs)
        parent = Graph(OptimizeAnsatzInputs, OptimizeAnsatzOutputs)
        output = parent.eval(optimize_ansatz_qk(), parent.inputs)
        self.assertIsNotNone(parent.finish_with_outputs(output).data.graph_output_idx)

    def test_replay_matches_uninterrupted_cobyla(self):
        settings = impl.OptimizerSettings(maxiter_amps=61, amplitude_chunk_size=7)
        history = []
        state = self.state
        counts = []
        with (
            patch.object(impl, "rehydrate", return_value=self.pair),
            patch.object(impl, "puccd_initialize"),
            patch.object(impl, "puccd_finalize"),
        ):
            while True:
                result = impl.minimize_amps_step(
                    self.data, state, [0.8], history, settings
                )
                state, history = result.state, result.x_history
                counts.append(result.current_iteration)
                if not result.should_continue:
                    break
        reference = minimize(
            lambda x: (x[0] - 0.2) ** 2,
            [0.8],
            method="COBYLA",
            bounds=[(-np.pi, np.pi)],
            tol=settings.thresh_amps,
            options={"maxiter": settings.maxiter_amps},
        )
        np.testing.assert_allclose(state.vqe_params, reference.x, atol=1e-12)
        self.assertAlmostEqual(state.curr_e, reference.fun, places=12)
        self.assertEqual(state.evs["Z"], state.vqe_params[0])
        self.assertEqual(len(history), reference.nfev)
        self.assertEqual(result.converged, bool(reference.success))
        self.assertTrue(all(b > a for a, b in pairwise(counts)))

    def test_amplitude_budget_caps_partial_chunk_and_enlarges_startup(self):
        for budget, chunk in ((10, 7), (3, 1)):
            with self.subTest(budget=budget, chunk=chunk):
                settings = impl.OptimizerSettings(
                    maxiter_amps=budget, amplitude_chunk_size=chunk, thresh_amps=1e-15
                )
                history = []
                with (
                    patch.object(impl, "rehydrate", return_value=self.pair),
                    patch.object(impl, "puccd_initialize"),
                    patch.object(impl, "puccd_finalize"),
                ):
                    while True:
                        step = impl.minimize_amps_step(
                            self.data, self.state, [0.8], history, settings
                        )
                        history = step.x_history
                        if not step.should_continue:
                            break
                self.assertEqual(step.current_iteration, budget)
                self.assertFalse(step.converged)

    def test_estimator_finalizes_when_measurement_fails(self):
        with (
            patch.object(impl, "rehydrate", return_value=self.pair),
            patch.object(impl, "puccd_initialize"),
            patch.object(impl, "puccd_finalize") as finalize,
            patch.object(
                self.pair, "compute_energy_qk", side_effect=RuntimeError("measurement")
            ),
        ):
            with self.assertRaisesRegex(RuntimeError, "measurement"):
                impl.minimize_amps_step(
                    self.data, self.state, [0.8], [], impl.OptimizerSettings()
                )
            finalize.assert_called_once()

    def test_macro_limits_and_final_pass_convergence(self):
        before = self.state._replace(curr_e=-2.0)
        after = self.state._replace(curr_e=-2.1)
        for budget in (1, 2):
            settings = impl.OptimizerSettings(maxiter_macro=budget)
            result = impl.macro_convergence(before, after, budget - 1, settings)
            self.assertFalse(result.converged)
            self.assertFalse(result.should_continue)
            self.assertEqual(result.macro_iterations, budget)
            result = impl.macro_convergence(after, after, budget - 1, settings)
            self.assertTrue(result.converged)
            self.assertFalse(result.should_continue)
        self.assertTrue(
            impl.macro_convergence(
                before, after, 0, impl.OptimizerSettings()
            ).should_continue
        )
        self.assertFalse(
            impl.macro_convergence(
                before, before._replace(curr_e=-1.9), 0, impl.OptimizerSettings()
            ).converged
        )

    def test_settings_validation(self):
        for change in (
            {"maxiter_macro": 0},
            {"maxiter_orbs": -1},
            {"amplitude_chunk_size": 0},
            {"thresh_amps": float("nan")},
            {"thresh_orbs": 0.0},
            {"maxiter_amps": 2},
        ):
            with self.subTest(change=change), self.assertRaises(ValueError):
                impl.validate_settings(impl.OptimizerSettings()._replace(**change), 1)

    def test_orbital_zero_updates_and_partial_chunk(self):
        for initially_converged in (True, False):
            settings = impl.OptimizerSettings(
                maxiter_orbs=3,
                orbital_chunk_size=2,
                diag=True,
                alpha=0.03,
                thresh_orbs=0.2,
            )
            with (
                patch.object(impl, "rehydrate", return_value=self.pair),
                patch.object(
                    self.pair,
                    "orb_grad_qk",
                    create=True,
                    return_value=[0.0 if initially_converged else 1.0],
                ),
                patch.object(
                    self.pair, "expected_energy", create=True, return_value=-2.0
                ),
                patch.object(self.pair, "optimize_orbs_qk", create=True) as optimize,
            ):
                result = impl.minimize_orbs_step(self.data, self.state, 2, settings)
            self.assertEqual(result.current_iteration, 2 if initially_converged else 3)
            self.assertEqual(result.converged, initially_converged)
            self.assertFalse(result.should_continue)
            if not initially_converged:
                optimize.assert_called_once_with(
                    diag=True, alpha=0.03, grad_norm_thresh=0.2, maxiter=1
                )

    def test_real_state_initialization_roundtrip_and_already_converged_orbitals(self):
        # A diagonal two-orbital Hamiltonian needs no orbital rotations.
        data = self.data._replace(h1mo=[[-1.0, 0.0], [0.0, 1.0]])
        state = impl.initialize_optimizer(data, [0.0], impl.OptimizerSettings())
        self.assertEqual(state.vqe_params, [0.0])
        self.assertAlmostEqual(state.curr_e, -2.0)
        restored = ptype_from_bytes(
            bytes_from_ptype(state, impl.PairUCCState), impl.PairUCCState
        )
        np.testing.assert_equal(impl.rehydrate(data, restored).h2mo, data.h2mo)
        self.assertEqual(restored, state)
        with redirect_stdout(StringIO()):
            step = impl.minimize_orbs_step(data, restored, 0, impl.OptimizerSettings())
            pair = impl.rehydrate(data, restored)
            pair.optimize_orbs_qk()
        self.assertTrue(step.converged)
        self.assertEqual(step.current_iteration, 0)
        self.assertAlmostEqual(pair.curr_e, -2.0)
        with self.assertRaises(ValueError):
            impl.initialize_optimizer(data, [], impl.OptimizerSettings())

    def test_runtime_nested_loops(self):
        async def run():
            # Isolate runtime assets/history from the application's database.
            with TemporaryDirectory() as directory:
                config = Path(directory) / "runtime.toml"
                config.write_text(
                    'default_storage_name = "file"\ndefault_executor_name = "subprocess"\n'
                    '[asset_storage.file]\ntype = "File"\n'
                    f'asset_dir = "{directory}/assets"\n'
                    '[executors.subprocess]\ntype = "Subprocess"\n'
                    'subprocess_storage_name = "file"\noutput_storage_name = "file"\n'
                    '[runtime_state]\ntype = "Sqlite"\nmemory = true\n'
                    f'[logging_config]\nlog_file = "{directory}/runtime.log"\n'
                    'log_format = "compact"\nlog_level = "warn"\n'
                    'service_name = "optimizer-test"\nservice_namespace = "tests"\n'
                )
                runtime = await new_from_config(load_runtime_config(config))
                with runtime:
                    parent = Graph(OptimizeAnsatzInputs, OptimizeAnsatzOutputs)
                    result = parent.eval(optimize_ansatz_qk(), parent.inputs)
                    workflow = await runtime.save_workflow(
                        None, parent.finish_with_outputs(result).data
                    )
                    data = self.data._replace(h1mo=[[-1.0, 0.0], [0.0, 1.0]])
                    settings = impl.OptimizerSettings(
                        maxiter_macro=2,
                        maxiter_amps=10,
                        amplitude_chunk_size=7,
                        maxiter_orbs=3,
                        orbital_chunk_size=2,
                    )
                    inputs = {
                        "data": data._asdict(),
                        "params": [0.0],
                        "settings": settings._asdict(),
                    }
                    run_id = await runtime.start_new_run(
                        workflow, {k: json.dumps(v).encode() for k, v in inputs.items()}
                    )
                    await runtime.wait_for(run_id, timeout=120)
                    output = await runtime.get_outputs(run_id)
                    self.assertAlmostEqual(output["energy"], -2.0, places=7)
                    self.assertTrue(output["converged"])
                    self.assertEqual(output["macro_iterations"], 1)
                    self.assertTrue(output["orbital_converged"])

                    # A second run exercises repeated macro and orbital bodies.
                    data = data._replace(h1mo=[[-1.0, 0.2], [0.2, 1.0]])
                    inputs = {
                        "data": data._asdict(),
                        "params": [0.6],
                        "settings": settings._replace(thresh_macro=1e-30)._asdict(),
                    }
                    run_id = await runtime.start_new_run(
                        workflow, {k: json.dumps(v).encode() for k, v in inputs.items()}
                    )
                    await runtime.wait_for(run_id, timeout=120)
                    output = await runtime.get_outputs(run_id)
                    self.assertEqual(output["macro_iterations"], 2)
                    raw = await runtime.get_raw_outputs(run_id)
                    state = ptype_from_bytes(raw["state"], impl.PairUCCState)
                    pair = impl.rehydrate(data, state)
                    self.assertAlmostEqual(
                        output["energy"], pair.expected_energy(), places=10
                    )
                    self.assertFalse(np.allclose(state.h1mo, data.h1mo))

        with patch.dict(
            os.environ, {"PATH": f"{ROOT / '.venv/bin'}:{os.environ['PATH']}"}
        ):
            asyncio.run(run())


if __name__ == "__main__":
    unittest.main()

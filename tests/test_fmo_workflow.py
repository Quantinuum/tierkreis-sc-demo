"""Connectivity, reduction, and mapped runtime checks for FMO2."""

import asyncio
import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
from fmo_vqe.examples import Example3Inputs, example_3
from fmo_vqe.fmo_graph import (
    FMO2Inputs,
    FMO2Outputs,
    fmo2_vqe,
    fragment_vqe,
    solve_fragments,
)
from pyscf.tools import fcidump
from runtime_support import run_graph
from tierkreis.builder import Graph
from tierkreis.data.graph import GraphData
from tierkreis.data.types import bytes_from_ptype, ptype_from_bytes
from tkr_fmo_puccd_worker_impl import impl

ROOT = Path(__file__).resolve().parents[1]


def result(identifier, monomers, energy, converged=True):
    return impl.FragmentResult(identifier, monomers, energy, 2, converged, False, True)


class FMOWorkflowTests(unittest.TestCase):
    def test_manifest_paths_are_relative_to_manifest(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "manifest.json"
            path.write_text(
                json.dumps(
                    {
                        "directory": "integrals",
                        "reference_revision": "informational",
                        "fragments": [
                            {"identifier": "a", "monomers": ["a"], "file": "a.dump"},
                            {"identifier": "b", "monomers": ["b"], "file": "b.dump"},
                            {
                                "identifier": "ab",
                                "monomers": ["a", "b"],
                                "file": "ab.dump",
                            },
                        ],
                    }
                )
            )
            fragments = impl.load_fmo_manifest(str(path))
            self.assertEqual([f.identifier for f in fragments], ["a", "b", "ab"])
            self.assertEqual(
                fragments[0].filepath, str(Path(directory) / "integrals/a.dump")
            )
        bundled = impl.load_fmo_manifest(str(ROOT / "examples/he4_manifest.json"))
        self.assertEqual(len(bundled), 10)
        self.assertTrue(all(Path(f.filepath).is_file() for f in bundled))
        self.assertEqual(bundled[4].monomers, ["m3", "m1"])

    def test_connectivity_validation(self):
        a = impl.FragmentSpec("a", ["a"], "a.dump")
        b = impl.FragmentSpec("b", ["b"], "b.dump")
        ab = impl.FragmentSpec("ab", ["a", "b"], "ab.dump")
        for fragments in (
            [],
            [a, a],
            [a._replace(identifier="")],
            [a._replace(monomers=["b"])],
            [a._replace(monomers=[])],
            [a, ab],
            [a, b, ab._replace(monomers=["a", "a"])],
            [a, b, ab, ab._replace(identifier="ba", monomers=["b", "a"])],
            [a, b, ab._replace(monomers=["a", "b", "c"])],
        ):
            with self.subTest(fragments=fragments), self.assertRaises(ValueError):
                impl.validate_fragments(fragments)
        # A selected subset of dimer pairs is allowed.
        self.assertEqual(impl.validate_fragments([ab, b, a]), [ab, b, a])
        self.assertEqual(impl.validate_fragments([a]), [a])

    def test_reduction_is_by_identity_and_keeps_nonconverged_energies(self):
        fragments = [
            result("a", ["a"], -2.0),
            result("b", ["b"], -3.0),
            result("c", ["c"], -4.0),
            result("ab", ["a", "b"], -5.1),
            result("bc", ["b", "c"], -7.2, False),
        ]
        for records in (fragments, list(reversed(fragments))):
            total = impl.aggregate_fmo2(records)
            self.assertAlmostEqual(total.energy, -9.3)
            self.assertFalse(total.all_converged)
        self.assertTrue(impl.aggregate_fmo2([fragments[0]]).all_converged)
        with self.assertRaises(ValueError):
            impl.aggregate_fmo2([fragments[-1]])

    def test_result_packing_preserves_diagnostics(self):
        fragment = impl.FragmentSpec("ab", ["a", "b"], "ab.dump")
        record = impl.pack_fragment_result(fragment, -5.1, 3, False, True, False)
        self.assertEqual(record.identifier, "ab")
        self.assertEqual(record.monomers, ["a", "b"])
        self.assertEqual(record.energy, -5.1)
        self.assertEqual(record.macro_iterations, 3)
        self.assertFalse(record.converged)
        self.assertTrue(record.amplitude_converged)
        self.assertFalse(record.orbital_converged)
        self.assertNotIn("state", record._fields)

    def test_graph_serialization_and_composition(self):
        for factory in (fragment_vqe, solve_fragments, fmo2_vqe, example_3):
            graph = factory().data
            restored = ptype_from_bytes(bytes_from_ptype(graph), GraphData)
            self.assertEqual(graph.graph_inputs, restored.graph_inputs)
        parent = Graph(FMO2Inputs, FMO2Outputs)
        output = parent.eval(fmo2_vqe(), parent.inputs)
        self.assertIsNotNone(parent.finish_with_outputs(output).data.graph_output_idx)
        graph = solve_fragments().data
        maps = [node for node in graph.nodes if node.type == "map"]
        self.assertEqual(len(maps), 1)
        self.assertEqual(set(maps[0].inputs), {"fragment", "settings"})

    def test_example_input_matches_optimizer_settings(self):
        inputs = json.loads((ROOT / "examples/example_3_He4_input.json").read_text())
        self.assertEqual(
            impl.OptimizerSettings(**inputs["settings"]), impl.OptimizerSettings()
        )
        self.assertTrue((ROOT / inputs["manifest"]).is_file())

    def test_manifest_map_optimizer_and_reduction_runtime(self):
        with TemporaryDirectory() as directory:
            path = Path(directory)
            # Three independent solves, with a dimer listed before its monomers.
            entries = []
            for name, monomers, enuc in (
                ("ab", ["a", "b"], 0.5),
                ("b", ["b"], 0.2),
                ("a", ["a"], 0.0),
            ):
                filename = f"{name}.dump"
                fcidump.from_integrals(
                    str(path / filename),
                    np.array([[-1.0, 0.2], [0.2, 1.0]]),
                    np.zeros((2, 2, 2, 2)),
                    2,
                    2,
                    nuc=enuc,
                )
                entries.append(
                    {"identifier": name, "monomers": monomers, "file": filename}
                )
            manifest = path / "manifest.json"
            manifest.write_text(json.dumps({"directory": ".", "fragments": entries}))
            settings = impl.OptimizerSettings(
                maxiter_macro=1,
                maxiter_amps=10,
                maxiter_orbs=2,
                amplitude_chunk_size=7,
                orbital_chunk_size=1,
                thresh_macro=1e-14,
            )
            parent = Graph(Example3Inputs, FMO2Outputs)
            output = parent.eval(example_3(), parent.inputs)
            inputs = {
                "manifest": json.dumps(str(manifest)).encode(),
                "settings": bytes_from_ptype(settings, impl.OptimizerSettings),
            }
            raw = asyncio.run(
                run_graph(parent.finish_with_outputs(output), inputs, directory)
            )
            records = ptype_from_bytes(
                raw["fragment_results"], list[impl.FragmentResult]
            )
            self.assertEqual([r.identifier for r in records], ["ab", "b", "a"])
            self.assertTrue(all(r.macro_iterations == 1 for r in records))
            self.assertTrue(all(not r.converged for r in records))
            self.assertTrue(all(not r.amplitude_converged for r in records))
            self.assertFalse(ptype_from_bytes(raw["all_converged"], bool))
            energies = {r.identifier: r.energy for r in records}
            expected = (
                energies["a"]
                + energies["b"]
                + (energies["ab"] - energies["a"] - energies["b"])
            )
            self.assertAlmostEqual(
                ptype_from_bytes(raw["energy"], float), expected, places=10
            )
            self.assertLess(energies["ab"], -1.5)

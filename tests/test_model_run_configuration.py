import ast
import configparser
import json
import logging
import os
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, call


ROOT = Path(__file__).resolve().parents[1]


def load_run_function(filename):
    """Load the model-run function from ``filename`` with mocked dependencies."""
    source = (ROOT / "processes" / filename).read_text(encoding="utf-8")
    module = ast.parse(source, filename=filename)
    function = next(
        node for node in module.body
        if isinstance(node, ast.FunctionDef) and node.name == "setupgwmodelandrun"
    )
    namespace = {
        "os": os,
        "copyfile": Mock(),
        "mkTempDir": Mock(return_value="work"),
        "setupModelRUNReferentie": Mock(return_value="reference.run"),
        "setupModelRUNscenario": Mock(return_value="scenario.run"),
        "setupModelRUNscenario_generic": Mock(return_value="scenario.run"),
        "create_drn_input": Mock(return_value={"cond_lst": []}),
        "adjustrivpackage_generic": Mock(return_value={}),
        "runModel": Mock(),
    }
    exec(compile(ast.Module(body=[function], type_ignores=[]), filename, "exec"), namespace)
    return namespace


def load_handler(filename, namespace):
    """Load and return ``filename``'s handler using the supplied ``namespace``."""
    source = (ROOT / "processes" / filename).read_text(encoding="utf-8")
    module = ast.parse(source, filename=filename)
    handler = next(
        node for node in module.body
        if isinstance(node, ast.FunctionDef) and node.name == "mainHandler"
    )
    exec(compile(ast.Module(body=[handler], type_ignores=[]), filename, "exec"), namespace)
    return namespace["mainHandler"]


class ModelRunConfigurationTests(unittest.TestCase):
    def setUp(self):
        """Create model sections with distinct executable and input paths."""
        self.cf = configparser.ConfigParser()
        self.cf.read_dict({
            "wps": {"tmp": "tmp"},
            "GeoServer": {"resultpath": "results", "wms_url": "wms"},
            "model34": {"modeldir": "model34", "exe": os.path.join("engine34", "model.exe"),
                        "bnd": os.path.join("boundary34", "ibound.idf"),
                        "license": os.path.join("license34", "accepted.txt"), "init": "model34_init.txt"},
            "model433": {"modeldir": "model433", "exe": os.path.join("engine433", "model.exe"),
                         "bnd": os.path.join("boundary433", "ibound.idf"),
                         "license": os.path.join("license433", "accepted.txt")},
        })

    def test_reference_and_scenario_use_selected_paths(self):
        """Check model-specific paths, templates and scenario counts."""
        extent = [[0, 0], [1, 1]]
        for filename in ("brl_digit.py", "brl_drainage.py", "brl_utils_imod.py"):
            for model in ("model34", "model433"):
                with self.subTest(filename=filename, model=model):
                    ns = load_run_function(filename)
                    run = ns["setupgwmodelandrun"]
                    if filename == "brl_digit.py":
                        run(self.cf, model, 45, "work", extent, False)
                        run(self.cf, model, 45, "work", extent, True, "inputs", 2)
                        scenario_template = "nhi_scenario_digit"
                        self.assertEqual(ns["setupModelRUNscenario"].call_args.args[4], 45)
                    elif filename == "brl_drainage.py":
                        run(self.cf, model, 3, extent, {}, {}, 50, True)
                        run(self.cf, model, 3, extent, {}, {}, 50, False)
                        scenario_template = "nhi_scenario_drains"
                        self.assertEqual(ns["setupModelRUNscenario"].call_args.args[2], 3)
                    else:
                        run(self.cf, model, "water", extent, [], None, True)
                        run(self.cf, model, "water", extent, [], None, False)
                        scenario_template = "nhi_scenario_watersystem"

                    suffix = "_nt" if os.name == "nt" else ""
                    ref_args = ns["setupModelRUNReferentie"].call_args.args
                    self.assertEqual(ref_args[2], os.path.join(model, f"nhi_referentie{suffix}.run"))
                    scenario = ns["setupModelRUNscenario_generic"] if filename == "brl_utils_imod.py" else ns["setupModelRUNscenario"]
                    scenario_args = scenario.call_args.args
                    template = scenario_args[4] if filename == "brl_drainage.py" else scenario_args[2]
                    self.assertEqual(template, os.path.join(model, f"{scenario_template}{suffix}.run"))
                    for key in ("exe", "bnd", "license"):
                        source = self.cf.get(model, key)
                        self.assertIn(call(source, os.path.join("work", os.path.basename(source))),
                                      ns["copyfile"].call_args_list)
                    self.assertEqual(ns["runModel"].call_count, 2)

    def test_copy_failure_stops_run(self):
        """Check that missing inputs prevent model execution."""
        for filename in ("brl_digit.py", "brl_drainage.py", "brl_utils_imod.py"):
            with self.subTest(filename=filename):
                ns = load_run_function(filename)
                ns["copyfile"].side_effect = FileNotFoundError("missing model file")
                run = ns["setupgwmodelandrun"]
                with self.assertRaises(FileNotFoundError):
                    if filename == "brl_digit.py":
                        run(self.cf, "model34", 54, "work", [], False)
                    elif filename == "brl_drainage.py":
                        run(self.cf, "model34", 3, [], {}, {}, 50, True)
                    else:
                        run(self.cf, "model34", "water", [], [], None, True)
                ns["runModel"].assert_not_called()

    def test_handlers_pass_init_settings_to_runs_and_output(self):
        """Check that handlers pass init settings to model runs and output."""
        config = configparser.ConfigParser()
        config.read_dict({"model34": {"nwel": "54", "nlayers": "7", "ndrn": "3",
                                      "buffer": "1000", "pathtopbots": "layers"}})
        feature = {"geometry": {}, "properties": {"area": 100, "layer": 2, "depth": 3, "outres": 50}}
        for filename in ("brl_digit.py", "brl_drainage.py", "brl_utils_imod.py"):
            with self.subTest(filename=filename):
                ns = load_run_function(filename)
                ns.update({
                    "read_config": Mock(return_value=self.cf),
                    "read_model_config": Mock(return_value=config),
                    "loguseractivity": Mock(),
                    "geojson": json,
                    "json": json,
                    "logging": logging,
                    "transformpolygon": Mock(return_value=[SimpleNamespace(bounds=(0, 0, 1, 1))]),
                    "createmodelextent": Mock(return_value=[[0, 0], [1, 1]]),
                    "definetotalextent_from_polylist": Mock(return_value=[[0, 0], [1, 1]]),
                    "definetotalextent": Mock(return_value=[[0, 0], [1, 1]]),
                    "deepenlake": Mock(return_value="inputs"),
                    "setupgwmodelandrun": Mock(side_effect=["reference", "scenario"]),
                    "handleoutput": Mock(return_value={}),
                    "defaultdict": __import__("collections").defaultdict,
                })
                handler = load_handler(filename, ns)
                if filename == "brl_utils_imod.py":
                    result = handler(self.cf, "{}", "water")
                else:
                    result = handler(json.dumps({"features": [feature]}))
                self.assertIsNotNone(result)
                if filename == "brl_drainage.py":
                    self.assertIsNotNone(json.loads(result))
                ns["read_model_config"].assert_called_once_with("model34_init.txt")
                self.assertEqual(ns["handleoutput"].call_args.args[0], 7)
                for run_call in ns["setupgwmodelandrun"].call_args_list:
                    self.assertEqual(run_call.args[1], "model34")
                    if filename == "brl_digit.py":
                        self.assertEqual(run_call.args[2], 54)
                    if filename == "brl_drainage.py":
                        self.assertEqual(run_call.args[2], 3)
                if filename == "brl_digit.py":
                    self.assertEqual(ns["deepenlake"].call_args.args[-2:], ("model34", "layers"))
                if filename == "brl_drainage.py":
                    self.assertEqual(ns["definetotalextent_from_polylist"].call_args.args[1], 1000)


if __name__ == "__main__":
    unittest.main()

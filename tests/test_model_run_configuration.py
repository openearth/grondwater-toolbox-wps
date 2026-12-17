import ast
import configparser
import importlib.util
import json
import logging
import math
import os
import re
from pathlib import Path, PureWindowsPath
from types import SimpleNamespace
import unittest
import tempfile
from unittest.mock import Mock, call


ROOT = Path(__file__).resolve().parents[1]


def load_river_functions(filename="brl_watersystem.py"):
    """Return river helpers and template writer from ``filename`` with mocked I/O."""
    source = (ROOT / "processes" / filename).read_text(encoding="utf-8")
    names = {"read_river_grid", "adjustrivpackage_generic",
             "setupModelRUNscenario_generic"}
    functions = [node for node in ast.parse(source).body
                 if isinstance(node, ast.FunctionDef) and node.name in names]
    namespace = {"os": os, "json": json, "math": math, "imod": Mock(),
                 "createpointer": Mock()}
    utils = ast.parse((ROOT / "processes" / "brl_utils.py").read_text(encoding="utf-8"))
    reader = next(node for node in utils.body
                  if isinstance(node, ast.FunctionDef) and node.name == "read_river_systems")
    exec(compile(ast.Module(body=[reader], type_ignores=[]), "brl_utils.py", "exec"), namespace)
    exec(compile(ast.Module(body=functions, type_ignores=[]),
                 filename, "exec"), namespace)
    return namespace


def river_config(systems, consistent=True):
    """Return a model init parser for the supplied ordered river systems."""
    config = configparser.ConfigParser()
    config.read_dict({"model": {"riv_systems": json.dumps(systems),
                               "riv_consistent": str(consistent)}})
    return config


def river_system(name="canal", prefix="h", layer=1):
    """Return a configurable river system with duplicate source basenames."""
    return {"name": name, "prefix": prefix, "layer": layer,
            **{variable: f"{variable}/shared.idf"
               for variable in ("cond", "stage", "rbot", "inf")}}


def river_block(text):
    """Return the RIV count and normalized entries from runfile ``text``."""
    lines = text.splitlines()
    start = next(index for index, line in enumerate(lines) if ",(riv)" in line.lower())
    count = int(lines[start].split(",")[0])
    entries = []
    for line in lines[start + 1:start + 1 + count * 4]:
        layer, factor, addition, path = line.split(",", 3)
        entries.append((int(layer), float(factor), float(addition),
                        path.strip().strip("'").replace("/", "\\")))
    return count, entries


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
                         "license": os.path.join("license433", "accepted.txt"), "init": "model433_init.txt"},
        })

    def test_explicit_init_filenames_are_preserved_on_both_platforms(self):
        """Read configured Windows/Linux init names without automatic renaming."""
        source = (ROOT / "processes" / "brl_utils.py").read_text(encoding="utf-8")
        function = next(node for node in ast.parse(source).body
                        if isinstance(node, ast.FunctionDef) and node.name == "read_model_config")
        for platform in ("nt", "posix"):
            namespace = {"configparser": configparser,
                         "os": SimpleNamespace(name=platform, path=os.path)}
            exec(compile(ast.Module(body=[function], type_ignores=[]),
                         "brl_utils.py", "exec"), namespace)
            for filename in ("model34_init.txt", "model34_lx_init.txt",
                             "model_lhm433_lx_init.txt"):
                with self.subTest(platform=platform, filename=filename):
                    with tempfile.TemporaryDirectory() as work:
                        path = Path(work) / filename
                        path.write_text("[selected]\nnlayers = 8\n", encoding="utf-8")
                        config = namespace["read_model_config"](str(path))
                        self.assertEqual(config.getint("selected", "nlayers"), 8)

    def test_linux_init_files_preserve_model_settings_and_relative_paths(self):
        """Keep Linux model properties and river mappings identical to Windows."""
        for folder, model, stem in (
                ("model", "model34", "model34"),
                ("model_lhm433", "model433", "model_lhm433")):
            with self.subTest(model=model):
                windows = configparser.ConfigParser()
                linux = configparser.ConfigParser()
                self.assertTrue(windows.read(ROOT / folder / f"{stem}_init.txt"))
                self.assertTrue(linux.read(ROOT / folder / f"{stem}_lx_init.txt"))
                self.assertEqual(dict(linux[model]), dict(windows[model]))
                systems = load_river_functions()["read_river_systems"](linux, model)
                for path in [linux.get(model, "pathtopbots")] + [
                        system[variable] for system in systems
                        for variable in ("cond", "stage", "rbot", "inf")]:
                    self.assertNotIn("\\", path)
                    self.assertFalse(os.path.isabs(path))

    def test_reference_and_scenario_use_selected_paths(self):
        """Check model-specific paths, templates and scenario counts."""
        extent = [[0, 0], [1, 1]]
        for filename in ("brl_digit.py", "brl_drainage.py", "brl_utils_imod.py", "brl_watersystem.py"):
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
                    elif filename == "brl_utils_imod.py":
                        run(self.cf, model, "water", extent, [], None, True)
                        run(self.cf, model, "water", extent, [], None, False)
                        scenario_template = "nhi_scenario_watersystem"
                    else:
                        cfm = configparser.ConfigParser()
                        run(self.cf, cfm, model, extent, {}, 50, True)
                        run(self.cf, cfm, model, extent, {}, 50, False)
                        scenario_template = "nhi_scenario_watersystem"
                        self.assertEqual(ns["adjustrivpackage_generic"].call_args.args[:2], (cfm, model))

                    suffix = "_nt" if os.name == "nt" else ""
                    ref_args = ns["setupModelRUNReferentie"].call_args.args
                    self.assertEqual(ref_args[2], os.path.join(model, f"nhi_referentie{suffix}.run"))
                    scenario = ns["setupModelRUNscenario_generic"] if filename in ("brl_utils_imod.py", "brl_watersystem.py") else ns["setupModelRUNscenario"]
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
        for filename in ("brl_digit.py", "brl_drainage.py", "brl_utils_imod.py", "brl_watersystem.py"):
            with self.subTest(filename=filename):
                ns = load_run_function(filename)
                ns["copyfile"].side_effect = FileNotFoundError("missing model file")
                run = ns["setupgwmodelandrun"]
                with self.assertRaises(FileNotFoundError):
                    if filename == "brl_digit.py":
                        run(self.cf, "model34", 54, "work", [], False)
                    elif filename == "brl_drainage.py":
                        run(self.cf, "model34", 3, [], {}, {}, 50, True)
                    elif filename == "brl_utils_imod.py":
                        run(self.cf, "model34", "water", [], [], None, True)
                    else:
                        run(self.cf, configparser.ConfigParser(), "model34", [], {}, 50, True)
                ns["runModel"].assert_not_called()

    def test_river_entries_use_model_configuration(self):
        """Check arbitrary systems, prefixes, layers and zero/missing measures."""
        namespace = load_river_functions()
        systems = [river_system("upper", "canal", 2), river_system("lower", "canal", 4),
                   river_system("source", None, 3)]
        result = namespace["adjustrivpackage_generic"](
            river_config(systems), "model", [], {7: {"canal_stageDiff": 0}, 9: {}},
            "work", "model433", "tmp", 50)
        self.assertEqual(result["rbot"], [
            f"{layer},1,0,model433\\rbot\\shared.idf" for layer in (2, 4, 3)])
        namespace["imod"].idf.open.assert_not_called()
        namespace["imod"].idf.write.assert_not_called()

    def test_local_river_blocks_match_reference_runs(self):
        """Compare generated counts, ordering, layers and paths to local models."""
        for folder, model, init in (
                ("model", "model34", "model34_init.txt"),
                ("model_lhm433", "model433", "model_lhm433_init.txt")):
            with self.subTest(model=model):
                directory = ROOT / folder
                reference = directory / "nhi_referentie_nt.run"
                if not reference.is_file():
                    self.skipTest("Local reference model data is not installed")
                config = configparser.ConfigParser()
                config.read(directory / init)
                namespace = load_river_functions()
                entries = namespace["adjustrivpackage_generic"](
                    config, model, [], {}, "work", str(directory), "tmp", 250)
                with tempfile.TemporaryDirectory() as work:
                    runfile = namespace["setupModelRUNscenario_generic"](
                        work, [[100, 200], [300, 400]],
                        directory / "nhi_scenario_watersystem_nt.run", entries)
                    self.assertEqual(river_block(Path(runfile).read_text()),
                                     river_block(reference.read_text()))
                namespace["imod"].idf.open.assert_not_called()

    def test_scenario_count_is_not_fixed_to_six(self):
        """Check both template consumers and platforms with a different system count."""
        namespace = load_river_functions()
        entries = namespace["adjustrivpackage_generic"](
            river_config([river_system()]), "model", [], {}, "work", "model", "tmp", 250)
        for filename in ("brl_watersystem.py", "brl_utils_imod.py"):
            for template in ("nhi_scenario_watersystem_nt.run", "nhi_scenario_watersystem.run"):
                with self.subTest(filename=filename, template=template):
                    writer = load_river_functions(filename)["setupModelRUNscenario_generic"]
                    with tempfile.TemporaryDirectory() as work:
                        runfile = writer(work, [[0, 0], [100, 100]],
                                         ROOT / "model" / template,
                                         {**entries, "both": entries["rbot"]})
                        count, block = river_block(Path(runfile).read_text())
                        self.assertEqual(count, 1)
                        self.assertEqual(len(block), 4)

    def test_invalid_river_config_and_measures_are_reported(self):
        """Reject malformed settings and nonnumeric or nonfinite increments."""
        namespace = load_river_functions()
        for systems in ([], {}, [river_system(layer=0)], [river_system(prefix="")],
                        [river_system(), river_system()], [{"name": "incomplete"}]):
            with self.subTest(systems=systems), self.assertRaises(ValueError):
                namespace["read_river_systems"](river_config(systems), "model")
        for value in (None, "invalid", "nan", float("inf")):
            with self.subTest(value=value), self.assertRaisesRegex(ValueError, "h_stageDiff"):
                namespace["adjustrivpackage_generic"](
                    river_config([river_system()]), "model", [],
                    {0: {"h_stageDiff": value}}, "work", "model", "tmp", 250)
        namespace["imod"].idf.open.assert_not_called()

    def test_handlers_pass_init_settings_to_runs_and_output(self):
        """Check that handlers pass init settings to model runs and output."""
        config = configparser.ConfigParser()
        config.read_dict({"model34": {"nwel": "54", "nlayers": "7", "ndrn": "3",
                                      "buffer": "1000", "pathtopbots": "layers"},
                          "model433": {"nwel": "45", "nlayers": "8", "ndrn": "4",
                                       "buffer": "2000", "pathtopbots": "TOPBOT"}})
        feature = {"geometry": {}, "properties": {"area": 100, "layer": 2, "depth": 3, "outres": 50, "extent": "invalid"}}
        for filename in ("brl_digit.py", "brl_drainage.py", "brl_utils_imod.py", "brl_watersystem.py"):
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
                model = "model34" if filename == "brl_utils_imod.py" else "model433"
                ns["read_model_config"].assert_called_once_with(f"{model}_init.txt")
                self.assertEqual(ns["handleoutput"].call_args.args[0], 7 if model == "model34" else 8)
                for run_call in ns["setupgwmodelandrun"].call_args_list:
                    if filename == "brl_watersystem.py":
                        self.assertIs(run_call.args[1], config)
                        self.assertEqual(run_call.args[2], model)
                    else:
                        self.assertEqual(run_call.args[1], model)
                    if filename == "brl_digit.py":
                        self.assertEqual(run_call.args[2], 45)
                    if filename == "brl_drainage.py":
                        self.assertEqual(run_call.args[2], 4)
                if filename == "brl_digit.py":
                    self.assertEqual(ns["deepenlake"].call_args.args[-2:], ("model433", config))
                if filename in ("brl_drainage.py", "brl_watersystem.py"):
                    self.assertEqual(ns["definetotalextent_from_polylist"].call_args.args[1], 2000)


class RiverGridAdjustmentTests(unittest.TestCase):
    def setUp(self):
        """Create small real xarray grids and mock only IDF I/O and rasterization."""
        import xarray as xr

        self.xr = xr
        self.namespace = load_river_functions()
        self.namespace["xr"] = xr
        self.grids = {
            variable: xr.DataArray([[value, value], [value, value]],
                                   dims=("y", "x"),
                                   coords={"y": [465, 455], "x": [105, 115]})
            for variable, value in (("cond", 2.), ("stage", 10.), ("rbot", 5.), ("inf", 0.5))
        }
        self.namespace["imod"].idf.open.side_effect = (
            lambda path: self.grids[Path(path).parent.name].copy(deep=True))
        self.namespace["imod"].util.spatial_reference.return_value = (10, 100, 120, -10, 450, 470)
        self.mask = xr.DataArray([[1., float("nan")], [float("nan"), float("nan")]],
                                 dims=("y", "x"), coords=self.grids["stage"].coords)
        self.namespace["createpointer"].return_value = self.mask

    def test_shared_prefix_modifies_any_number_of_layers_without_collisions(self):
        """Apply each physical variable to three systems, but not a null-prefix source."""
        systems = [river_system(f"river{layer}", "canal", layer) for layer in (1, 3, 5)]
        systems.append(river_system("wellen", None, 2))
        measures = {
            7: {"polygon": "area", "canal_stageDiff": 2, "canal_rbotDiff": -1,
                "canal_resisDiff": 10, "canal_infDiff": 0.25},
            8: {},
            9: {"canal_stageDiff": 0, "canal_resisDiff": 0},
        }
        result = self.namespace["adjustrivpackage_generic"](
            river_config(systems, False), "model", [], measures, "work", "model", "tmp", 10)
        writes = self.namespace["imod"].idf.write.call_args_list
        self.assertEqual(len(writes), 12)
        self.assertEqual(len({entry.args[0] for entry in writes}), 12)
        expected = {"cond": 12., "stage": 12., "rbot": 4., "inf": 0.75}
        for entry in writes:
            path, data = entry.args
            variable = Path(path).stem.rsplit("_", 1)[1]
            grid = self.grids[variable].copy(deep=True)
            grid[0, 0] = expected[variable]
            self.xr.testing.assert_equal(data, grid)
        for variable in expected:
            self.assertEqual(result[variable][-1], f"2,1,0,model\\{variable}\\shared.idf")
        self.namespace["createpointer"].assert_called_with("area", [(100, 450), (120, 470)], 10)
        self.assertNotIn("h1_stageDiff", measures[7])

    def test_consistency_checks_change_only_the_measured_cells(self):
        """Clamp conductance, stage and bottom while preserving unmodified inputs."""
        for properties, expected in (
                ({"h_resisDiff": -10}, {"cond": 0.}),
                ({"h_stageDiff": -20}, {"stage": 5.}),
                ({"h_rbotDiff": 20}, {"rbot": 10.}),
                ({"h_stageDiff": -20, "h_rbotDiff": 1}, {"stage": 6., "rbot": 6.})):
            with self.subTest(properties=properties):
                self.namespace["imod"].idf.write.reset_mock()
                self.namespace["adjustrivpackage_generic"](
                    river_config([river_system()]), "model", [],
                    {0: {"polygon": "area", **properties}, 1: {}},
                    "work", "model", "tmp", 10)
                writes = self.namespace["imod"].idf.write.call_args_list
                self.assertEqual(len(writes), len(expected))
                for entry in writes:
                    path, data = entry.args
                    variable = Path(path).stem.rsplit("_", 1)[1]
                    grid = self.grids[variable].copy(deep=True)
                    grid[0, 0] = expected[variable]
                    self.xr.testing.assert_equal(data, grid)

    def test_grid_layer_handling_and_read_errors(self):
        """Accept singleton layers, reject multiple layers and propagate I/O errors."""
        reader = self.namespace["read_river_grid"]
        self.namespace["imod"].idf.open.side_effect = None
        self.namespace["imod"].idf.open.return_value = self.grids["stage"].expand_dims(layer=[3])
        self.xr.testing.assert_equal(reader("grid.idf"), self.grids["stage"])
        self.namespace["imod"].idf.open.return_value = self.xr.concat(
            [self.grids["stage"], self.grids["stage"]], dim="layer")
        with self.assertRaises(ValueError):
            reader("grid.idf")
        self.namespace["imod"].idf.open.side_effect = OSError("unreadable IDF")
        with self.assertRaisesRegex(OSError, "unreadable IDF"):
            reader("grid.idf")


class DigitInputConfigurationTests(unittest.TestCase):
    def test_configured_inputs_and_outputs_for_both_models(self):
        import numpy as np
        import xarray as xr

        source = (ROOT / "processes" / "brl_utils_digit.py").read_text(encoding="utf-8")
        functions = [node for node in ast.parse(source).body
                     if isinstance(node, ast.FunctionDef) and node.name in
                     ("collapseLayers", "digit_relative_path", "deepenlake")]
        ns = load_river_functions()
        ns.update({"xr": xr, "np": np, "os": os, "re": re, "Path": Path,
                   "PureWindowsPath": PureWindowsPath, "json": json,
                   "shapefiletowkt": lambda polygon: polygon,
                   "K_AQUIFER": 1.0, "ENTRY_RESISTANCE": 1.0})
        exec(compile(ast.Module(body=functions, type_ignores=[]), "brl_utils_digit.py", "exec"), ns)

        for folder, model, stem, count in (("model", "model34", "model34", 6),
                                          ("model_lhm433", "model433", "model_lhm433", 7)):
            for suffix in ("_init.txt", "_lx_init.txt"):
                with self.subTest(model=model, init=suffix), tempfile.TemporaryDirectory() as work:
                    cfm = configparser.ConfigParser()
                    cfm.read(ROOT / folder / f"{stem}{suffix}")
                    cf = configparser.ConfigParser()
                    cf.read_dict({model: {"modeldir": str(ROOT / folder)}})
                    coords = {"y": [10.0, 0.0], "x": [0.0, 10.0]}
                    def grid(value):
                        return xr.DataArray(np.full((2, 2), value, dtype=float), dims=("y", "x"), coords=coords)
                    top = xr.concat([grid(90 - i * 10) for i in range(count)],
                                    dim=xr.IndexVariable("layer", range(1, count + 1)))
                    bottom = top - 5
                    c = xr.concat([grid(10) for _ in range(count)],
                                  dim=xr.IndexVariable("layer", range(1, count + 1)))
                    c_path = cfm.get(model, "digit_c_path")
                    systems = {s["name"]: s for s in ns["read_river_systems"](cfm, model)}
                    selected = [systems[name] for name in json.loads(cfm.get(model, "digit_river_systems"))]
                    for layer in range(1, count + 1):
                        self.assertTrue((ROOT / folder / c_path.format(layer=layer)).is_file())
                    for system in selected:
                        self.assertTrue((ROOT / folder / system["rbot"]).is_file())
                    expected_bottoms = [os.path.join(str(ROOT / folder), s["rbot"].replace("/", os.sep))
                                        for s in selected]

                    def open_grid(path, pattern=None):
                        if "TOP_SDL*" in str(path):
                            return top
                        if "BOT_SDL*" in str(path):
                            return bottom
                        if "*AHN*" in str(path):
                            return grid(100)
                        if str(path) == os.path.join(str(ROOT / folder), c_path.replace("{layer}", "*").replace("/", os.sep)):
                            self.assertEqual(pattern, cfm.get(model, "digit_c_pattern"))
                            return c
                        if str(path) in expected_bottoms:
                            return grid(95)
                        raise AssertionError(f"Unexpected input: {path}")

                    ns["imod"].reset_mock()
                    ns["imod"].idf.open.side_effect = open_grid
                    ns["imod"].prepare.rasterize.return_value = grid(1)
                    self.assertEqual(ns["deepenlake"](cf, "polygon", 1, work, model, cfm), work)
                    reads = [str(entry.args[0]) for entry in ns["imod"].idf.open.call_args_list]
                    for path in expected_bottoms:
                        self.assertIn(path, reads)
                    outputs = {str(entry.args[0]) for entry in ns["imod"].idf.write.call_args_list}
                    expected_outputs = {str(Path(work) / c_path.format(layer=layer))
                                        for layer in range(1, count + 1)}
                    expected_outputs.update(str(Path(work) / s["rbot"]) for s in selected)
                    self.assertEqual(outputs, expected_outputs)
                    for template in ("nhi_scenario_digit.run", "nhi_scenario_digit_nt.run"):
                        text = (ROOT / folder / template).read_text(encoding="utf-8").lower()
                        for path in expected_outputs:
                            relative = str(Path(path).relative_to(work)).replace("/", "\\").lower()
                            self.assertIn(relative, text)

                    ns["imod"].idf.write.reset_mock()
                    cfm.set(model, "digit_river_systems", '["missing"]')
                    with self.assertRaisesRegex(ValueError, "unknown system"):
                        ns["deepenlake"](cf, "polygon", 1, work, model, cfm)
                    ns["imod"].idf.write.assert_not_called()
                    cfm.set(model, "digit_river_systems", json.dumps([s["name"] for s in selected]))
                    c = c.assign_coords(layer=range(2, count + 2))
                    with self.assertRaisesRegex(ValueError, "layers do not match"):
                        ns["deepenlake"](cf, "polygon", 1, work, model, cfm)
                    ns["imod"].idf.write.assert_not_called()

    def test_digit_paths_cannot_escape_scenario_directory(self):
        source = (ROOT / "processes" / "brl_utils_digit.py").read_text(encoding="utf-8")
        function = next(node for node in ast.parse(source).body
                        if isinstance(node, ast.FunctionDef) and node.name == "digit_relative_path")
        ns = {"Path": Path, "PureWindowsPath": PureWindowsPath, "os": os}
        exec(compile(ast.Module(body=[function], type_ignores=[]), "brl_utils_digit.py", "exec"), ns)
        for path in ("../input.idf", "C:\\input.idf", "/input.idf", "folder/*.idf"):
            with self.subTest(path=path), self.assertRaises(ValueError):
                ns["digit_relative_path"](path)


class ModelProfileErrorHandlingTests(unittest.TestCase):
    def setUp(self):
        base = configparser.ConfigParser()
        base.read_dict({"model34": {"modeldir": str(ROOT / "model"), "init": "init.txt"}})
        model = configparser.ConfigParser()
        model.read_dict({"model34": {"pathtopbots": "lagenmodel"}})
        self.readtopbots = Mock()
        self.namespace = {
            "os": os, "json": json, "geojson": json,
            "read_config": Mock(return_value=base),
            "read_model_config": Mock(return_value=model),
            "loguseractivity": Mock(),
            "transformpointcoords": Mock(return_value=(10, 20)),
            "readtopbots": self.readtopbots,
        }
        self.main_handler = load_handler("brl_modelprofile.py", self.namespace)
        source = (ROOT / "processes" / "brl_wps_modelprofile.py").read_text(encoding="utf-8")
        process_class = next(node for node in ast.parse(source).body
                             if isinstance(node, ast.ClassDef) and node.name == "WpsBRLmodelprofile")
        handler = next(node for node in process_class.body
                       if isinstance(node, ast.FunctionDef) and node.name == "_handler")
        wps_namespace = {"json": json, "mainHandler": self.main_handler}
        exec(compile(ast.Module(body=[handler], type_ignores=[]),
                     "brl_wps_modelprofile.py", "exec"), wps_namespace)
        self.wps_handler = wps_namespace["_handler"]
        point = json.dumps({"type": "FeatureCollection", "features": [
            {"type": "Feature", "geometry": {"type": "Point", "coordinates": [5, 52]}}]})
        self.request = SimpleNamespace(inputs={"geojson_point": [SimpleNamespace(data=point)]})
        self.response = SimpleNamespace(outputs={"output_json": SimpleNamespace(data=None)})

    def test_raster_errors_reach_wps_handler(self):
        self.readtopbots.side_effect = OSError("unreadable IDF")
        self.wps_handler(None, self.request, self.response)
        self.assertEqual(json.loads(self.response.outputs["output_json"].data),
                         {"errMsg": "ERROR: unreadable IDF"})

    def test_sorting_errors_reach_wps_handler(self):
        self.readtopbots.return_value = {"top": 1.0, "bottom": "invalid"}
        self.wps_handler(None, self.request, self.response)
        self.assertIn("errMsg", json.loads(self.response.outputs["output_json"].data))

    def test_successful_output_remains_unchanged(self):
        self.readtopbots.return_value = {"bottom": 1.0, "top": 2.0}
        self.wps_handler(None, self.request, self.response)
        result = json.loads(json.loads(self.response.outputs["output_json"].data))
        self.assertEqual(list(result.items()), [("top", 2.0), ("bottom", 1.0)])

    def test_invalid_geojson_reports_input_error(self):
        valid_feature = {"type": "Feature", "geometry": {
            "type": "Point", "coordinates": [5, 52]}}
        cases = [
            ("{", "JSON"),
            (json.dumps(None), "FeatureCollection"),
            (json.dumps({"type": "Point", "features": [valid_feature]}), "FeatureCollection"),
            (json.dumps({"type": "FeatureCollection", "features": []}), "feature"),
            (json.dumps({"type": "FeatureCollection", "features": [None]}), "Feature"),
        ]
        for geometry in (None, {}, {"type": "Polygon", "coordinates": []}):
            cases.append((json.dumps({"type": "FeatureCollection", "features": [
                {"type": "Feature", "geometry": geometry}]}), "Point"))
        for coordinates in (None, [], [5], [5, 52, 1], ["5", 52], [True, 52],
                            [float("nan"), 52], [5, float("inf")],
                            [181, 52], [5, -91]):
            cases.append((json.dumps({"type": "FeatureCollection", "features": [
                {"type": "Feature", "geometry": {"type": "Point",
                                                   "coordinates": coordinates}}]}), "coordinaten"))
        for point, message in cases:
            with self.subTest(point=point):
                self.request.inputs["geojson_point"][0].data = point
                self.wps_handler(None, self.request, self.response)
                result = json.loads(self.response.outputs["output_json"].data)
                self.assertIn(message, result["errMsg"])
                self.readtopbots.assert_not_called()
                self.namespace["transformpointcoords"].assert_not_called()

    @unittest.skipUnless(importlib.util.find_spec("pyproj"), "pyproj is not installed")
    def test_known_wgs84_point_transforms_to_rd(self):
        source = (ROOT / "processes" / "brl_utils_vector.py").read_text(encoding="utf-8")
        transform = next(node for node in ast.parse(source).body
                         if isinstance(node, ast.FunctionDef) and node.name == "transformpointcoords")
        namespace = {}
        exec(compile(ast.Module(body=[transform], type_ignores=[]),
                     "brl_utils_vector.py", "exec"), namespace)
        self.namespace["transformpointcoords"] = namespace["transformpointcoords"]
        self.readtopbots.return_value = {"top": 2.0}
        self.request.inputs["geojson_point"][0].data = json.dumps({
            "type": "FeatureCollection", "features": [{"type": "Feature",
                "geometry": {"type": "Point", "coordinates": [5.38720621, 52.1551744]}}]})
        self.wps_handler(None, self.request, self.response)
        _, xrd, yrd = self.readtopbots.call_args.args
        self.assertAlmostEqual(xrd, 155000, delta=2)
        self.assertAlmostEqual(yrd, 463000, delta=2)


if __name__ == "__main__":
    unittest.main()

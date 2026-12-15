import configparser
import json
import os
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from processes import brl_abstraction


class AbstractionConfigurationTests(unittest.TestCase):
    def setUp(self):
        """Create base configurations shared by the abstraction tests."""
        self.base = configparser.ConfigParser()
        self.base.read_dict({
            "model34": {"modeldir": "model34_dir", "exe": "bin34/model.exe",
                        "license": "license34.txt", "init": "model34_init.txt"},
            "model433": {"modeldir": "model433_dir", "exe": "bin433/model.exe",
                         "license": "license433.txt", "init": "model433_init.txt"},
            "wps": {"tmp": "tmp"},
            "GeoServer": {"resultpath": "results", "wms_url": "wms"},
        })

    def test_runs_use_selected_model_and_well_count(self):
        """Check model-specific file paths, templates and scenario well counts."""
        for model, nwel in (("model34", 54), ("model433", 45)):
            with self.subTest(model=model), \
                 patch.object(brl_abstraction, "copyfile") as copyfile, \
                 patch.object(brl_abstraction.os.path, "isfile", return_value=False), \
                 patch.object(brl_abstraction, "setupModelRUNscenario", return_value="scenario.run") as scenario, \
                 patch.object(brl_abstraction, "setupModelRUNReferentie", return_value="reference.run") as reference, \
                 patch.object(brl_abstraction, "runModel") as run:
                extent = [[0, 0], [1, 1]]
                brl_abstraction.setupgwmodelandrun(self.base, model, nwel, "work", extent, 50)
                brl_abstraction.setupgwmodelandrun(self.base, model, nwel, "work", extent, 50, "well.ipf", 2)

                suffix = "_nt" if os.name == "nt" else ""
                self.assertEqual(reference.call_args.args[2], os.path.join(
                    self.base.get(model, "modeldir"), f"nhi_referentie{suffix}.run"))
                self.assertEqual(scenario.call_args.args[2:4], (
                    os.path.join(self.base.get(model, "modeldir"), f"nhi_scenario_wells{suffix}.run"),
                    nwel,
                ))
                copyfile.assert_any_call(self.base.get(model, "exe"), os.path.join("work", "model.exe"))
                copyfile.assert_any_call(
                    os.path.join(os.path.dirname(self.base.get(model, "exe")), self.base.get(model, "license")),
                    os.path.join("work", self.base.get(model, "license")),
                )
                self.assertEqual(run.call_count, 2)

    def test_handler_reads_model_specific_counts(self):
        """Check that the handler forwards configured well and layer counts."""
        model_config = configparser.ConfigParser()
        model_config.read_dict({"model34": {"nwel": "54", "nlayers": "7"}})
        point = {"features": [{"geometry": {"coordinates": [5, 52]}, "properties": {
            "area": 1000, "layer": 2, "outres": 50, "abstraction": 10}}]}
        extent = SimpleNamespace(bounds=(0, 0, 100, 100))
        with patch.object(brl_abstraction, "read_config", return_value=self.base), \
             patch.object(brl_abstraction, "read_model_config", return_value=model_config) as read_model, \
             patch.object(brl_abstraction, "loguseractivity"), \
             patch.object(brl_abstraction, "transformpointcoords", return_value=(10, 20)), \
             patch.object(brl_abstraction, "Point"), \
             patch.object(brl_abstraction, "shape", return_value=SimpleNamespace(buffer=lambda *a, **k: extent)), \
             patch.object(brl_abstraction, "roundCoords", side_effect=lambda x, y, _: (x, y)), \
             patch.object(brl_abstraction, "mkTempDir", side_effect=["reference", "scenario"]), \
             patch.object(brl_abstraction, "createIPF", return_value="well.ipf"), \
             patch.object(brl_abstraction, "setupgwmodelandrun") as run, \
             patch.object(brl_abstraction, "handleoutput", return_value={}) as output:
            result = json.loads(brl_abstraction.mainHandler(json.dumps(point)))

        read_model.assert_called_once_with("model34_init.txt")
        self.assertEqual([call.args[1:3] for call in run.call_args_list], [("model34", 54)] * 2)
        self.assertEqual(output.call_args.args[0], 7)
        self.assertEqual(result[0]["folder"], "basisdata")


if __name__ == "__main__":
    unittest.main()

# -*- coding: utf-8 -*-
# Copyright notice
#   --------------------------------------------------------------------
#   Copyright (C) 2025, 2026 Deltares
#       Gerrit Hendriksen/Jarno Verkaik/Peter Vermeulen
#       gerrit.hendriksen@deltares.nl/jarno.verkaik@deltares.nl/peter.vermeulen@deltares.nl
#
#   This library is free software: you can redistribute it and/or modify
#   it under the terms of the GNU General Public License as published by
#   the Free Software Foundation, either version 3 of the License, or
#   (at your option) any later version.
#
#   This library is distributed in the hope that it will be useful,
#   but WITHOUT ANY WARRANTY; without even the implied warranty of
#   MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
#   GNU General Public License for more details.
#
#   You should have received a copy of the GNU General Public License
#   along with this library.  If not, see <http://www.gnu.org/licenses/>.
#   --------------------------------------------------------------------
#
# This tool is part of <a href="http://www.OpenEarth.eu">OpenEarthTools</a>.
# OpenEarthTools is an online collaboration to share and manage data and
# programming tools in an open source, version controlled environment.
# Sign up to recieve regular updates of this function, and to contribute
# your own tools.

# $HeadURL: https://svn.oss.deltares.nl/repos/openearthtools/trunk/python/applications/wps/brl_modelling/processes/brl_watersystem.py $
# $Keywords: $

# system packages
import os
import json
import math
import subprocess
import tempfile
from shutil import copyfile
import string
import time
from random import choice, randint
from unittest import result
from collections import defaultdict

# conda packages
import rasterio
import xarray
import geojson

# third party
import imod
import xarray as xr

import logging
LOGGER= logging.getLogger("PYWPS")


# local scripts
from processes.brl_utils import write_output, read_config, read_model_config, loguseractivity
from processes.brl_utils_vector import createpointer, createmodelextent_multiple, definetotalextent_from_polylist, transformpolygon
from processes.brl_utils_geoserver import load2geoserver, handleoutput


def createrandstring():
    """Return a random string of 8 to 14 ASCII letters."""
    allchar = string.ascii_letters
    randstr = "".join(choice(allchar) for x in range(randint(8, 14)))
    return randstr


def mkTempDir(tmpdir):
    """Create and return a randomly named directory inside ``tmpdir``."""
    # Temporary folder setup, because of permission issues this alternative has been created
    # modeldir=tempfile.mkdtemp()
    foldername = createrandstring().lower()
    modeltmpdir = os.path.join(tmpdir, foldername)
    os.makedirs(modeltmpdir)
    return modeltmpdir


def setupModelRUNscenario(modeltmpdir, modelextent, template_run):
    """Write a scenario runfile and return its path.

    Args:
        modeltmpdir: Output directory and scenario input location.
        modelextent: Lower-left and upper-right coordinates.
        template_run: Path to the runfile template.
    """
    # Read template
    print("template scenariorunfile exists:", os.path.isfile(template_run))
    # template_run = r"D:\projecten\datamanagement\rws\BasisRivierbodemLigging\wps_brl_modelling\model\nhi_template_nt.run"
    with open(template_run, "r") as myfile:
        data = myfile.read()
    print("modelextent:", modelextent)
    modeltmpdirw=modeltmpdir.replace('/','\\')
    print("modeltmpdirw", modeltmpdirw)
    #data = data.format(outputfolder=modeltmpdir,
    data = data.format(
        x0=str(modelextent[0][0]),
        y0=str(modelextent[0][1]),
        x1=str(modelextent[1][0]),
        y1=str(modelextent[1][1]),
        f=modeltmpdirw,
    )

    # Write run file
    runfile = os.path.join(modeltmpdir, "imod.run")
    print("runfile for scenario calculation: ", runfile)
    with open(runfile, "w") as runf:
        runf.write("%s" % data)
    return runfile


def setupModelRUNscenario_generic(modeltmpdir, modelextent, template_run, rfDict):
    """Write a water-system scenario runfile and return its path.

    Args:
        modeltmpdir: Directory for the generated runfile.
        modelextent: Lower-left and upper-right model coordinates.
        template_run: Path to the runfile template.
        rfDict: River conductance, stage, bottom and infiltration entries.
    """
    # Read template

    # template_run = r"D:\projecten\datamanagement\rws\BasisRivierbodemLigging\wps_brl_modelling\model\nhi_template_nt.run"
    with open(template_run, "r") as myfile:
        data = myfile.read()
    modeltmpdirw=modeltmpdir.replace('/','\\')
    data = data.format(outputfolder=modeltmpdirw,
    #data = data.format(
        x0=str(modelextent[0][0]),
        y0=str(modelextent[0][1]),
        x1=str(modelextent[1][0]),
        y1=str(modelextent[1][1]),
        nriv=len(rfDict['cond']),
        rivcond="\n".join(rfDict['cond']),
        rivstage="\n".join(rfDict['stage']),
        rivboth="\n".join(rfDict['rbot']),
        rivinf="\n".join(rfDict['inf']),
    )

    # Write run file
    runfile = os.path.join(modeltmpdir, "imod.run")
    print("runfile for scenario calculation: ", runfile)
    with open(runfile, "w") as runf:
        runf.write("%s" % data)
    return runfile


def setupModelRUNReferentie(modeltmpdir, modelextent, template_run, outres):
    """Write a reference runfile and return its path.

    Args:
        modeltmpdir: Directory for the generated runfile.
        modelextent: Lower-left and upper-right model coordinates.
        template_run: Path to the runfile template.
        outres: Output grid resolution.
    """
    # Read template
    with open(template_run, "r") as myfile:
        data = myfile.read()

    # Override configuration (point + margin)
    # data = data.format(outputfolder=modeltmpdir,
    print("brl_utils_imod - setupModelRUNReferentie", modelextent)
    data = data.format(
        outputfolder=modeltmpdir,
        outres = str(outres),
        x0=str(modelextent[0][0]),
        y0=str(modelextent[0][1]),
        x1=str(modelextent[1][0]),
        y1=str(modelextent[1][1]),
    )

    # Write run file
    runfile = os.path.join(modeltmpdir, "imod.run")
    print("runfile: ", runfile)
    with open(runfile, "w") as runf:
        runf.write("%s" % data)
    return runfile

def runModel(exe, runfile):
    """Run executable ``exe`` with ``runfile`` and return None."""
    currentdir = os.getcwd()
    print("currentdir:", currentdir)
    if os.name != "nt":
        args = ["chmod", "+x", exe]
        subprocess.run(args)
    args = [os.path.join(exe), os.path.join(runfile)]
    print("args: ", args)
    os.chdir(os.path.dirname(exe))
    process = subprocess.run(args, shell=False, check=True)
    print("done:", process.returncode, process.stdout, process.stderr)
    os.chdir(currentdir)


def read_river_systems(cfm, model):
    """Return the ordered river systems from a model init section.

    Args:
        cfm: ConfigParser containing a JSON ``riv_systems`` list.
        model: Section name containing the river configuration.

    Returns:
        Validated system dictionaries with layer, measure prefix and IDF paths.

    Raises:
        ValueError: If the list or a required system setting is invalid.
    """
    systems = json.loads(cfm.get(model, "riv_systems"))
    if not isinstance(systems, list) or not systems:
        raise ValueError(f"{model}: riv_systems must be a non-empty JSON list")
    names = set()
    for index, system in enumerate(systems):
        context = f"{model}: riv_systems[{index}]"
        if not isinstance(system, dict):
            raise ValueError(f"{context} must be an object")
        for key in ("name", "cond", "stage", "rbot", "inf"):
            if not isinstance(system.get(key), str) or not system[key].strip():
                raise ValueError(f"{context}: {key} must be a non-empty string")
        if system["name"] in names:
            raise ValueError(f"{context}: duplicate name {system['name']!r}")
        names.add(system["name"])
        if type(system.get("layer")) is not int or system["layer"] < 1:
            raise ValueError(f"{context}: layer must be a positive integer")
        if "prefix" not in system or (system["prefix"] is not None and
                (not isinstance(system["prefix"], str) or not system["prefix"].strip())):
            raise ValueError(f"{context}: prefix must be a non-empty string or null")
    return systems


def read_river_grid(path):
    """Read an IDF at ``path`` and return its grid without a singleton layer.

    Raises:
        ValueError: If the IDF contains multiple layers.
    """
    data = imod.idf.open(path)
    if "layer" in data.dims:
        data = data.squeeze("layer", drop=True)
    return data


def adjustrivpackage_generic(cfm, model, extent, measDict, modeltmpdir, modeldir, tmpdir, outres):
    """Adjust river inputs for measures and prepare scenario runfile entries.

    Args:
        cfm: Model ConfigParser containing river system settings.
        model: Model section name.
        extent: Lower-left and upper-right model coordinates.
        measDict: Indexed measure properties and polygons.
        modeltmpdir: Directory for modified IDFs.
        modeldir: Directory containing original model inputs.
        tmpdir: Temporary directory.
        outres: Output cell size used for resistance-to-conductance increments.

    Returns:
        Dictionary of runfile entries keyed by river input variable.
    """
    systems = read_river_systems(cfm, model)
    riv_consistent = cfm.getboolean(model, "riv_consistent")
    variables = {"cond": "resisDiff", "stage": "stageDiff",
                 "rbot": "rbotDiff", "inf": "infDiff"}
    rfDict = {variable: [] for variable in variables}
    for index, system in enumerate(systems):
        paths = {variable: os.path.join(modeldir, system[variable].replace("\\", os.sep).replace("/", os.sep))
                 for variable in variables}
        grids = {}
        masks = {}
        for variable, suffix in variables.items():
            changes = {}
            if system["prefix"] is not None:
                key = f"{system['prefix']}_{suffix}"
                for ipoly, measure in measDict.items():
                    if key not in measure:
                        continue
                    try:
                        value = float(measure[key])
                    except (TypeError, ValueError) as error:
                        raise ValueError(f"{model}: measure {ipoly}, {key} must be numeric") from error
                    if not math.isfinite(value):
                        raise ValueError(f"{model}: measure {ipoly}, {key} must be finite")
                    if value != 0:
                        changes[ipoly] = outres * outres / value if variable == "cond" else value
            if not changes:
                continue
            data = read_river_grid(paths[variable])
            dx, xmin, xmax, dy, ymin, ymax = imod.util.spatial_reference(data)
            masks[variable] = []
            for ipoly, value in changes.items():
                pointer = createpointer(measDict[ipoly]["polygon"], [(xmin, ymin), (xmax, ymax)], dx)
                mask = pointer.notnull()
                masks[variable].append(mask)
                data = xr.where(mask, data + value, data)
            grids[variable] = data

        if riv_consistent:
            if "cond" in masks:
                for mask in masks["cond"]:
                    grids["cond"] = xr.where(mask & (grids["cond"] < 0), 0, grids["cond"])
            if "stage" in masks or "rbot" in masks:
                for variable in ("stage", "rbot"):
                    if variable not in grids:
                        grids[variable] = read_river_grid(paths[variable])
                for mask in masks.get("stage", []):
                    grids["stage"] = xr.where(mask & (grids["stage"] < grids["rbot"]),
                                             grids["rbot"], grids["stage"])
                for mask in masks.get("rbot", []):
                    grids["rbot"] = xr.where(mask & (grids["rbot"] > grids["stage"]),
                                            grids["stage"], grids["rbot"])

        for variable in variables:
            if variable in masks:
                paths[variable] = os.path.join(modeltmpdir, f"riv_{index}_{variable}.idf")
                imod.idf.write(paths[variable], grids[variable])
            path = paths[variable].replace(os.sep, "\\")
            rfDict[variable].append(f"{system['layer']},1,0,{path}")
    return rfDict

def setupgwmodelandrun(cf, cfm, model, extent, measDict, outres, scen0):
    """Prepare and run a reference or water-system scenario.

    Args:
        cf: Base ConfigParser containing model paths and temporary directory.
        cfm: Model ConfigParser containing river system settings.
        model: Model section name.
        extent: Lower-left and upper-right model coordinates.
        measDict: Indexed measure properties and polygons.
        outres: Output grid resolution.
        scen0: True for the reference run; False for the scenario.

    Returns:
        Path to the model's temporary output directory.
    """
    tmpdir = cf.get("wps", "tmp")
    rfPref = 'nhi_scenario_watersystem'
   
    # get the directory from the config file where the template is stored
    modeldir = cf.get(model, "modeldir")
    if os.name == "nt":
        if scen0:
            template_run = os.path.join(modeldir, "nhi_referentie_nt.run")
            print('reference runfile', template_run)
        else:
            template_run = os.path.join(modeldir, f"{rfPref}_nt.run")
            print('scenario runfile',template_run)
    else:
        if scen0:
            template_run = os.path.join(modeldir, "nhi_referentie.run")
        else:
            template_run = os.path.join(modeldir, f"{rfPref}.run")

    # make new temp dir where runfile and modeloutput is stored
    modeltmpdir = mkTempDir(tmpdir)

    # modeltmpdir = r'C:\Users\hendrik_gt\AppData\Local\Temp\tmp4p112xlp'
    # to make sure imodflow creates output in the target dir, copy de exe and ibound_l1.idf to the modeltmpdir.
    lstfiles = [cf.get(model, "exe"), cf.get(model, "bnd"), cf.get(model, "license")]
    sp = os.path.dirname(lstfiles[0])
    # copy the exe to modeltmpdir
    exe = os.path.join(modeltmpdir, os.path.basename(lstfiles[0]))

    # in case testing on Windows OS, you need fmpich2.dll in de model.exe path
    lstdll = ["fmpich2.dll", "mpich2mpi.dll", "mpich2nemesis.dll", "netcdf.dll"]
    if os.name == "nt":
        for dll in lstdll:
            if os.path.isfile(os.path.join(sp, dll)):
                copyfile(os.path.join(sp, dll), os.path.join(modeltmpdir, dll))
            else:
                print("not able to copy ", dll)

    for f in lstfiles:
        copyfile(f, os.path.join(modeltmpdir, os.path.basename(f)))
    # the function setupModelRUN creates a runfile based on the given parameters, extent and factor of change
    if scen0:
        print("brl_utils_imod - preparing scen0")
        runfile = setupModelRUNReferentie(modeltmpdir, extent, template_run, outres)
    else:
        print("brl_utils_imod - preparing scenario run")
        print(modeltmpdir, modeldir, tmpdir)
        # Adapt inputfiles based on scenario
        rfDict = adjustrivpackage_generic(cfm, model, extent, measDict, modeltmpdir, modeldir, tmpdir, outres)
        # create scen runfile
        print(modeltmpdir, extent, template_run)
        runfile = setupModelRUNscenario_generic(modeltmpdir, extent, template_run, rfDict)

    # run the model with the copied exe
    runModel(exe, runfile)
    return modeltmpdir


def mainHandler(json_string):
    """Run and publish the effects of water-system measures.

    Args:
        json_string: GeoJSON FeatureCollection string with polygons and measure
            properties.

    Returns:
        A JSON string containing result folders or an error message.
    """
    
    # call loguseractivity
    loguseractivity('process watersystems')

    # Read configuration
    cf = read_config()

    # read the json string
    areajson = geojson.loads(json_string)

    # retrieve model
    model = 'model34'  # it works for the old model.....
    model = 'model433'
    cfm = read_model_config(cf.get(model, "init"))
    nlayers = cfm.getint(model, "nlayers")

    # reproject polygon to 28992 and determine the extent
    polyList = transformpolygon(json_string, "EPSG:4326", "EPSG:28992")

    # Create the dictionaries with measures
    outres = 250.
    measDict = {}; measDictMap = {}
    npoly = len(areajson["features"])

    try:    
        for ipoly in range(npoly):
            dct = areajson['features'][ipoly]['properties']
            dct['polygon'] = polyList[ipoly]
            dct['outres'] = outres
            measDict[ipoly] = dct
            buf = dct['extent']
    except Exception as e:
        msg = f'following error occured {e}'
        print(msg)
        return json.dumps(msg)

    # retrieve buffer from front end
    try:
        buf = float(buf)
    except Exception as e:
        print('no buffer given, defaulting to config file')
        buf = cfm.getfloat(model, "buffer")
    print(f"buffer is {buf}")

    extent = definetotalextent_from_polylist(polyList, buf, outres)    

    refruntmpdir = setupgwmodelandrun(cf, cfm, model, extent, measDict, outres, True)
    scenruntmpdir = setupgwmodelandrun(cf, cfm, model, extent, measDict, outres, False)
    # # calculate the difference map, convert to GTIFF and load into geoserver
    # # bear in mind, this should be done for all layers
    resultpath = cf.get("GeoServer", "resultpath")
    baseUrl = cf.get("GeoServer", "wms_url")
    try:
        dctresults = handleoutput(nlayers, scenruntmpdir, refruntmpdir, scenruntmpdir)
        res_dict = defaultdict(lambda: defaultdict(list))
        for output in dctresults.keys():
            res = []
            lstresults = dctresults[output][0]
            wmslayers = load2geoserver(
                cf, lstresults
            )
            for ilay in range(len(wmslayers)):
                l = wmslayers[ilay].split('_')[3].replace('cntrl', '').replace('l', '')
                wmsname = dctresults[output][1][0]
                if 'cntrl' in wmslayers[ilay]:
                    wmsname = 'isolijnen'

                # set subfolder (i.e. head or flux, Grondwaterstand/Verticale stroming )
                if 'head' in wmslayers[ilay]:
                    subfolder = 'grondwaterstand'
                elif 'bdgflf' in wmslayers[ilay]:
                    subfolder = 'verticale stroming'

                # set folder names
                if 'ref' in wmslayers[ilay]:
                    folder = 'referentie'
                elif 'dif' in wmslayers[ilay]:
                    folder = 'verschil'
                elif 'scen' in wmslayers[ilay]:
                    folder = 'scenario'
                else:
                    folder = 'unknown'  # optional fallback
            
                #glue all together in dictionary with json notation
                res_dict[folder][subfolder].append({
                        "name": f"{folder} {wmsname} laag {l}",
                        "layer": wmslayers[ilay],
                        "url": baseUrl,
                    })
                
        res = []
        for folder in ['verschil'] + [f for f in res_dict.keys() if f != 'verschil']:
            contents = []
            for subfolder, items in res_dict[folder].items():
                contents.append({
                    "folder": subfolder,
                    "contents": items
                })
            res.append({
                "folder": folder,
                "contents": contents
            })
        # append extra data (maaivelddata in this case, might be extend to multiple other layers)
        res.append({
            'folder': 'basisdata', 
            'contents': [
                {
                    "name": 'Maaiveldhoogte LHM',
                    "layer": 'maaiveld:AHN_F250_M', 
                    "url": baseUrl,
                }
            ]
        })

        # # Convert to nested folder structure
        # res = []
        # for folder, subfolders in res_dict.items():
        #     contents = []
        #     for subfolder, items in subfolders.items():
        #         contents.append({
        #             "folder": subfolder,
        #             "contents": items
        #         })
        #     res.append({
        #         "folder": folder,
        #         "contents": contents
        #     })          
    except Exception as e:
        print("Error during calculation of differences and uploading tif!:", e)
        res = None
    return json.dumps(res)
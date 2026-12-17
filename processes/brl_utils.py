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

# $HeadURL: https://svn.oss.deltares.nl/repos/openearthtools/trunk/python/applications/wps/brl_modelling/processes/brl_utils.py $
# $Keywords: $

import os
import json
import sys
import time
import configparser
import shutil
import logging
LOGGER= logging.getLogger("PYWPS")


def read_river_systems(cfm, model):
    """Return the validated ordered river systems from a model init section."""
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


# Get a unique temporary file
def tempfile(tempdir, typen, extension):
    """Return a timestamp-based path under ``tempdir`` without creating a file.

    Args:
        tempdir: Parent directory.
        typen: Filename prefix.
        extension: Filename suffix, including any desired dot.

    Returns:
        The constructed path as a string.
    """
    fname = typen + str(time.time()).replace(".", "")
    return os.path.join(tempdir, fname + extension)


# Read default configuration from file
def read_config():
    """Read the platform-specific base configuration.

    Returns:
        A ConfigParser, or None if reading raises an exception.
    """
    # Default config file (relative path, does not work on production, weird)
    if os.name == "nt":
        devpath = r"C:\develop\grondwater-toolbox-wps\processes"
        confpath = os.path.join(devpath, "brl_configuration_local_brl.txt")
    else:
        confpath = os.path.join(
            os.path.dirname(os.path.realpath(__file__)), "brl_configuration.txt"
        )
    if not os.path.exists(confpath):
        confpath = "/opt/pywps/processes/brl_configuration.txt"

    # Parse and load
    cf = configparser.ConfigParser()
    try:
        cf.read(confpath)
    except:
        print('failed to read config',confpath)
        cf = None
    return cf


def read_model_config(cffile):
    """Read model settings from an init file.

    Args:
        cffile: Explicit init file path from the base configuration. On
            non-Windows systems backslashes are converted to slashes;
            the filename is not changed.

    Returns:
        A ConfigParser, or None if reading raises an exception.

    Raises:
        ValueError: If the resolved file does not exist.
    """
    if os.name != "nt":
        cffile = cffile.replace("\\", "/")
    
    if not os.path.isfile(cffile):
        raise ValueError("configuration file does not exist: {}".format(cffile))

    cf = configparser.ConfigParser()
    try:
        cf.read(cffile)
    except:
        print('failed to read config',cffile)
        cf = None
    return cf

def gettmpdir():
    """Return the operating system's temporary-directory path."""
    import tempfile

    tmpdir = tempfile.gettempdir()
    return tmpdir


# function to sftp files to server using SSH credentials
def sftpfiles(cf, gtifpath):
    """Upload a file to the configured GeoServer SSH directory.

    Args:
        cf: ConfigParser with GeoServer SSH settings.
        gtifpath: Local file to upload.

    Returns:
        Destination path on the remote server.
    """
    import paramiko

    transport = paramiko.Transport((cf.get("GeoServer", "ssh_url"), 22))
    transport.connect(
        username=cf.get("GeoServer", "ssh_user"),
        password=cf.get("GeoServer", "ssh_pass"),
    )
    sftp = paramiko.SFTPClient.from_transport(transport)
    dst = os.path.join(cf.get("GeoServer", "ssh_path"), os.path.basename(gtifpath))
    src = gtifpath
    sftp.put(src, dst)
    sftp.close()
    transport.close()
    return dst


# Read input [common parameters]
def read_input(request):
    """Parse model setup and watercourse identifier from a PyWPS request.

    Args:
        request: Request containing ``model_setup`` and ``waters_identifier``.

    Returns:
        A tuple of parsed setup data and the stripped identifier string.
    """
    setup_jsonstr = request.inputs["model_setup"][0].data
    model_setup = json.loads(setup_jsonstr)
    waters_id = request.inputs["waters_identifier"][0].data.strip()
    print(setup_jsonstr)
    return model_setup, waters_id


# Write output
def write_output(cf, wmslayer, defstyle="brl"):
    """Serialize a WMS layer response.

    Args:
        cf: ConfigParser providing the GeoServer WMS URL.
        wmslayer: Layer name used when ``defstyle`` is ``'brl'``.
        defstyle: Requested style; other values use the hard-coded fallback.

    Returns:
        JSON string containing the layer URL, name and style.
    """
    res = dict()
    url = ""
    # TODO the output will compromise 7 layers, of the 7 heads.
    # for testing
    if defstyle == "brl":
        res["baseUrl"] = cf.get("GeoServer", "wms_url")
        url = cf.get("GeoServer", "wms_url")
        res["layerName"] = wmslayer
        res["style"] = defstyle
    else:
        res["baseUrl"] = "https://ri2de.openearth.eu/geoserver/wms?"
        url = "https://ri2de.openearth.eu/geoserver/wms?"
        res["layerName"] = "brl:difhead_waters_1573832155882882"
        res["style"] = "tmp"
    print("baseurl", url)
    print("style ", defstyle)
    return json.dumps(res)


def write_output_multiple(cf, layer, defstyle="brl"):
    """Serialize seven groundwater-head layer descriptors.

    Args:
        cf: ConfigParser providing the GeoServer WMS URL.
        layer: Layer value printed for diagnostics; not used in the response.
        defstyle: Currently unused.

    Returns:
        JSON string containing seven layer descriptors.
    """
    print("output is", layer)
    res = []
    baseUrl = cf.get("GeoServer", "wms_url")
    for l in range(1, 8):
        res.append(
            {
                "name": f"verschil grondwaterstand laag {l}",
                "layer": f"{l}",
                "url": "{b}".format(b=baseUrl),
            }
        )

    return json.dumps(res)

def loguseractivity(toolname):
    """Logs user activity of the specified tool name ans write to a log

    Args:
        toolname (string): name of the tool used
    Returns:
        None
    """
    # other
    from datetime import datetime

    # very basic logging
    log_dir = '/opt/pywps/logs' 
    if os.name == 'nt':
        log_dir = './logs'
    fn = os.path.join(log_dir, 'user_activity.log')
    # write (append) to toolname with datetime to the logfile
    with open(fn, 'a+') as f:
        log_message = f"{datetime.now().strftime('%Y-%m-%d %H:%M:%S')},{toolname}\n"
        f.write(log_message)
    return

def cleanup_pywps_tmp(tmp_dir):
    """Remove entries inside a PyWPS temporary directory.

    Args:
        tmp_dir: Directory whose files, links and subdirectories are removed.

    Returns:
        None. Missing directories and individual deletion failures are printed.
    """
    if not os.path.exists(tmp_dir):
        print(f"PyWPS tmp directory not found: {tmp_dir}")
        return

    print(f"\n▶ Cleaning up PyWPS temporary files in: {tmp_dir}")
    for entry in os.listdir(tmp_dir):
        path = os.path.join(tmp_dir, entry)
        try:
            if os.path.isfile(path) or os.path.islink(path):
                os.remove(path)
                print(f"  Deleted file: {entry}")
            elif os.path.isdir(path):
                shutil.rmtree(path)
                print(f"  Deleted directory: {entry}")
        except Exception as e:
            print(f"  Failed to delete {entry}: {e}")
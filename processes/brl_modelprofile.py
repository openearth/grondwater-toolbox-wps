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

# $HeadURL: https://svn.oss.deltares.nl/repos/openearthtools/trunk/python/applications/wps/brl_modelling/processes/brl_utils_geoserver.py $
# $Keywords: $

# system pacakages
#from builtins import anext
#from multiprocessing.reduction import duplicate
import os
import json
import logging
#from pydoc import ispackage
from pyexpat.errors import XML_ERROR_DUPLICATE_ATTRIBUTE
#from turtle import shapetransform
#from shapely.geometry import shape, Point
#from shutil import copyfile
#from random import choice, randint
from pathlib import Path

# third party
import imod

# local scripts (abbrieviation used to be from processes.brl_utils import!)
from processes.brl_utils import read_config, loguseractivity, read_model_config
from processes.brl_utils_vector import transformpointcoords

LOGGER = logging.getLogger("PYWPS")

def readtopbots(pathtopbots, xrd, yrd):
    """Reads tops and bottoms in a more concise and flexible way than iMOD package does by default. 
    Returns a dictionary with the IDF file names as keys and the corresponding values at the specified point as values.
    Args:
       pathtopbots (str): Path to the directory containing top and bottom IDF files.
       xrd (float): X coordinate in RD.
       yrd (float): Y coordinate in RD.

    Raises:
        FileNotFoundError: Raised if no IDF files are found in the specified directory.
        ValueError: Raised if duplicate IDF file names are found.      
    """

    idf_files = sorted(
        path for path in Path(pathtopbots).rglob("*")
        if path.is_file() and path.suffix.lower() == ".idf"
    )
    if not idf_files:
        raise FileNotFoundError(f"Geen IDF-bestanden gevonden in {pathtopbots}")

    dcttopsbots = {}
    for path in idf_files:
        naam = path.stem.lower()
        if naam in dcttopsbots:
            raise ValueError(f"Dubbele IDF-naam: {naam}")

        laag = imod.idf.open(path, pattern="{name}")
        selectie = imod.select.points_values(laag, x=xrd, y=yrd)
        dcttopsbots[naam] = float(selectie.values.item())
    return dcttopsbots

def mainHandler(point_json):
    """Handles the incoming point to derive information 
    from tops and bottoms and returns a sorted dictionary

    Args:
        point_json (str): GeoJSON FeatureCollection with a Point in WGS84.
            Coordinates are [longitude, latitude].

    Returns:
        json: json with layer order of LHM model for the specific point
    """

    try:
        point_gjson = json.loads(point_json)
    except (json.JSONDecodeError, TypeError) as exc:
        raise ValueError("Ongeldige JSON voor het modelprofiel") from exc

    if not isinstance(point_gjson, dict) or point_gjson.get("type") != "FeatureCollection":
        raise ValueError("GeoJSON moet een FeatureCollection zijn")
    features = point_gjson.get("features")
    if not isinstance(features, list) or not features:
        raise ValueError("GeoJSON moet ten minste een feature bevatten")
    feature = features[0]
    if not isinstance(feature, dict) or feature.get("type") != "Feature":
        raise ValueError("De eerste feature moet een GeoJSON Feature zijn")
    point = feature.get("geometry")
    if not isinstance(point, dict) or point.get("type") != "Point":
        raise ValueError("De eerste feature moet een Point-geometrie hebben")
    coordinates = point.get("coordinates")
    if (not isinstance(coordinates, list) or len(coordinates) != 2 or
            any(isinstance(value, bool) or not isinstance(value, (int, float))
                for value in coordinates) or
            not -180 <= coordinates[0] <= 180 or not -90 <= coordinates[1] <= 90):
        raise ValueError("Point-coordinaten moeten [lengtegraad, breedtegraad] in WGS84 zijn")

    loguseractivity('model profile')
    cf = read_config()
    model = 'model34'
    #model = 'model433'
    longitude, latitude = coordinates
    # transformpointcoords follows the WGS84 CRS axis order: latitude, longitude.
    xrd, yrd = transformpointcoords(latitude, longitude)

    # get model init file, bases on model
    basepath = cf.get(model,'modeldir')
    cfgmodel = cf.get(model,'init')
    
    cfm = read_model_config(cfgmodel)

    # get modellayers location from cf
    if os.path.isdir(basepath):
        pathtopbots = os.path.join(basepath,cfm.get(model,'pathtopbots'))
        LOGGER.info("Top and bottom layer directory: %s", pathtopbots)
    else:
        raise ValueError("Base path for model does not exist: {}".format(basepath)) 
    
    # topbots=imod.idf.open_dataset(pathtopbots+'/**/*.IDF')
    # print("Top/bottom layers dataset opened:", topbots)
    # loop over the modellayers and extract information
    LOGGER.info("Reading layer elevations in m NAP at RD coordinates (%.2f, %.2f)", xrd, yrd)
    dcttops = readtopbots(pathtopbots, xrd, yrd)
    # store info in json
    
    marklist = sorted(dcttops.items(), key=lambda x:x[1], reverse=True)
    sortdict = dict(marklist)
    LOGGER.info("Model profile layers sorted by elevation: %s", sortdict)
    
    res = []
    try:
        res = sortdict        
    except Exception as e:
        msg = "Error during request of data retrieval for tops and bottoms of layers!:"
        LOGGER.info("%s %s", msg, e)
        res=[msg]
    return json.dumps(res)

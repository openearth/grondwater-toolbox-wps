<h1> Groundwater toolbox procesess </h1>
  <p>Description of tools of groundwater toolbox. An online user friendly interface that enables quickscans of effects on groundwater via application of [LHM](https:\\nhi.nu).</p>p
</hr>

# grondwater-toolbox-wps
PyWPS processes for Grondwater Toolbox. These processes enable online interaction with groundwatermodel of the Netherlands (LHM, Dutch Hydrological Model). More information about LHM can be found at [nhi.nu] (https:\\nhi.nu). 

# process description
Currently (July 2025) the grondwater toolbox consists of 4 possible processes

# installation instructions
Install using the brl_env_2024_hist.yml with your prefered conda package manager. This is a bit cumbersome due to the various dependencies in the iMOD package

The abstraction, digit, drainage, water-system and groundwater-model processes use a named
model section in the base configuration for `modeldir`, `exe`, `bnd`, `license`,
and `init`. The init file contains the corresponding section with model settings:
`nlayers`, and, as applicable, `nwel`, `ndrn`, `buffer`, and `pathtopbots`.
Model selection is currently fixed in each process. The `init` path is used
as configured, without automatically changing the filename for Linux.
Each model directory must also contain the process-specific run templates.
The model-profile process expects a GeoJSON FeatureCollection whose first
feature has a two-dimensional Point geometry in WGS84, with coordinates in
`[longitude, latitude]` order. Its transformation to RD uses the WGS84 CRS
axis order internally: latitude, longitude.
The digit process additionally requires SDL top and bottom files and AHN data.
For digit, `digit_c_path` specifies the resistance files relative to `modeldir`
with a `{layer}` placeholder; `digit_c_pattern` describes their names for iMOD.
`digit_river_systems` is a JSON list selecting river systems from `riv_systems`.
Their `rbot` paths and layers supply the lake bottoms. Adjusted resistance and
lake-bottom files are written under these same relative paths in the scenario
directory, so the digit scenario template must reference those paths.
Abstraction, digit, drainage and water-system currently select `model433`.
This configuration selection does not adapt digit's SDL/AHN layer calculation
to the different LHM433 layer structure.

## River configuration for water-system scenarios

The model init section defines `riv_systems` as an ordered JSON list. Each
system has a unique `name`, a positive model `layer`, a measure `prefix` and
four independent paths relative to `modeldir`: `cond`, `stage`, `rbot`, `inf`.
For example:

```ini
riv_systems = [
    {"name": "hoofdwater1", "prefix": "h", "layer": 1,
     "cond": "RIV/conductance/river.idf", "stage": "RIV/stage/river.idf",
     "rbot": "RIV/bottom/river.idf", "inf": "RIV/infiltration/river.idf"}
    ]
riv_consistent = True
```

Paths may use `/` or JSON-escaped `\\`. Indent all continuation lines, including
the closing `]`. This replaces the old `rivp`/`rivs`/`rivt`/`rivh1`/`rivh2` dictionaries.
The physical roles remain fixed; filenames, system names, counts and layers do not.
The prefix maps GeoJSON properties to these roles:

| Input property | River input | Adjustment inside each polygon |
| --- | --- | --- |
| `<prefix>_resisDiff` | `cond` | Add `outres * outres / resisDiff` |
| `<prefix>_stageDiff` | `stage` | Add stage difference |
| `<prefix>_rbotDiff` | `rbot` | Add bottom difference |
| `<prefix>_infDiff` | `inf` | Add infiltration-factor difference |

Use the same prefix on multiple systems to apply one measure to multiple layers
(for example `h` on both hoofdwater systems). Use `"prefix": null` for an
unchanged system such as WELLEN. Missing properties and zero differences are
no-ops; supplied nonnumeric or nonfinite values raise an error.
With `riv_consistent = True`, adjusted conductance is clamped to zero and
adjusted stage/bottom are kept consistent inside the affected polygons.

The scenario template RIV block must contain `{nriv},(riv)` followed by
`{rivcond}`, `{rivstage}`, `{rivboth}` and `{rivinf}`, each on its own line.
All systems, including WELLEN, come from the list; do not retain fixed entries
after these placeholders. Unmodified variables reference their original files.
Modified grids get unique filenames per system and variable in the run directory.

The model34 and LHM433 mappings follow their reference runfiles exactly,
including model34's tertiary bottom pointing to `PEIL_T1W_250.IDF` and its shared
hoofdwater stage file. To add another model, configure its ordered systems and
update its scenario template; no Python system-name changes are needed.
Linux deployments must update their corresponding `_lx_init.txt` and
non-`_nt` templates in the same way.

## Linux configuration

`processes/brl_configuration_base.txt` separates Linux paths into `[model34]`
and `[model433]`, using `/opt/pywps/model` and `/opt/pywps/model_lhm433`.
Their `init` entries point to `model/model34_lx_init.txt` and
`model_lhm433/model_lhm433_lx_init.txt` under `/opt/pywps`.
These init files retain the Windows model settings, including case-sensitive
relative raster paths, resolved against each model's configured `modeldir`.

The configured executables are
`/opt/pywps/model/imodflow_4_2_1_metaswap_1233-deb` for model34 and
`/opt/pywps/imodflow/imodflow` for model433. Deploy these binaries and the
configured boundary and license files at those paths.
Install the base configuration as `processes/brl_configuration.txt`, the
filename read by the Linux processes; retain the required deployment-specific
GeoServer and PostGIS settings. Windows configuration and init files are unchanged.
Linux runfile conversion is a separate step; these configuration changes alone
do not make all four tools ready to run on Linux.

# usage (local)
For basic deployment of a PyWPS on flask you should:
<ul>
  <li>Add your wps processes in the processes folder</li>
  <li>Edit `requirements.txt` with the required packages</li>
  <li>Edit `pywps.wsgi` to import the processes you want to deploy</li>
  <li>Edit `pywps.cfg` with your details</li>
  </li>
</ul>

Start the local server of PyWPS by starting up the prefered conda package manager (miniforge is an example) prompt with the following
<ul>
  <li>activate the PyWPS environment (activate grondwater-toolbox-wps)</li>
  <li>navigate to the directory where the pywps.wsgi resides</li>
  <li>type python pywps.wsgi</li>
</ul>
If everything is well, you should see the 
  



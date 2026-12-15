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
Model selection is currently fixed in each process. On Linux, an `init` path
ending in `_init.txt` is resolved to the corresponding `_linux_init.txt` file.
Each model directory must also contain the process-specific run templates.
The digit process additionally requires SDL top and bottom files and AHN data.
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
Linux deployments must update their corresponding `_linux_init.txt` and
non-`_nt` templates in the same way.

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
  



# WAHIS Outbreak Visualiser — QGIS Plugin v3.0 (Self-Contained)

A fully self-contained QGIS plugin for interactive visualisation of WAHIS
(World Animal Health Information System) outbreak data.

**The dataset is bundled inside the plugin — no CSV file upload or internet
connection is needed after installation.**

---

## What's inside

| Component | Details |
|---|---|
| **Bundled dataset** | `data/wahis_bundled.csv.gz` — 223,773 outbreak rows trimmed to 25 key columns, gzip-compressed to **6.1 MB** |
| **10 filter dropdowns** | Disease · Country · Region · Terrestrial/Aquatic · Epi-unit · Wild/Domestic · Cluster · Notification reason · Reporting level · Species |
| **Date range filter** | Outbreak start/end date with calendar pickers |
| **Render styles** | Graduated point symbols (size + colour ramp) or kernel density heatmap |
| **Numeric field selector** | Cases · Deaths · Susceptible · Killed · Slaughtered · Vaccinated |
| **OSM basemap** | Auto-added via built-in QGIS XYZ tile support |
| **Threaded loading** | QGIS stays responsive while the dataset is filtered |
| **CSV export** | Save any filtered subset as CSV |
| **Reload button** | Flush in-memory cache and reload bundled data |

---

## Requirements

| Requirement | Version |
|---|---|
| QGIS | ≥ 3.16 |
| pandas | ≥ 1.3 (usually ships with QGIS) |
| numpy | ≥ 1.21 (usually ships with QGIS) |

---

## Installation (ZIP — easiest)

1. In QGIS: **Plugins → Manage and Install Plugins → Install from ZIP**
2. Select `wahis_visualiser_v3_bundled.zip`
3. Click **Install Plugin**
4. Restart QGIS if prompted
5. Go to **Plugins → Manage and Install Plugins → Installed** and tick **WAHIS Outbreak Visualiser**

## Installation (manual)

1. Unzip the archive
2. Copy the `wahis_visualiser/` folder to your QGIS plugins directory:
   - **Windows**: `%APPDATA%\QGIS\QGIS3\profiles\default\python\plugins\`
   - **macOS**: `~/Library/Application Support/QGIS/QGIS3/profiles/default/python/plugins/`
   - **Linux**: `~/.local/share/QGIS/QGIS3/profiles/default/python/plugins/`
3. Restart QGIS and enable the plugin in Plugin Manager

---

## Usage

1. Click the **🦠 WAHIS** toolbar button or go to **Plugins → WAHIS → WAHIS Outbreak Visualiser**
2. The dialog opens and **automatically loads the bundled dataset** — filter dropdowns populate within seconds
3. Set any combination of filters (leave on "All …" to include everything)
4. Click **⬇ Extract & Visualise**
5. Outbreak points appear on the map; the summary bar shows how many rows and outbreaks matched
6. Optionally click **💾 Export Filtered CSV** to save results

---

## Bundled data columns

| Plugin label | Original CSV column |
|---|---|
| Disease | `disease_eng` |
| Country | `country` |
| Region | `region` |
| Terrestrial / Aquatic | `Terra_Aqua` |
| Epi-unit type | `Epi_unit` |
| Wild animal | `is_wild` |
| Cluster | `Is_cluster` |
| Notification reason | `reason_for_notification` |
| Reporting level | `reporting_level` |
| Species | `Species` |
| Cases / Deaths / Susceptible / Killed / Slaughtered / Vaccinated | numeric columns |

---

## Missing pandas/numpy?

Open the QGIS Python Console and run:

```python
exec(open(r"PATH_TO_PLUGIN/wahis_visualiser/install_deps.py").read())
```

Or in OSGeo4W Shell (Windows):
```bat
python-qgis -m pip install pandas numpy
```

---

## File structure

```
wahis_visualiser/
├── data/
│   └── wahis_bundled.csv.gz   ← 6.1 MB compressed WAHIS dataset (bundled)
├── __init__.py                 QGIS entry point
├── wahis_plugin.py             Plugin class
├── wahis_dialog.py             Interactive dialog UI
├── wahis_data.py               Bundled data loader + filter engine
├── layer_builder.py            QGIS layer + symbology
├── install_deps.py             Dependency installer
├── metadata.txt                QGIS plugin metadata
└── icon.png                    Toolbar icon
```

# -*- coding: utf-8 -*-
"""
wahis_dialog.py
===============
Interactive PyQt5 dialog for the WAHIS Outbreak Visualiser.

Layout
------
  ┌─ Header bar (title + dataset badge) ────────────────────────┐
  │  ┌─ Filters group ──────────────────────────────────────────┐│
  │  │  10 dropdowns + date range + layer name                  ││
  │  └──────────────────────────────────────────────────────────┘│
  │  ┌─ Visualisation group ────────────────────────────────────┐│
  │  │  Render style · Weight field · OSM basemap checkbox      ││
  │  └──────────────────────────────────────────────────────────┘│
  │  ┌─ About group (collapsible) ──────────────────────────────┐│
  │  │  Version · author · GitHub link                          ││
  │  └──────────────────────────────────────────────────────────┘│
  ├─ Action buttons ─────────────────────────────────────────────┤
  ├─ Progress bar ───────────────────────────────────────────────┤
  ├─ Summary label ──────────────────────────────────────────────┤
  └─ Log panel ──────────────────────────────────────────────────┘

Security notes
--------------
* Layer name is sanitised in layer_builder.py before use.
* Export path is opened in write-only mode; no shell execution.
* Worker thread is guarded: a second Extract while one is running
  is a no-op (button is disabled during extraction).

Repository : https://github.com/suhelkc/wahis-visualiser
Author     : Suhel KC <suhel.kc@yahoo.com>
Version    : 1.0.0
Licence    : MIT
"""

import csv
import traceback
from typing import Dict, List, Optional

from qgis.core import Qgis, QgsMessageLog, QgsProject
from qgis.PyQt.QtCore import QDate, QObject, Qt, QThread, pyqtSignal
from qgis.PyQt.QtGui import QColor, QFont, QPalette
from qgis.PyQt.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDateEdit,
    QDialog,
    QFileDialog,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSizeGrip,
    QSizePolicy,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from .wahis_data import (
    extract_outbreaks,
    flush_cache,
    get_bundled_data_info,
    load_metadata,
)
from .layer_builder import (
    STYLE_GRADUATED,
    STYLE_HEATMAP,
    add_layer_to_project,
    add_osm_basemap,
    build_layer,
)

VERSION   = "1.0.0"
REPO_URL  = "https://github.com/suhelkc/wahis-visualiser"
WAHIS_URL = "https://wahis.woah.org"


# ---------------------------------------------------------------------------
# Background worker
# ---------------------------------------------------------------------------

class _ExtractWorker(QObject):
    progress = pyqtSignal(int, str)
    finished = pyqtSignal(list, int)   # (records, raw_row_count)
    error    = pyqtSignal(str)

    def __init__(self, filters: dict) -> None:
        super().__init__()
        self.filters = filters
        self._cancelled = False

    def run(self) -> None:
        try:
            records, raw = extract_outbreaks(
                progress_cb=self.progress.emit,
                **self.filters,
            )
            self.finished.emit(records, raw)
        except Exception as exc:
            self.error.emit(f"{exc}\n\n{traceback.format_exc()}")


# ---------------------------------------------------------------------------
# UI helpers
# ---------------------------------------------------------------------------

def _make_combo(placeholder: str = "All") -> QComboBox:
    cb = QComboBox()
    cb.addItem(placeholder, None)
    cb.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
    cb.setMaxVisibleItems(25)
    return cb


def _btn(label: str, tooltip: str = "", primary: bool = False) -> QPushButton:
    b = QPushButton(label)
    if tooltip:
        b.setToolTip(tooltip)
    if primary:
        b.setStyleSheet(
            "QPushButton {"
            "  background: #2980b9; color: white; font-weight: bold;"
            "  padding: 6px 20px; border-radius: 5px; border: none;"
            "}"
            "QPushButton:hover   { background: #3498db; }"
            "QPushButton:pressed { background: #1a6ea8; }"
            "QPushButton:disabled{ background: #95a5a6; color: #ddd; }"
        )
    else:
        b.setStyleSheet(
            "QPushButton {"
            "  padding: 6px 14px; border-radius: 5px;"
            "  border: 1px solid #bdc3c7; background: #ecf0f1;"
            "}"
            "QPushButton:hover   { background: #d5dbdb; }"
            "QPushButton:pressed { background: #bfc9ca; }"
            "QPushButton:disabled{ color: #aaa; }"
        )
    return b


# ---------------------------------------------------------------------------
# Main dialog
# ---------------------------------------------------------------------------

class WAHISDialog(QDialog):
    """
    Resizable, minimisable dialog with 10 filter dropdowns, visualisation
    controls, progress bar, and activity log.
    """

    def __init__(self, iface, parent=None) -> None:
        super().__init__(parent)
        self.iface      = iface
        self._thread: Optional[QThread]         = None
        self._worker: Optional[_ExtractWorker]  = None
        self._records:   List[Dict] = []
        self._raw_count: int        = 0
        self._ready:     bool       = False

        self._build_ui()
        # Load metadata in the foreground on open — fast (~0.5 s on first load)
        self._load_metadata()

    # =========================================================================
    # UI construction
    # =========================================================================

    def _build_ui(self) -> None:
        self.setWindowTitle(f"WAHIS Outbreak Visualiser  v{VERSION}")
        self.setMinimumSize(750, 700)
        self.resize(820, 860)

        # Allow minimize + maximize + close + resize
        self.setWindowFlags(
            Qt.Window
            | Qt.WindowMinimizeButtonHint
            | Qt.WindowMaximizeButtonHint
            | Qt.WindowCloseButtonHint
        )
        self.setSizeGripEnabled(True)

        root = QVBoxLayout(self)
        root.setSpacing(8)
        root.setContentsMargins(12, 10, 12, 10)

        root.addWidget(self._build_header())

        # Scrollable content
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(scroll.NoFrame)
        inner = QWidget()
        self._content = QVBoxLayout(inner)
        self._content.setSpacing(8)
        scroll.setWidget(inner)
        root.addWidget(scroll, stretch=1)

        self._content.addWidget(self._build_filters())
        self._content.addWidget(self._build_visualisation())
        self._content.addWidget(self._build_about())
        self._content.addStretch()

        root.addLayout(self._build_buttons())
        root.addWidget(self._build_progress())
        root.addWidget(self._build_summary())
        root.addWidget(self._build_log())

    # ------------------------------------------------------------------
    def _build_header(self) -> QWidget:
        w   = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(0, 0, 0, 4)
        lay.setSpacing(2)

        title = QLabel("🦠  WAHIS Outbreak Visualiser")
        f = QFont()
        f.setPointSize(15)
        f.setBold(True)
        title.setFont(f)
        title.setStyleSheet("color: #1a252f;")
        lay.addWidget(title)

        info = get_bundled_data_info()
        badge = QLabel(
            f"📦  Bundled dataset · {info['size_mb']} MB compressed · "
            f"223,773 rows · 2005–2024 · No file upload required"
        )
        badge.setStyleSheet(
            "color: #27ae60; font-style: italic; font-size: 11px;"
        )
        badge.setWordWrap(True)
        lay.addWidget(badge)

        sep = QWidget()
        sep.setFixedHeight(1)
        sep.setStyleSheet("background: #d5d8dc;")
        lay.addWidget(sep)

        return w

    # ------------------------------------------------------------------
    def _build_filters(self) -> QGroupBox:
        box = QGroupBox("Filters  —  leave on 'All …' to include all records")
        box.setStyleSheet(
            "QGroupBox { font-weight: bold; color: #2c3e50;"
            "  border: 1px solid #d5d8dc; border-radius: 6px;"
            "  margin-top: 8px; padding-top: 6px; }"
            "QGroupBox::title { subcontrol-origin: margin; left: 10px;"
            "  padding: 0 4px; }"
        )
        lay = QFormLayout(box)
        lay.setVerticalSpacing(7)
        lay.setLabelAlignment(Qt.AlignRight | Qt.AlignVCenter)
        lay.setFieldGrowthPolicy(QFormLayout.ExpandingFieldsGrow)

        # Dropdowns populated dynamically from bundled data
        self.cb_disease = _make_combo("All Diseases")
        self.cb_country = _make_combo("All Countries")
        self.cb_region  = _make_combo("All Regions")
        self.cb_terra   = _make_combo("All  (Terrestrial / Aquatic)")
        self.cb_epi     = _make_combo("All Epi-unit Types")
        self.cb_reason  = _make_combo("All Notification Reasons")
        self.cb_report  = _make_combo("All Reporting Levels")
        self.cb_species = _make_combo("All Species")

        # Static options for boolean columns
        self.cb_wild = _make_combo("All  (Wild & Domestic)")
        self.cb_wild.addItem("Wild animals only",    True)
        self.cb_wild.addItem("Domestic animals only", False)

        self.cb_cluster = _make_combo("All  (Cluster & Single)")
        self.cb_cluster.addItem("Cluster outbreaks only", True)
        self.cb_cluster.addItem("Single outbreaks only",  False)

        lay.addRow("Disease:",               self.cb_disease)
        lay.addRow("Country:",               self.cb_country)
        lay.addRow("Region:",                self.cb_region)
        lay.addRow("Terrestrial / Aquatic:", self.cb_terra)
        lay.addRow("Epi-unit type:",         self.cb_epi)
        lay.addRow("Wild animal:",           self.cb_wild)
        lay.addRow("Cluster outbreak:",      self.cb_cluster)
        lay.addRow("Notification reason:",   self.cb_reason)
        lay.addRow("Reporting level:",       self.cb_report)
        lay.addRow("Species:",               self.cb_species)

        # Layer name
        self.le_layer = QLineEdit("WAHIS Outbreaks")
        self.le_layer.setMaxLength(80)
        self.le_layer.setToolTip("Name that will appear in the QGIS Layers panel")
        lay.addRow("Map layer name:", self.le_layer)

        # Date range
        self.chk_date = QCheckBox("Filter by outbreak start date")
        self.de_from  = QDateEdit(QDate(2005, 1, 1))
        self.de_from.setDisplayFormat("dd/MM/yyyy")
        self.de_from.setCalendarPopup(True)
        self.de_from.setEnabled(False)
        self.de_to = QDateEdit(QDate.currentDate())
        self.de_to.setDisplayFormat("dd/MM/yyyy")
        self.de_to.setCalendarPopup(True)
        self.de_to.setEnabled(False)

        self.chk_date.toggled.connect(self.de_from.setEnabled)
        self.chk_date.toggled.connect(self.de_to.setEnabled)

        date_w   = QWidget()
        date_row = QHBoxLayout(date_w)
        date_row.setContentsMargins(0, 0, 0, 0)
        date_row.addWidget(self.chk_date)
        date_row.addStretch()
        date_row.addWidget(QLabel("From:"))
        date_row.addWidget(self.de_from)
        date_row.addWidget(QLabel("To:"))
        date_row.addWidget(self.de_to)

        lay.addRow("Date range:", date_w)
        return box

    # ------------------------------------------------------------------
    def _build_visualisation(self) -> QGroupBox:
        box = QGroupBox("Visualisation Options")
        box.setStyleSheet(
            "QGroupBox { font-weight: bold; color: #2c3e50;"
            "  border: 1px solid #d5d8dc; border-radius: 6px;"
            "  margin-top: 8px; padding-top: 6px; }"
            "QGroupBox::title { subcontrol-origin: margin; left: 10px;"
            "  padding: 0 4px; }"
        )
        lay = QFormLayout(box)
        lay.setLabelAlignment(Qt.AlignRight | Qt.AlignVCenter)
        lay.setFieldGrowthPolicy(QFormLayout.ExpandingFieldsGrow)

        self.cb_style = QComboBox()
        self.cb_style.addItem("Graduated symbols  (point size + colour ramp)",
                              STYLE_GRADUATED)
        self.cb_style.addItem("Heatmap  (kernel density)",
                              STYLE_HEATMAP)
        lay.addRow("Render style:", self.cb_style)

        self.cb_field = QComboBox()
        for f in ("cases", "deaths", "susceptible",
                  "killed", "slaughtered", "vaccinated"):
            self.cb_field.addItem(f, f)
        lay.addRow("Size / weight field:", self.cb_field)

        self.chk_basemap = QCheckBox("Add OpenStreetMap basemap automatically")
        self.chk_basemap.setChecked(True)
        lay.addRow("", self.chk_basemap)

        return box

    # ------------------------------------------------------------------
    def _build_about(self) -> QGroupBox:
        box = QGroupBox("About")
        box.setCheckable(True)
        box.setChecked(False)   # collapsed by default
        box.setStyleSheet(
            "QGroupBox { font-weight: bold; color: #555;"
            "  border: 1px solid #e0e0e0; border-radius: 6px;"
            "  margin-top: 8px; padding-top: 6px; }"
            "QGroupBox::title { subcontrol-origin: margin; left: 10px;"
            "  padding: 0 4px; }"
        )
        lay = QVBoxLayout(box)

        info_text = (
            f"<b>WAHIS Outbreak Visualiser</b> &nbsp; v{VERSION}<br>"
            f"Author: <b>Suhel KC</b> &lt;suhel.kc@yahoo.com&gt;<br>"
            f"Licence: MIT<br><br>"
            f"Source code &amp; releases:<br>"
            f"&nbsp;&nbsp;<a href='{REPO_URL}'>{REPO_URL}</a><br><br>"
            f"Data source: World Organisation for Animal Health (WOAH)<br>"
            f"&nbsp;&nbsp;<a href='{WAHIS_URL}'>{WAHIS_URL}</a><br><br>"
            f"Dataset: 223,773 outbreak rows · 25 columns · gzip-compressed to 6.1 MB<br>"
            f"Coverage: 2005–2024 · 182 countries · 200+ diseases"
        )
        lbl = QLabel(info_text)
        lbl.setOpenExternalLinks(True)
        lbl.setWordWrap(True)
        lbl.setStyleSheet("font-size: 12px; color: #2c3e50;")
        lay.addWidget(lbl)

        # Toggle content visibility when group is collapsed
        def _toggle(checked: bool) -> None:
            lbl.setVisible(checked)
        box.toggled.connect(_toggle)
        lbl.setVisible(False)

        return box

    # ------------------------------------------------------------------
    def _build_buttons(self) -> QHBoxLayout:
        row = QHBoxLayout()
        row.setSpacing(8)

        self.btn_extract = _btn("⬇  Extract & Visualise",
                                "Apply filters and render outbreak points",
                                primary=True)
        self.btn_extract.setEnabled(False)
        self.btn_extract.clicked.connect(self._on_extract)

        self.btn_reset = _btn("🔄  Reset Filters",
                              "Clear all filters and restore defaults")
        self.btn_reset.setEnabled(False)
        self.btn_reset.clicked.connect(self._on_reset)

        self.btn_export = _btn("💾  Export CSV",
                               "Save the current filtered outbreak table as CSV")
        self.btn_export.setEnabled(False)
        self.btn_export.clicked.connect(self._on_export)

        self.btn_reload = _btn("♻  Reload Data",
                               "Flush in-memory cache and reload the bundled dataset")
        self.btn_reload.clicked.connect(self._on_reload)

        row.addWidget(self.btn_extract)
        row.addWidget(self.btn_reset)
        row.addWidget(self.btn_export)
        row.addStretch()
        row.addWidget(self.btn_reload)
        return row

    # ------------------------------------------------------------------
    def _build_progress(self) -> QProgressBar:
        self.progress = QProgressBar()
        self.progress.setValue(0)
        self.progress.setTextVisible(True)
        self.progress.setStyleSheet(
            "QProgressBar { border: 1px solid #bdc3c7; border-radius: 4px;"
            "  text-align: center; font-size: 11px; }"
            "QProgressBar::chunk { background: #2980b9; border-radius: 3px; }"
        )
        return self.progress

    # ------------------------------------------------------------------
    def _build_summary(self) -> QLabel:
        self.lbl_summary = QLabel("Initialising — loading bundled dataset …")
        self.lbl_summary.setStyleSheet(
            "color: #555; font-style: italic; font-size: 12px; padding: 2px 0;"
        )
        self.lbl_summary.setWordWrap(True)
        return self.lbl_summary

    # ------------------------------------------------------------------
    def _build_log(self) -> QTextEdit:
        self.log = QTextEdit()
        self.log.setReadOnly(True)
        self.log.setFixedHeight(100)
        self.log.setStyleSheet(
            "QTextEdit {"
            "  background: #1e2530; color: #a8b2c1;"
            "  font-family: Consolas, 'Courier New', monospace;"
            "  font-size: 11px; border-radius: 4px; padding: 4px;"
            "}"
        )
        return self.log

    # =========================================================================
    # Data loading
    # =========================================================================

    def _load_metadata(self) -> None:
        """Populate all filter dropdowns from the bundled dataset."""
        self._log("Loading bundled WAHIS dataset …")
        self.progress.setValue(10)
        try:
            meta = load_metadata()
            self._populate_combos(meta)
            self.progress.setValue(100)

            nd = len(meta.get("disease_eng", []))
            nc = len(meta.get("country",     []))
            ns = len(meta.get("Species",     []))

            self._log(
                f"✔  Ready — {nd} diseases · {nc} countries · {ns} species",
                "#2ecc71",
            )
            self.lbl_summary.setText(
                f"📊  223,773 rows ready · {nd} diseases · {nc} countries"
                f"  —  set filters and click Extract & Visualise"
            )
            self._ready = True
            self.btn_extract.setEnabled(True)
            self.btn_reset.setEnabled(True)

        except Exception as exc:
            self._log(f"✖  Failed to load bundled data: {exc}", "#e74c3c")
            self.lbl_summary.setText("⚠  Data load failed — see log panel below.")
        finally:
            self.progress.setValue(0)

    def _populate_combos(self, meta: dict) -> None:
        mapping = {
            "disease_eng":             (self.cb_disease, "All Diseases"),
            "country":                 (self.cb_country, "All Countries"),
            "region":                  (self.cb_region,  "All Regions"),
            "Terra_Aqua":              (self.cb_terra,   "All  (Terrestrial / Aquatic)"),
            "Epi_unit":                (self.cb_epi,     "All Epi-unit Types"),
            "reason_for_notification": (self.cb_reason,  "All Notification Reasons"),
            "reporting_level":         (self.cb_report,  "All Reporting Levels"),
            "Species":                 (self.cb_species, "All Species"),
        }
        for col, (cb, placeholder) in mapping.items():
            cb.blockSignals(True)
            cb.clear()
            cb.addItem(placeholder, None)
            for v in meta.get(col, []):
                cb.addItem(v, v)
            cb.blockSignals(False)

    # =========================================================================
    # Filter collection
    # =========================================================================

    def _collect_filters(self) -> dict:
        def _str(cb: QComboBox) -> Optional[str]:
            """Return the stored data value, or None if 'All' (index 0)."""
            return None if cb.currentIndex() == 0 else cb.currentData()

        def _bool(cb: QComboBox) -> Optional[bool]:
            """Return True/False from stored item data, or None."""
            if cb.currentIndex() == 0:
                return None
            val = cb.currentData()
            return bool(val) if val is not None else None

        filters: dict = {
            "disease":             _str(self.cb_disease),
            "country":             _str(self.cb_country),
            "region":              _str(self.cb_region),
            "terra_aqua":          _str(self.cb_terra),
            "epi_unit":            _str(self.cb_epi),
            "notification_reason": _str(self.cb_reason),
            "reporting_level":     _str(self.cb_report),
            "species":             _str(self.cb_species),
            "is_wild":             _bool(self.cb_wild),
            "is_cluster":          _bool(self.cb_cluster),
        }

        if self.chk_date.isChecked():
            filters["date_from"] = self.de_from.date().toString("yyyy-MM-dd")
            filters["date_to"]   = self.de_to.date().toString("yyyy-MM-dd")

        # Remove None values so extract_outbreaks uses its defaults
        return {k: v for k, v in filters.items() if v is not None}

    # =========================================================================
    # Extract action
    # =========================================================================

    def _on_extract(self) -> None:
        if not self._ready:
            QMessageBox.warning(self, "Not ready",
                                "The dataset is still loading. Please wait.")
            return
        if self._thread is not None and self._thread.isRunning():
            return  # already running — button is disabled, but guard anyway

        self.log.clear()
        self.progress.setValue(0)
        self._records = []
        self.btn_export.setEnabled(False)

        filters = self._collect_filters()
        active  = [k for k, v in filters.items() if v is not None]
        self._log(
            f"Extracting with {len(active)} active filter(s): "
            f"{', '.join(active) if active else 'none — full dataset'}"
        )
        self._set_busy(True)

        self._worker = _ExtractWorker(filters)
        self._thread = QThread(self)
        self._worker.moveToThread(self._thread)

        self._thread.started.connect(self._worker.run)
        self._worker.progress.connect(self._on_progress)
        self._worker.finished.connect(self._on_finished)
        self._worker.error.connect(self._on_error)

        # Quit thread when worker signals done or error
        self._worker.finished.connect(self._thread.quit)
        self._worker.error.connect(self._thread.quit)
        self._thread.finished.connect(self._cleanup_thread)

        self._thread.start()

    # =========================================================================
    # Worker callbacks
    # =========================================================================

    def _on_progress(self, pct: int, msg: str) -> None:
        self.progress.setValue(pct)
        self.progress.setFormat(f"{pct}%  —  {msg}")
        self._log(f"[{pct:3d}%]  {msg}")

    def _on_finished(self, records: list, raw: int) -> None:
        self._records   = records
        self._raw_count = raw
        self.progress.setValue(100)
        self.progress.setFormat("Done")
        n = len(records)

        if n == 0:
            self._log("⚠  No outbreaks match the current filters.", "#e67e22")
            self.lbl_summary.setText(
                "⚠  No matching outbreaks — try widening your filters."
            )
        else:
            self._log(f"✔  {n:,} unique outbreaks ready for mapping.", "#2ecc71")
            self.lbl_summary.setText(
                f"📊  {raw:,} CSV rows scanned · {n:,} outbreak points plotted"
            )
            self.btn_export.setEnabled(True)
            self._render_map(records)

        self._set_busy(False)

    def _on_error(self, msg: str) -> None:
        self._log(f"✖  ERROR\n{msg}", "#e74c3c")
        self.lbl_summary.setText("✖  Extraction failed — see log panel.")
        self._set_busy(False)

    def _cleanup_thread(self) -> None:
        if self._thread is not None:
            self._thread.deleteLater()
            self._thread = None
        if self._worker is not None:
            self._worker.deleteLater()
            self._worker = None

    # =========================================================================
    # Map rendering
    # =========================================================================

    def _render_map(self, records: list) -> None:
        name    = self.le_layer.text().strip() or "WAHIS Outbreaks"
        style   = self.cb_style.currentData() or STYLE_GRADUATED
        field   = self.cb_field.currentData() or "cases"
        project = QgsProject.instance()

        layer = build_layer(records, name=name)
        if not (layer and layer.isValid()):
            self._log("✖  Layer creation failed.", "#e74c3c")
            return

        if self.chk_basemap.isChecked():
            add_osm_basemap(project)

        add_layer_to_project(layer, project, style=style, field=field)
        self.iface.mapCanvas().zoomToFullExtent()
        self.iface.mapCanvas().refresh()
        self._log(f"✔  Layer '{name}' added to the map.")

    # =========================================================================
    # Button actions
    # =========================================================================

    def _on_reset(self) -> None:
        for cb in (
            self.cb_disease, self.cb_country, self.cb_region,
            self.cb_terra,   self.cb_epi,     self.cb_wild,
            self.cb_cluster, self.cb_reason,  self.cb_report,
            self.cb_species, self.cb_style,   self.cb_field,
        ):
            cb.setCurrentIndex(0)
        self.chk_date.setChecked(False)
        self.le_layer.setText("WAHIS Outbreaks")
        self._log("Filters reset to defaults.")

    def _on_export(self) -> None:
        if not self._records:
            return

        path, _ = QFileDialog.getSaveFileName(
            self, "Export filtered outbreaks", "wahis_filtered.csv",
            "CSV files (*.csv)",
        )
        if not path:
            return

        try:
            fieldnames = list(self._records[0].keys())
            with open(path, "w", newline="", encoding="utf-8") as fh:
                writer = csv.DictWriter(fh, fieldnames=fieldnames)
                writer.writeheader()
                writer.writerows(self._records)
            self._log(
                f"✔  Exported {len(self._records):,} rows → {path}", "#2ecc71"
            )
        except OSError as exc:
            self._log(f"✖  Export failed: {exc}", "#e74c3c")

    def _on_reload(self) -> None:
        if self._thread and self._thread.isRunning():
            QMessageBox.information(
                self, "Busy",
                "An extraction is in progress. Please wait for it to finish."
            )
            return
        flush_cache()
        self._ready = False
        self.btn_extract.setEnabled(False)
        self.btn_reset.setEnabled(False)
        self.log.clear()
        self._log("Cache cleared — reloading bundled dataset …")
        self._load_metadata()

    # =========================================================================
    # Utilities
    # =========================================================================

    def _log(self, msg: str, colour: str = "#a8b2c1") -> None:
        html = f'<span style="color:{colour};">{msg}</span>'
        self.log.append(html)
        # Also write to QGIS message log (plain text)
        plain = msg.replace("<br>", "\n")
        QgsMessageLog.logMessage(plain, "WAHISPlugin", Qgis.Info)

    def _set_busy(self, busy: bool) -> None:
        self.btn_extract.setEnabled(not busy)
        self.btn_reset.setEnabled(not busy)
        self.btn_reload.setEnabled(not busy)
        if not busy:
            # Don't reset progress bar text immediately; let user read it
            pass

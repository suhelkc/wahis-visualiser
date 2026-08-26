# -*- coding: utf-8 -*-
"""
wahis_plugin.py
===============
Main plugin class. Registers a toolbar button and Plugins menu entry
that open the WAHIS dialog. Handles plugin load/unload lifecycle safely.

Repository : https://github.com/suhelkc/wahis-visualiser
Author     : Suhel KC <suhel.kc@yahoo.com>
Licence    : MIT
"""

import os

from qgis.core import QgsApplication
from qgis.PyQt.QtGui import QIcon
from qgis.PyQt.QtWidgets import QAction

from .wahis_dialog import WAHISDialog

PLUGIN_DIR = os.path.dirname(__file__)


class WAHISPlugin:
    """QGIS plugin wrapper — toolbar icon + menu entry."""

    def __init__(self, iface):
        self.iface  = iface
        self.action = None
        self.dialog = None

    # ------------------------------------------------------------------
    def initGui(self):  # noqa: N802  (QGIS convention)
        icon_path = os.path.join(PLUGIN_DIR, "icon.png")
        icon = (QIcon(icon_path) if os.path.isfile(icon_path)
                else QgsApplication.getThemeIcon("mActionAddOgrLayer.svg"))

        self.action = QAction(icon, "WAHIS Outbreak Visualiser",
                              self.iface.mainWindow())
        self.action.setToolTip(
            "Visualise WAHIS (WOAH) animal disease outbreaks — bundled dataset"
        )
        self.action.triggered.connect(self._open_dialog)

        self.iface.addPluginToMenu("&WAHIS Visualiser", self.action)
        self.iface.addToolBarIcon(self.action)

    # ------------------------------------------------------------------
    def unload(self):
        self.iface.removePluginMenu("&WAHIS Visualiser", self.action)
        self.iface.removeToolBarIcon(self.action)

        if self.dialog is not None:
            self.dialog.close()
            self.dialog.deleteLater()
            self.dialog = None

        if self.action is not None:
            self.action.deleteLater()
            self.action = None

    # ------------------------------------------------------------------
    def _open_dialog(self):
        if self.dialog is None:
            self.dialog = WAHISDialog(self.iface, self.iface.mainWindow())
            # When the dialog is closed with the X button, release it so
            # next open re-creates it fresh (avoids stale state).
            self.dialog.finished.connect(self._on_dialog_closed)

        self.dialog.show()
        self.dialog.raise_()
        self.dialog.activateWindow()

    def _on_dialog_closed(self):
        # Allow garbage collection; next click will create a new instance.
        if self.dialog is not None:
            self.dialog.deleteLater()
            self.dialog = None

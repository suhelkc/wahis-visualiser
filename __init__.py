# -*- coding: utf-8 -*-
"""
WAHIS Outbreak Visualiser — QGIS Plugin
========================================
Entry point required by the QGIS plugin loader.
Registers the WAHISPlugin class with the QGIS interface.

Repository : https://github.com/suhelkc/wahis-visualiser
Author     : Suhel KC <suhel.kc@yahoo.com>
Version    : 1.0.0
Licence    : MIT
"""


def classFactory(iface):  # noqa: N802
    from .wahis_plugin import WAHISPlugin
    return WAHISPlugin(iface)

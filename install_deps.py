# -*- coding: utf-8 -*-
"""
install_deps.py
===============
Run this script once from the QGIS Python console to install/confirm
required Python packages (pandas, numpy).

Usage – in QGIS Python console:
    exec(open(r"C:/path/to/wahis_visualiser/install_deps.py").read())
"""

import subprocess
import sys


def _pip(*args):
    cmd = [sys.executable, "-m", "pip", "--quiet", *args]
    print(f"Running: {' '.join(cmd)}")
    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.returncode != 0:
        print("STDOUT:", result.stdout)
        print("STDERR:", result.stderr)
        return False
    return True


pkgs = [("pandas", "pandas>=1.3"), ("numpy", "numpy>=1.21")]

print("=== WAHIS Visualiser – dependency check ===")
for mod, spec in pkgs:
    try:
        __import__(mod)
        print(f"  ✔  {mod} already installed")
    except ImportError:
        print(f"  ↓  Installing {spec} …")
        if _pip("install", spec):
            print(f"  ✔  {mod} installed successfully")
        else:
            print(f"  ✖  Failed to install {mod}. "
                  "Try running QGIS as Administrator and retry.")

print("Done.")

# -*- coding: utf-8 -*-
# SPDX-License-Identifier: LGPL-2.1-or-later
# SPDX-FileCopyrightText: 2026 Peter Gottwald <yachtdesign@peter-gottwald.de>

"""icons.py - SVG-Icon-Loader für die ShipDesign-Workbench."""
import os
try:
    from PySide6 import QtGui
except ImportError:
    from PySide2 import QtGui

_ICON_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "icons")
_CACHE = {}


def load_icon(name):
    """SVG-Icon aus dem icons/-Unterordner laden. Gibt QIcon oder None zurück."""
    if name in _CACHE:
        return _CACHE[name]
    path = os.path.join(_ICON_DIR, name)
    if not os.path.exists(path):
        return None
    ic = QtGui.QIcon(path)
    if ic.isNull():
        return None
    _CACHE[name] = ic
    return ic

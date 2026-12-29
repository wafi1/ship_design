# -*- coding: utf-8 -*-
# SPDX-License-Identifier: LGPL-2.1-or-later
# SPDX-FileCopyrightText: 2026 Peter Gottwald <yachtdesign@peter-gottwald.de>

"""
Task panel "Additional Structure" - its own panel, separate from the combined hull panel (task_panel.py).

Tabs:
  Deck    -> additional_structure/deck.py
  Transom -> additional_structure/transom.py
  Watertight -> additional_structure/bow_hole.py (bow plate, connection check, solid)

Open with:  import additional_structure_panel; additional_structure_panel.open_panel()
"""
import importlib
import sys
import traceback

import FreeCAD as App
import FreeCADGui as Gui
try:
    from PySide import QtWidgets
except ImportError:
    from PySide6 import QtWidgets


import icons 

from additional_structure import deck as deck_mod
from additional_structure import transom as transom_mod
from additional_structure import bow_hole as bow_hole_mod

# While developing: reload the structure modules every time the panel is opened
DEV_RELOAD = True

_ACTIVE = None      # the currently open AdditionalStructurePanel (if any)


def _error_widget(tb):
    w = QtWidgets.QPlainTextEdit()
    w.setReadOnly(True)
    w.setPlainText("This tab could not be created:\n\n" + tb)
    return w


class AdditionalStructurePanel:
    def __init__(self):
        self._closed = False
        doc = App.ActiveDocument

        self.form = QtWidgets.QWidget()
        self.form.setWindowTitle("Additional Structure")
        self.form.resize(560, 520)
        lay = QtWidgets.QVBoxLayout(self.form)

        self.tabs = QtWidgets.QTabWidget()
        lay.addWidget(self.tabs)

        self.tab_objs = []
        self._add_tab("Deck",       lambda: deck_mod.DeckPanel(doc),       "deck.svg")
        self._add_tab("Transom",    lambda: transom_mod.TransomPanel(doc), "transom.svg")
        self._add_tab("Watertight", lambda: bow_hole_mod.BowHolePanel(doc), "watertight.svg")

    def _add_tab(self, title, factory, icon_name=None):
        try:
            tab = factory()
            icon = icons.load_icon(icon_name) if icon_name else None
            if icon is not None:
                self.tabs.addTab(tab.form, icon, title)
            else:
                self.tabs.addTab(tab.form, title)
            self.tab_objs.append(tab)
        except Exception:
            tb = traceback.format_exc()
            App.Console.PrintError("Tab '%s' failed:\n%s\n" % (title, tb))
            self.tabs.addTab(_error_widget(tb), title)

    def getStandardButtons(self):
        return QtWidgets.QDialogButtonBox.Close

    def cleanup(self):
        """Release everything the tabs hold. Safe to call twice."""
        if self._closed:
            return
        self._closed = True
        for tab in self.tab_objs:
            try:
                tab.reject()
            except Exception:
                App.Console.PrintError(traceback.format_exc() + "\n")

    def _finish(self):
        global _ACTIVE
        self.cleanup()
        if _ACTIVE is self:
            _ACTIVE = None
        Gui.Control.closeDialog()
        return True

    def accept(self):
        return self._finish()

    def reject(self):
        return self._finish()


def open_panel():
    global _ACTIVE
    if _ACTIVE is not None:
        try:
            _ACTIVE.cleanup()
        except Exception:
            pass
        _ACTIVE = None
    other = sys.modules.get("task_panel")           # only one task dialog can be open at a time
    if other is not None and getattr(other, "_ACTIVE", None) is not None:
        try:
            other._ACTIVE.cleanup()
            other._ACTIVE = None
        except Exception:
            pass
    try:
        if Gui.Control.activeDialog():
            Gui.Control.closeDialog()
    except Exception:
        pass
    if DEV_RELOAD:
        try:
            importlib.reload(deck_mod)
            importlib.reload(transom_mod)
            importlib.reload(bow_hole_mod)
        except Exception:
            App.Console.PrintError("Reloading deck.py failed:\n" + traceback.format_exc() + "\n")
    _ACTIVE = AdditionalStructurePanel()
    Gui.Control.showDialog(_ACTIVE)

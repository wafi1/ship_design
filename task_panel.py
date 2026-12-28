# -*- coding: utf-8 -*-
# SPDX-License-Identifier: LGPL-2.1-or-later
# SPDX-FileCopyrightText: 2026 Peter Gottwald <yachtdesign@peter-gottwald.de>


import importlib
import sys
import traceback

import FreeCAD as App
import FreeCADGui as Gui
try:
    from PySide import QtWidgets
except ImportError:
    from PySide6 import QtWidgets

import icons   # <- NEU

import hull          as hull_mod
import curvature     as curv_mod
import linien        as lin_mod


# While developing: reload hull.py every time the panel is opened, so code changes take effect
# without restarting FreeCAD.
DEV_RELOAD = True

_ACTIVE = None      # the currently open CombinedPanel (if any)


def _error_widget(tb):
    w = QtWidgets.QPlainTextEdit()
    w.setReadOnly(True)
    w.setPlainText("This tab could not be created:\n\n" + tb)
    return w


class CombinedPanel:
    def __init__(self):
        self._closed = False
        doc = App.ActiveDocument or App.newDocument("AutoYacht")

        self.form = QtWidgets.QWidget()
        self.form.setWindowTitle("Yacht Tools")
        self.form.resize(560, 720)
        lay = QtWidgets.QVBoxLayout(self.form)

        self.tabs = QtWidgets.QTabWidget()
        lay.addWidget(self.tabs)

        # A failing tab must not prevent the others (especially Hull) from opening.
        # --- Tab 1: Hull ---
        

        # ... in CombinedPanel.__init__:
        self.hull_tab = self._add_tab(
            "Hull", lambda: hull_mod.HullPanel(hull_mod.ensure_hull(doc)), "hull.svg")
        self.curv_tab = self._add_tab(
            "Curvature", lambda: curv_mod.CurvaturePanel(doc), "curvature.svg")
        self.lin_tab = self._add_tab(
            "Lines Plan", lambda: lin_mod.LinesPlanPanel(), "lines_plan.svg")

        self.tabs.currentChanged.connect(self._on_tab)

    def _add_tab(self, title, factory, icon_name=None):
        try:
            tab = factory()
            icon = icons.load_icon(icon_name) if icon_name else None
            if icon is not None:
                self.tabs.addTab(tab.form, icon, title)
            else:
                self.tabs.addTab(tab.form, title)
            return tab
        except Exception:
            tb = traceback.format_exc()
            App.Console.PrintError("Tab '%s' failed:\n%s\n" % (title, tb))
            self.tabs.addTab(_error_widget(tb), title)
            return None

    # Hide the hull when switching to the curvature tab, otherwise show it
    def _on_tab(self, idx):
        doc = App.ActiveDocument
        if doc is None:
            return
        for name in ("hull", "Rumpf", "deck", "transom"):
            o = doc.getObject(name)
            if o and o.ViewObject:
                o.ViewObject.Visibility = (idx != 1)

    def getStandardButtons(self):
        return QtWidgets.QDialogButtonBox.Close

    def cleanup(self):
        """Release everything the tabs hold (view callbacks, helper objects). Safe to call twice."""
        if self._closed:
            return
        self._closed = True
        for tab in (self.hull_tab, self.curv_tab, self.lin_tab):
            if tab is None:
                continue
            try:
                tab.reject()
            except Exception:
                App.Console.PrintError(traceback.format_exc() + "\n")
        doc = App.ActiveDocument
        if doc:
            for name in ("hull", "Rumpf", "deck", "transom"):
                o = doc.getObject(name)
                if o and o.ViewObject:
                    o.ViewObject.Visibility = True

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
    # a panel that is still open (or was not closed properly): release it first
    if _ACTIVE is not None:
        try:
            _ACTIVE.cleanup()
        except Exception:
            pass
        _ACTIVE = None
    other = sys.modules.get("additional_structure_panel")     # only one task dialog can be open at a time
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
            importlib.reload(hull_mod)
        except Exception:
            App.Console.PrintError("Reloading hull.py failed:\n" + traceback.format_exc() + "\n")
    _ACTIVE = CombinedPanel()
    Gui.Control.showDialog(_ACTIVE)

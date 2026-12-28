# -*- coding: utf-8 -*-
"""GUI für frames_to_rep.py (DXF/CSV -> AutoYacht-REP) in der ShipDesign-Workbench."""
import os
import traceback

try:
    from PySide import QtCore, QtWidgets      # FreeCAD
except ImportError:
    from PySide6 import QtCore, QtWidgets

try:
    from . import frames_to_rep as f2r        # shipdesign als Paket
except ImportError:
    import frames_to_rep as f2r               # Dateien liegen im Mod-Ordner

AXES = ["XYZ", "XZY", "YXZ", "YZX", "ZXY", "ZYX"]
# Vorgaben in mm: (stem_tol, stem_snap, stem_dz)
TOL_MM = (50.0, 200.0, 150.0)


class FramesToRepDialog(QtWidgets.QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Re-design")
        self.resize(640, 660)
        main = QtWidgets.QVBoxLayout(self)
        head = QtWidgets.QLabel("Re-design")
        head.setStyleSheet("font-size: 16pt; font-weight: bold;")
        main.addWidget(head)

        # --- Dateien
        form = self._group(main, "Files")
        self.ed_in = self._file_row(form, "Frames (DXF/CSV)", self._pick_input)
        self.ed_stems = self._file_row(form, "Stem DXF (optional)", self._pick_stems)
        self.ed_out = self._file_row(form, "REP output", self._pick_output)

        tabs = QtWidgets.QTabWidget()
        main.addWidget(tabs)

        # --- Kurven
        form = self._tab(tabs, "Curves")
        self.sp_n = QtWidgets.QSpinBox()
        self.sp_n.setRange(3, 64)
        self.sp_n.setValue(8)
        form.addRow("Control points per curve", self.sp_n)
        self.cb_deg = QtWidgets.QComboBox()
        self.cb_deg.addItems(["1 – chine", "2 – quadratic", "3 – cubic"])
        self.cb_deg.setCurrentIndex(1)
        form.addRow("Degree", self.cb_deg)
        self.chk_bow = QtWidgets.QCheckBox("Bow is at the largest x in the file")
        form.addRow("Orientation", self.chk_bow)
        self.sp_curv = self._dspin(0.5, 0.0, 1.0, 2, 0.1)
        form.addRow("Point clustering at bends", self.sp_curv)
        self.sp_keel = self._dspin(0.01, 0.0, 0.5, 3, 0.005)
        form.addRow("Keel snap (fraction of half breadth)", self.sp_keel)
        self.sp_chine = self._dspin(0.0, 0.0, 180.0, 1, 5.0)
        self.sp_chine.setSpecialValueText("off")
        form.addRow("Chine angle → key point (°)", self.sp_chine)

        # --- DXF
        form = self._tab(tabs, "DXF options")
        self.ed_layers = QtWidgets.QLineEdit()
        self.ed_skip = QtWidgets.QLineEdit()
        self.ed_stemlayers = QtWidgets.QLineEdit(", ".join(f2r._STEM_WORDS))
        for ed in (self.ed_layers, self.ed_skip):
            ed.setPlaceholderText("Name fragments, comma separated")
        form.addRow("Only these layers", self.ed_layers)
        form.addRow("Skip layers", self.ed_skip)
        form.addRow("Stem layers", self.ed_stemlayers)
        self.cb_frame_axes = self._axes_combo("ZXY")
        self.cb_stem_axes = self._axes_combo("XZY")
        form.addRow("Frame axes (file axes for x,y,z)", self.cb_frame_axes)
        form.addRow("Stem axes (file axes for x,y,z)", self.cb_stem_axes)
        btn = QtWidgets.QPushButton("Show layers")
        btn.clicked.connect(self._show_layers)
        form.addRow("", btn)

        # --- Steven
        form = self._tab(tabs, "Stems")
        self.cb_unit = QtWidgets.QComboBox()
        self.cb_unit.addItems(["mm", "m"])
        form.addRow("File units", self.cb_unit)
        self.chk_stem_end = QtWidgets.QCheckBox("Use bow stem as end curve")
        self.chk_stem_end.setChecked(True)
        form.addRow("", self.chk_stem_end)
        self.sp_tol = self._dspin(TOL_MM[0], 0.0, 1e6, 3, 10.0)
        self.sp_snap = self._dspin(TOL_MM[1], 0.0, 1e6, 3, 10.0)
        self.sp_dz = self._dspin(TOL_MM[2], 0.0, 1e6, 3, 10.0)
        self.sp_gap = self._dspin(0.0, 0.0, 1e6, 3, 10.0)
        self.sp_gap.setSpecialValueText("automatic (4 %)")
        form.addRow("“On stem” tolerance", self.sp_tol)
        form.addRow("Snap keel points to stem up to", self.sp_snap)
        form.addRow("Insert frames above Δz (0 = off)", self.sp_dz)
        form.addRow("Minimum bow stem gap", self.sp_gap)
        self.cb_unit.currentTextChanged.connect(self._unit_changed)

        # --- Bericht und Knöpfe
        self.log = QtWidgets.QPlainTextEdit()
        self.log.setReadOnly(True)
        self.log.setLineWrapMode(QtWidgets.QPlainTextEdit.NoWrap)
        main.addWidget(self.log, 1)
        row = QtWidgets.QHBoxLayout()
        row.addStretch(1)
        for text, slot in (("Convert", self._convert), ("Close", self.close)):
            b = QtWidgets.QPushButton(text)
            b.clicked.connect(slot)
            row.addWidget(b)
        main.addLayout(row)

    # ---------------------------------------------------------- Aufbau
    def _group(self, layout, title):
        box = QtWidgets.QGroupBox(title)
        layout.addWidget(box)
        return QtWidgets.QFormLayout(box)

    def _tab(self, tabs, title):
        page = QtWidgets.QWidget()
        tabs.addTab(page, title)
        return QtWidgets.QFormLayout(page)

    def _file_row(self, form, label, slot):
        w = QtWidgets.QWidget()
        h = QtWidgets.QHBoxLayout(w)
        h.setContentsMargins(0, 0, 0, 0)
        ed = QtWidgets.QLineEdit()
        b = QtWidgets.QPushButton("…")
        b.clicked.connect(slot)
        h.addWidget(ed)
        h.addWidget(b)
        form.addRow(label, w)
        return ed

    def _dspin(self, value, lo, hi, decimals, step):
        s = QtWidgets.QDoubleSpinBox()
        s.setRange(lo, hi)
        s.setDecimals(decimals)
        s.setSingleStep(step)
        s.setValue(value)
        return s

    def _axes_combo(self, default):
        c = QtWidgets.QComboBox()
        c.addItems(AXES)
        c.setCurrentText(default)
        return c

    def _unit_changed(self, unit):
        f = 1.0 if unit == "mm" else 0.001
        for spin, mm in zip((self.sp_tol, self.sp_snap, self.sp_dz), TOL_MM):
            spin.setValue(mm * f)
            spin.setSingleStep(10.0 * f)
        self.sp_gap.setValue(0.0)
        self.sp_gap.setSingleStep(10.0 * f)

    # ---------------------------------------------------------- Dateien
    def _last_dir(self):
        return QtCore.QSettings("StowMind", "ShipDesign").value("frames_to_rep/dir", "") or ""

    def _open(self, title, filt):
        path = QtWidgets.QFileDialog.getOpenFileName(self, title, self._last_dir(), filt)[0]
        if path:
            QtCore.QSettings("StowMind", "ShipDesign").setValue(
                "frames_to_rep/dir", os.path.dirname(path))
        return path

    def _pick_input(self):
        path = self._open("Frames", "DXF / CSV (*.dxf *.DXF *.csv *.txt);;All (*)")
        if path:
            self.ed_in.setText(path)
            self.ed_out.setText(os.path.splitext(path)[0] + ".rep")

    def _pick_stems(self):
        path = self._open("Stems", "DXF (*.dxf *.DXF);;All (*)")
        if path:
            self.ed_stems.setText(path)

    def _pick_output(self):
        start = self.ed_out.text() or self._last_dir()
        path = QtWidgets.QFileDialog.getSaveFileName(self, "Save REP", start, "REP (*.rep)")[0]
        if path:
            self.ed_out.setText(path if path.lower().endswith(".rep") else path + ".rep")

    # ---------------------------------------------------------- Aktionen
    @staticmethod
    def _split(text):
        return [w.strip() for w in text.split(",") if w.strip()] or None

    def _show_layers(self):
        try:
            path = self.ed_in.text().strip()
            if not path.lower().endswith(".dxf"):
                raise ValueError("Please select a DXF file first.")
            self.log.setPlainText("\n".join(f2r.list_layers(path)))
        except Exception as e:
            self.log.setPlainText("Error: %s" % e)

    def _convert(self):
        src = self.ed_in.text().strip()
        if not os.path.isfile(src):
            self.log.setPlainText("Error: input file not found.")
            return
        stems = self.ed_stems.text().strip() or None
        if stems and not os.path.isfile(stems):
            self.log.setPlainText("Error: stem DXF not found.")
            return
        out = self.ed_out.text().strip() or os.path.splitext(src)[0] + ".rep"
        if os.path.abspath(out) == os.path.abspath(src):
            self.log.setPlainText("Error: output would overwrite the input file.")
            return

        opts = {}
        if src.lower().endswith(".dxf"):
            opts = dict(stem_words=self._split(self.ed_stemlayers.text()) or f2r._STEM_WORDS,
                        layers=self._split(self.ed_layers.text()),
                        skip_layers=self._split(self.ed_skip.text()),
                        frame_axes=self.cb_frame_axes.currentText(),
                        chine_angle=self.sp_chine.value() or None)

        QtWidgets.QApplication.setOverrideCursor(QtCore.Qt.WaitCursor)
        try:
            f2r.build.info = []
            rep, report = f2r.convert(
                src, out, self.sp_n.value(), self.cb_deg.currentIndex() + 1,
                self.chk_bow.isChecked(), curv=self.sp_curv.value(),
                keel_snap=self.sp_keel.value(), stems_path=stems,
                stem_end="bow" if stems and self.chk_stem_end.isChecked() else None,
                stem_tol=self.sp_tol.value(), stem_axes=self.cb_stem_axes.currentText(),
                stem_snap=self.sp_snap.value(), stem_dz=self.sp_dz.value(),
                stem_gap=self.sp_gap.value() or None, **opts)
            self.log.setPlainText("Written: %s\n\n%s" % (rep, "\n".join(report)))
            QtWidgets.QApplication.clipboard().setText(rep)
            self.log.appendPlainText("\nPath copied to the clipboard. "
                                     "Now load it with “Import” in the Hull tab.")
        except ValueError as e:
            self.log.setPlainText("Error: %s" % e)
        except Exception:
            self.log.setPlainText(traceback.format_exc())
        finally:
            QtWidgets.QApplication.restoreOverrideCursor()


_dialog = None


def show_dialog():
    global _dialog
    import FreeCADGui
    if _dialog is None:
        _dialog = FramesToRepDialog(FreeCADGui.getMainWindow())
    _dialog.show()
    _dialog.raise_()
    _dialog.activateWindow()

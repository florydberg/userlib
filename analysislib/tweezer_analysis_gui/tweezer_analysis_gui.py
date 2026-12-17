"""Desktop controls for the tweezer multishot analysis."""
from __future__ import annotations

import json
import math
import ntpath
import random
import re
import tempfile
from dataclasses import asdict
from pathlib import Path

import numpy as np
import pandas as pd
from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg, NavigationToolbar2QT
from matplotlib.backends.qt_compat import QtCore, QtGui, QtWidgets

import tweezer_analysis_backend as analysis


Qt = QtCore.Qt
AXES = ("X", "Y", "Series")
METRICS = ("survival", "fluorescence", "occupancy")
SEQUENCE = re.compile(r"^(\d{4}-\d{2}-\d{2})_(\d{4,})_")
METADATA = {"filepath", "sequence", "sequence_index", "run time", "run number",
            "run_number", "run repeat", "run_repeat", "n_runs", "n runs",
            "sequence id", "sequence_id", "agnostic_path", "script", "labscript"}

STYLE = """
QMainWindow { background: #edf2f6; }
QWidget { color: #172f43; font-size: 13px; }
QLabel#title { font-size: 25px; font-weight: 650; color: #13314a; }
QLabel#muted { color: #50677b; }
QLabel#panelTitle { font-size: 15px; font-weight: 650; }
QLabel#siteCoordinate { font-size: 11px; color: #50677b; }
QFrame#card { background: #ffffff; border: 1px solid #d6e0e9; border-radius: 8px; }
QTabWidget::pane { border: 1px solid #d6e0e9; background: #ffffff; }
QTabBar::tab { background: #e6edf3; border: 1px solid #d6e0e9; padding: 8px 13px; }
QTabBar::tab:selected { background: #ffffff; color: #0e5573; }
QPushButton, QComboBox, QLineEdit, QSpinBox {
    background: #ffffff; border: 1px solid #c5d3df; border-radius: 4px; padding: 5px 8px;
}
QPushButton:hover { background: #e8f4fa; }
QPushButton:disabled, QComboBox:disabled, QLineEdit:disabled, QSpinBox:disabled {
    color: #657887; background: #eef2f5;
}
QPushButton#primary { background: #126686; color: white; font-weight: 650; padding: 7px 14px; }
QPushButton#primary:hover { background: #0e5573; }
QPushButton#primary:disabled { background: #c5d3df; color: #40596e; }
QPushButton#site { padding: 0px; font-size: 11px; }
QPushButton#site:checked { background: #d7eff8; border-color: #3b94b0; color: #083d54; }
QListWidget { border: 1px solid #d6e0e9; background: #fbfdff; }
QListWidget::item { padding: 4px 2px; }
QListWidget::item:selected { background: #e5f2f8; color: #14324a; }
QScrollArea { border: none; background: white; }
"""


def read_lyse():
    import lyse

    return lyse.data()


def sequence_rows(dataframe):
    """Map date and sequence ID to positional rows in Lyse's table."""
    paths = analysis.global_series(dataframe, "filepath")
    groups = {}
    seen = set()
    for pos, path in enumerate(paths):
        path = analysis.string(path)
        key_path = ntpath.normcase(ntpath.normpath(path)) if "\\" in path else path
        if not path or key_path in seen:
            continue
        seen.add(key_path)
        basename = ntpath.basename(path)
        match = SEQUENCE.match(basename)
        if match:
            day, number = match.groups()
            label = f"{day}  /  {number}"
        else:
            label = f"Other  /  {ntpath.dirname(path) or basename}"
        groups.setdefault(label, []).append(pos)
    return dict(sorted(groups.items()))


def analyzer_columns(dataframe):
    if analysis.ANALYSER_GROUP not in dataframe:
        raise ValueError("Run FluoAnalyser_tweez on these shots in Lyse first.")
    results = dataframe[analysis.ANALYSER_GROUP].copy()
    if isinstance(results.columns, pd.MultiIndex):
        results.columns = results.columns.get_level_values(0)
    return results.dropna(axis=1, how="all")


def numeric_globals(dataframe):
    """Identify usable scan axes from scalar global columns."""
    varying, fixed = [], []
    for column in dataframe.columns:
        if isinstance(column, tuple):
            name, *levels = column
            if any(level not in ("", None) for level in levels):
                continue
        else:
            name = column
        if not isinstance(name, str) or name in METADATA or name.startswith("Analysis_"):
            continue
        try:
            values = analysis.numeric_column(dataframe, name)
        except (TypeError, ValueError):
            continue
        finite = values[np.isfinite(values)]
        if len(finite):
            (varying if np.min(finite) < np.max(finite) else fixed).append(name)
    return sorted(set(varying), key=str.casefold), sorted(set(fixed), key=str.casefold)


def label(text, name=""):
    widget = QtWidgets.QLabel(text)
    widget.setTextFormat(Qt.TextFormat.PlainText)
    if name:
        widget.setObjectName(name)
    return widget


def scroll_tab():
    scroll = QtWidgets.QScrollArea()
    scroll.setWidgetResizable(True)
    body = QtWidgets.QWidget()
    body.setStyleSheet("background: white;")
    scroll.setWidget(body)
    return scroll, body


class TweezerWindow(QtWidgets.QMainWindow):
    def __init__(self, data_loader=read_lyse):
        super().__init__()
        self.data_loader = data_loader
        self.dataframe = pd.DataFrame()
        self.dataset = pd.DataFrame()
        self.sequences = {}
        self.manager = None
        self.fields = {}
        self.metrics = {}
        self.site_buttons = {}
        self.active_sites = set()
        self.trace_sites = set()
        self.grid_rows = self.grid_cols = 0
        self.figure_views = {}
        self.canvas = None

        self.setWindowTitle("Tweezer Analysis")
        self.setStyleSheet(STYLE)
        self.resize(1240, 800)
        self.setMinimumSize(830, 565)
        root = QtWidgets.QWidget()
        self.setCentralWidget(root)
        layout = QtWidgets.QVBoxLayout(root)
        layout.setContentsMargins(17, 12, 17, 14)
        layout.setSpacing(10)

        header = QtWidgets.QHBoxLayout()
        header.addWidget(label("Tweezer Analysis", "title"))
        header.addStretch()
        self.connection = label("Waiting for Lyse", "muted")
        header.addWidget(self.connection)
        refresh = QtWidgets.QPushButton("Refresh from Lyse")
        refresh.clicked.connect(self.refresh)
        header.addWidget(refresh)
        layout.addLayout(header)

        splitter = QtWidgets.QSplitter(Qt.Orientation.Horizontal)
        layout.addWidget(splitter, 1)
        controls = QtWidgets.QWidget()
        side = QtWidgets.QVBoxLayout(controls)
        side.setContentsMargins(0, 0, 9, 0)
        side.setSpacing(8)
        side.addWidget(label("Sequences", "panelTitle"))
        self.sequence_list = QtWidgets.QListWidget()
        self.sequence_list.setMaximumHeight(153)
        self.sequence_list.itemChanged.connect(self.selection_changed)
        side.addWidget(self.sequence_list)
        self.source_summary = label("No shots selected", "muted")
        self.source_summary.setWordWrap(True)
        side.addWidget(self.source_summary)

        tabs = QtWidgets.QTabWidget()
        side.addWidget(tabs, 1)
        self.add_scan_tab(tabs)
        self.add_plots_tab(tabs)
        self.add_tweezers_tab(tabs)
        buttons = QtWidgets.QHBoxLayout()
        self.reset = QtWidgets.QPushButton("Use saved settings")
        self.reset.clicked.connect(self.load_settings)
        buttons.addWidget(self.reset)
        buttons.addStretch()
        self.update_button = QtWidgets.QPushButton("Update plots")
        self.update_button.setObjectName("primary")
        self.update_button.clicked.connect(self.update_plots)
        buttons.addWidget(self.update_button)
        side.addLayout(buttons)
        splitter.addWidget(controls)

        results = QtWidgets.QFrame()
        results.setObjectName("card")
        results_layout = QtWidgets.QVBoxLayout(results)
        results_layout.setContentsMargins(13, 9, 13, 10)
        result_header = QtWidgets.QHBoxLayout()
        result_header.addWidget(label("Results", "panelTitle"))
        self.figure_picker = QtWidgets.QComboBox()
        self.figure_picker.setSizeAdjustPolicy(QtWidgets.QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.figure_picker.setMinimumContentsLength(12)
        self.figure_picker.currentIndexChanged.connect(self.show_plot)
        result_header.addWidget(self.figure_picker, 1)
        self.overrides_button = QtWidgets.QPushButton("Lyse overrides")
        self.overrides_button.clicked.connect(self.show_lyse_overrides)
        result_header.addWidget(self.overrides_button)
        self.export = QtWidgets.QPushButton("Export PNG + CSV")
        self.export.clicked.connect(self.export_plots)
        result_header.addWidget(self.export)
        results_layout.addLayout(result_header)
        self.figure_stack = QtWidgets.QStackedWidget()
        self.placeholder = label("Select a sequence and click Update plots.", "muted")
        self.placeholder.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.figure_stack.addWidget(self.placeholder)
        results_layout.addWidget(self.figure_stack, 1)
        self.status = label("", "muted")
        self.status.setWordWrap(True)
        results_layout.addWidget(self.status)
        splitter.addWidget(results)
        splitter.setSizes([435, 790])
        splitter.setStretchFactor(1, 1)
        self.update_button.setEnabled(False)
        self.reset.setEnabled(False)
        self.overrides_button.setEnabled(False)
        self.export.setEnabled(False)
        QtCore.QTimer.singleShot(0, self.refresh)

    def combo(self, key, values=()):
        control = QtWidgets.QComboBox()
        for value in values:
            control.addItem(value, value)
        self.fields[f"Analysis_{key}"] = control
        return control

    def line(self, key, placeholder=""):
        control = QtWidgets.QLineEdit()
        control.setPlaceholderText(placeholder)
        self.fields[f"Analysis_{key}"] = control
        return control

    def checkbox(self, key, description):
        control = QtWidgets.QCheckBox(description)
        self.fields[f"Analysis_{key}"] = control
        return control

    def add_scan_tab(self, tabs):
        tab, body = scroll_tab()
        form = QtWidgets.QFormLayout(body)
        self.mode = self.combo("Scan_Mode", ("none", "1D", "2D"))
        form.addRow("Scan mode", self.mode)
        for axis in AXES:
            axis_label = f"{axis} axis" if axis != "Series" else "Series"
            form.addRow(axis_label, self.combo(f"{axis}_Param"))
            units = QtWidgets.QHBoxLayout()
            scale = self.line(f"{axis}_Scale", "Scale factor")
            scale.setMaximumWidth(105)
            units.addWidget(scale)
            units.addWidget(self.line(f"{axis}_Unit", "Unit"))
            form.addRow(f"{axis} scale / unit", units)
        form.addRow("Extra scan globals", self.line("Extra_Scan_Params", "name1, name2"))
        form.addRow("Fixed values", self.line("Fixed_Values", "name=value; other=value"))
        self.mode.currentTextChanged.connect(self.sync_controls)
        tabs.addTab(tab, "Scan")

    def add_plots_tab(self, tabs):
        tab, body = scroll_tab()
        form = QtWidgets.QFormLayout(body)
        metrics = QtWidgets.QHBoxLayout()
        for name in METRICS:
            checkbox = QtWidgets.QCheckBox(name.capitalize())
            self.metrics[name] = checkbox
            metrics.addWidget(checkbox)
        form.addRow("Metrics", metrics)
        pair = self.combo("Survival_Pair", ("1->2", "2->3", "both"))
        form.addRow("Survival pair", pair)
        images = QtWidgets.QHBoxLayout()
        self.images = {}
        for n in (1, 2, 3):
            self.images[n] = QtWidgets.QCheckBox(str(n))
            images.addWidget(self.images[n])
        images.addStretch()
        form.addRow("Images", images)
        traces = self.checkbox("Per_Tweezer", "Per-tweezer traces (1D)")
        traces.toggled.connect(lambda checked: self.site_mode.setCurrentIndex(1) if checked else None)
        form.addRow(traces)
        form.addRow(self.checkbox("Average_Array", "Average occupancy map"))
        form.addRow(self.checkbox("Average_Orca_Image", "Average ORCA camera image"))

        form.addRow("Fit", self.combo("Fit", ("none", *sorted(analysis.VALID_FITS - {"none"}))))
        fit_range = QtWidgets.QHBoxLayout()
        fit_range.addWidget(self.line("Fit_X_Min", "Min"))
        fit_range.addWidget(self.line("Fit_X_Max", "Max"))
        form.addRow("Fit range", fit_range)
        form.addRow("Plot title", self.line("Plot_Name"))
        tabs.addTab(tab, "Plots")

    def add_tweezers_tab(self, tabs):
        tab, body = scroll_tab()
        layout = QtWidgets.QVBoxLayout(body)
        layout.setAlignment(Qt.AlignmentFlag.AlignTop)
        self.site_mode = QtWidgets.QComboBox()
        self.site_mode.addItems(["Sites included in aggregate", "Sites drawn as individual traces"])
        layout.addWidget(self.site_mode)
        actions = QtWidgets.QHBoxLayout()
        for name, selection in (("All", "all"), ("Center 4×4", "center"), ("Clear", "clear")):
            button = QtWidgets.QPushButton(name)
            actions.addWidget(button)
            button.clicked.connect(lambda _, mode=selection: self.select_sites(mode))
        layout.addLayout(actions)

        random_actions = QtWidgets.QHBoxLayout()
        random_actions.addWidget(label("Number of sites"))
        self.random_count = QtWidgets.QSpinBox()
        self.random_count.setMinimum(1)
        self.random_count.setValue(10)
        self.random_count.setAccessibleName("Number of random sites")
        random_actions.addWidget(self.random_count)
        self.random_button = QtWidgets.QPushButton("Select random")
        self.random_button.setToolTip("Draw distinct sites from the current set of eligible tweezers.")
        self.random_button.clicked.connect(lambda: self.select_sites("random"))
        random_actions.addWidget(self.random_button)
        random_actions.addStretch()
        layout.addLayout(random_actions)

        grid_actions = QtWidgets.QHBoxLayout()
        self.row_numbers = QtWidgets.QLineEdit()
        self.column_numbers = QtWidgets.QLineEdit()
        for title, control in (("Rows", self.row_numbers), ("Columns", self.column_numbers)):
            grid_actions.addWidget(label(title))
            control.setPlaceholderText("1,3-5")
            control.setAccessibleName(title)
            control.returnPressed.connect(lambda: self.select_sites("grid"))
            grid_actions.addWidget(control, 1)
        self.grid_select_button = QtWidgets.QPushButton("Select")
        self.grid_select_button.setToolTip("Select all eligible sites in any of the listed rows or columns.")
        self.grid_select_button.clicked.connect(lambda: self.select_sites("grid"))
        grid_actions.addWidget(self.grid_select_button)
        layout.addLayout(grid_actions)

        self.site_summary = label("No tweezer data", "muted")
        self.site_summary.setWordWrap(True)
        layout.addWidget(self.site_summary)
        self.site_grid = QtWidgets.QGridLayout()
        self.site_grid.setSpacing(2)
        layout.addLayout(self.site_grid)
        self.site_mode.currentIndexChanged.connect(self.sync_sites)
        self.sync_sites()
        tabs.addTab(tab, "Tweezers")

    def refresh(self):
        old = self.checked_sequences()
        self.connection.setText("Reading Lyse…")
        QtWidgets.QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            data = self.data_loader()
            groups = sequence_rows(data) if not data.empty else {}
        except Exception as exc:
            self.connection.setText("Could not read Lyse")
            self.status.setText(f"Open Lyse on this computer and load your shots. {exc}")
            return
        finally:
            QtWidgets.QApplication.restoreOverrideCursor()

        self.dataframe, self.sequences = data, groups
        checked = old & groups.keys()
        if not checked and groups:
            checked = {next(reversed(groups))}
        self.sequence_list.blockSignals(True)
        self.sequence_list.clear()
        for name, indices in reversed(list(groups.items())):
            item = QtWidgets.QListWidgetItem(f"{name}   ·   {len(indices)} shots")
            item.setData(Qt.ItemDataRole.UserRole, name)
            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            item.setCheckState(Qt.CheckState.Checked if name in checked else Qt.CheckState.Unchecked)
            self.sequence_list.addItem(item)
        self.sequence_list.blockSignals(False)
        self.connection.setText(f"Lyse connected  ·  {len(data)} shots")
        self.selection_changed(keep_form=bool(checked) and checked == old and not self.dataset.empty)

    def checked_sequences(self):
        return {
            self.sequence_list.item(i).data(Qt.ItemDataRole.UserRole)
            for i in range(self.sequence_list.count())
            if self.sequence_list.item(i).checkState() == Qt.CheckState.Checked
        }

    def selection_changed(self, _item=None, *, keep_form=False):
        checked = self.checked_sequences()
        positions = sorted(pos for name in checked for pos in self.sequences[name])
        selected = self.dataframe.iloc[positions]
        self.dataset = selected.iloc[:0]
        self.clear_results()
        if selected.empty:
            self.source_summary.setText("No shots selected")
            self.status.setText("Load shots in Lyse and select their sequences here.")
        else:
            noun = "sequence" if len(checked) == 1 else "sequences"
            self.source_summary.setText(f"{len(checked)} {noun} · {len(selected)} selected shots")
            try:
                results = analyzer_columns(selected)
                if "tw1_occupied" not in results:
                    raise ValueError("Run FluoAnalyser_tweez on the selected shots in Lyse first.")
                ready = results["tw1_occupied"].notna().to_numpy()
                self.dataset = selected.iloc[np.flatnonzero(ready)]
                self.source_summary.setText(f"{len(checked)} {noun} · {len(self.dataset)} of {len(selected)} shots analyzed")
                if self.load_settings(keep_form=keep_form):
                    self.status.setText("Ready to update plots.")
                else:
                    self.dataset = selected.iloc[:0]
            except (KeyError, ValueError, TypeError) as exc:
                self.dataset = selected.iloc[:0]
                self.status.setText(str(exc))
        enabled = not self.dataset.empty
        self.update_button.setEnabled(enabled)
        self.reset.setEnabled(enabled)
        if not enabled:
            self.build_grid(0, 0, 0)

    def load_settings(self, _checked=False, *, keep_form=False):
        if self.dataset.empty:
            return False
        try:
            saved = self.field_values() if keep_form else {
                name: analysis.get_setting(self.dataset.iloc[-1], name) for name in analysis.DEFAULTS
            }
            if analysis.is_cooling_scan(self.dataset) and not keep_form:
                saved.update(analysis.rearrangement_cooling_defaults(self.dataset))
            self.populate_form(saved, keep_form)
        except (KeyError, ValueError, TypeError) as exc:
            self.status.setText(str(exc))
            return False
        return True

    def populate_form(self, values, keep_form):
        cooling = analysis.is_cooling_scan(self.dataset)
        if cooling:
            # Insufficient reservoirs remain on the initial 10x10 hologram;
            # they must not define the 6x6 target selector or survival.
            target_data = analysis.filter_rearrangement(self.dataset)
            if target_data.empty:
                raise ValueError("No eligible rearrangement shots with a final target array.")
            results = analyzer_columns(target_data)
            rows, cols = analysis.cooling_target_geometry(results)
            n_sites = rows * cols
        else:
            results = analyzer_columns(self.dataset)
            n_sites = analysis.infer_roi_count(results)
            geometry = []
            for field in ("roi_nrows", "roi_ncols"):
                unique = results[field].dropna().unique() if field in results else []
                if len(unique) > 1:
                    raise ValueError("The selected sequences have different tweezer array dimensions.")
                geometry.append(int(unique[0]) if len(unique) else 0)
            rows, cols = geometry
            if rows * cols != n_sites:
                cols = math.ceil(math.sqrt(n_sites))
                rows = math.ceil(n_sites / cols)

        varying, fixed = numeric_globals(self.dataset)
        for axis in AXES:
            field = f"Analysis_{axis}_Param"
            control = self.fields[field]
            current = analysis.string(values[field])
            control.clear()
            control.addItem("Select global…" if axis == "X" else "None", "")
            for name in varying:
                control.addItem(name, name)
            for name in fixed:
                if name == current or (cooling and name in (analysis.REARR_COOL_FREQ, analysis.REARR_COOL_POWER)):
                    control.addItem(f"{name} (constant)", name)

        for name, control in self.fields.items():
            value = values[name]
            if isinstance(control, QtWidgets.QComboBox):
                text = analysis.string(value)
                if name == "Analysis_Scan_Mode" and text.lower() != "none":
                    text = text.upper()
                index = control.findData(text)
                control.setCurrentIndex(max(index, 0))
            elif isinstance(control, QtWidgets.QCheckBox):
                control.setChecked(analysis.truth(value))
            else:
                control.setText(analysis.string(value))
        if not varying and not self.fields["Analysis_X_Param"].currentData():
            self.mode.setCurrentIndex(self.mode.findData("none"))

        requested = {name.lower() for name in analysis.comma_names(values["Analysis_Metric"])}
        available = {
            n for n, suffix in analysis.IMAGE_SUFFIX.items()
            if any(c in results for c in (f"tw1_integral{suffix}", f"tw1_occupied{suffix}"))
        }
        usable_pairs = [
            pair for pair, first, final in (("1->2", 1, 2), ("2->3", 2, 3))
            if all(f"tw1_occupied{analysis.IMAGE_SUFFIX[i]}" in results for i in (first, final))
        ]
        if cooling:
            available &= {2, 3}
            usable_pairs = [pair for pair in usable_pairs if pair == "2->3"]
        if len(usable_pairs) == 2:
            usable_pairs.append("both")
        pair_control = self.fields["Analysis_Survival_Pair"]
        pair_control.clear()
        for pair in usable_pairs or (["2->3"] if cooling else ["1->2"]):
            pair_control.addItem(pair, pair)
        pair_control.setEnabled(bool(usable_pairs))
        pair_control.setCurrentIndex(max(pair_control.findData(analysis.string(values["Analysis_Survival_Pair"])), 0))
        for name, control in self.metrics.items():
            enabled = name != "survival" or bool(usable_pairs)
            control.setEnabled(enabled)
            control.setChecked(enabled and (name in requested or "all" in requested))

        image_selection = set(analysis.comma_names(values["Analysis_Images"]))
        for n, control in self.images.items():
            control.setEnabled(n in available)
            control.setChecked(n in available and str(n) in image_selection)
        if available and not any(control.isChecked() for control in self.images.values()):
            self.images[min(available)].setChecked(True)

        self.build_grid(rows, cols, n_sites)
        site_ids = set(self.site_buttons)
        roi_set = analysis.string(values.get("Analysis_ROI_Set", "all")).lower()
        if roi_set == "selected":
            self.active_sites = set(analysis.parse_indices(values["Analysis_ROIs"])) & site_ids
        elif roi_set == "target_4x4":
            self.active_sites = self.center_sites()
        else:
            self.active_sites = site_ids
        trace_ids = set(analysis.parse_indices(values["Analysis_Tweezers_To_Plot"]))
        if not keep_form and not trace_ids and analysis.truth(values["Analysis_Per_Tweezer"]):
            trace_ids = self.active_sites.copy()
        self.trace_sites = trace_ids & self.active_sites
        self.sync_controls()
        self.sync_sites()

    def sync_controls(self):
        mode = self.mode.currentData()
        for axis in AXES:
            enabled = mode == "2D" if axis == "Y" else mode != "none"
            for suffix in ("Param", "Scale", "Unit"):
                self.fields[f"Analysis_{axis}_{suffix}"].setEnabled(enabled)
        traces = self.fields["Analysis_Per_Tweezer"]
        traces.setEnabled(mode == "1D")
        traces.setToolTip("The analyzer draws individual traces for 1D scans.")

    def build_grid(self, rows, cols, n_sites):
        while self.site_grid.count():
            self.site_grid.takeAt(0).widget().deleteLater()
        self.site_buttons.clear()
        self.grid_rows, self.grid_cols = rows, cols
        if n_sites:
            for col in range(cols):
                header = label(str(col + 1), "siteCoordinate")
                header.setAlignment(Qt.AlignmentFlag.AlignCenter)
                self.site_grid.addWidget(header, 0, col + 1)
            for row in range(rows):
                header = label(str(row + 1), "siteCoordinate")
                header.setAlignment(Qt.AlignmentFlag.AlignCenter)
                self.site_grid.addWidget(header, row + 1, 0)
        for site in range(1, n_sites + 1):
            row, col = divmod(site - 1, cols)
            button = QtWidgets.QPushButton(str(site))
            button.setObjectName("site")
            button.setCheckable(True)
            button.setMinimumSize(24, 23)
            button.setToolTip(f"Tweezer {site} · row {row+1}, column {col+1}")
            button.clicked.connect(lambda state, roi=site: self.toggle_site(roi, state))
            self.site_grid.addWidget(button, row + 1, col + 1)
            self.site_buttons[site] = button
        if not n_sites:
            self.active_sites.clear()
            self.trace_sites.clear()
            self.sync_sites()

    def center_sites(self):
        if min(self.grid_rows, self.grid_cols) < 4:
            return set(self.site_buttons)
        row0 = (self.grid_rows - 4) // 2
        col0 = (self.grid_cols - 4) // 2
        return {r * self.grid_cols + c + 1 for r in range(row0, row0 + 4)
                for c in range(col0, col0 + 4)} & self.site_buttons.keys()

    def sync_sites(self):
        trace_mode = self.site_mode.currentIndex() == 1
        eligible = self.active_sites if trace_mode else self.site_buttons.keys()
        checked = self.trace_sites if trace_mode else self.active_sites
        for site, button in self.site_buttons.items():
            button.setEnabled(site in eligible)
            button.setChecked(site in checked)
        if eligible:
            self.random_count.setMaximum(len(eligible))
        for control in (self.random_count, self.random_button, self.row_numbers,
                        self.column_numbers, self.grid_select_button):
            control.setEnabled(bool(eligible))
        self.site_summary.setText(f"{len(self.active_sites)} included in aggregate · {len(self.trace_sites)} individual traces"
                                  if self.site_buttons else "No tweezer data")

    def select_sites(self, mode):
        trace_mode = self.site_mode.currentIndex() == 1
        eligible = self.active_sites if trace_mode else self.site_buttons.keys()
        if mode == "center":
            chosen = self.center_sites()
        elif mode == "all":
            chosen = set(self.site_buttons)
        elif mode == "random":
            chosen = set(random.sample(sorted(eligible), self.random_count.value()))
        elif mode == "grid":
            try:
                row_numbers = set(analysis.parse_indices(self.row_numbers.text()))
                column_numbers = set(analysis.parse_indices(self.column_numbers.text()))
                if not row_numbers and not column_numbers:
                    raise ValueError("Enter at least one row or column.")
                if any(row < 1 or row > self.grid_rows for row in row_numbers):
                    raise ValueError(f"Rows must be between 1 and {self.grid_rows}.")
                if any(col < 1 or col > self.grid_cols for col in column_numbers):
                    raise ValueError(f"Columns must be between 1 and {self.grid_cols}.")
            except ValueError as exc:
                self.site_summary.setText(str(exc))
                return
            chosen = set()
            for site in eligible:
                row, col = divmod(site - 1, self.grid_cols)
                if row + 1 in row_numbers or col + 1 in column_numbers:
                    chosen.add(site)
            if not chosen:
                self.site_summary.setText("No eligible sites in the selected rows or columns.")
                return
        else:
            chosen = set()
        if trace_mode:
            self.trace_sites = chosen & self.active_sites
        else:
            self.active_sites = chosen
            self.trace_sites &= self.active_sites
        self.sync_sites()

    def toggle_site(self, site, enabled):
        chosen = self.trace_sites if self.site_mode.currentIndex() == 1 else self.active_sites
        if enabled:
            chosen.add(site)
        else:
            chosen.discard(site)
        self.trace_sites &= self.active_sites
        self.sync_sites()

    def field_values(self):
        values = {}
        for name, control in self.fields.items():
            if isinstance(control, QtWidgets.QComboBox):
                values[name] = control.currentData() or ""
            elif isinstance(control, QtWidgets.QCheckBox):
                values[name] = control.isChecked()
            else:
                values[name] = control.text().strip()

        values.update(
            Analysis_Enable=True,
            Analysis_Save_Plots=False,
            Analysis_Save_CSV=False,
            Analysis_Metric=",".join(name for name, control in self.metrics.items() if control.isChecked()),
            Analysis_Images=",".join(str(n) for n, control in self.images.items() if control.isChecked()),
            Analysis_ROI_Set="all" if self.active_sites == self.site_buttons.keys() else "selected",
            Analysis_ROIs="" if self.active_sites == self.site_buttons.keys() else ",".join(map(str, sorted(self.active_sites))),
            Analysis_Tweezers_To_Plot=",".join(map(str, sorted(self.trace_sites))),
        )
        return values

    def update_plots(self):
        if self.dataset.empty:
            return
        values = self.field_values()
        values["Analysis_Per_Tweezer"] &= self.mode.currentData() == "1D" and bool(values["Analysis_Metric"])
        if values["Analysis_Per_Tweezer"] and not self.trace_sites:
            self.status.setText("Select individual sites in the Tweezers tab before plotting traces.")
            return
        previous = self.figure_picker.currentData()
        self.status.setText("Analyzing selected shots…")
        self.status.repaint()
        QtWidgets.QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            manager = analysis.analyze_dataframe(
                self.dataset, display=False, overrides=values, explicit_selection=True, embedded=True,
            )
        except (KeyError, ValueError, RuntimeError, OSError, TypeError) as exc:
            self.status.setText(f"Analysis failed. {exc}")
            return
        finally:
            QtWidgets.QApplication.restoreOverrideCursor()
        self.clear_results()
        if not manager or not manager.figures:
            self.status.setText("No plots were produced for the selected shots and settings.")
            return

        self.manager = manager
        self.figure_picker.blockSignals(True)
        for name, _ in manager.figures:
            self.figure_picker.addItem(name.replace("_", " ").capitalize(), name)
        self.figure_picker.setCurrentIndex(max(self.figure_picker.findData(previous), 0))
        self.figure_picker.blockSignals(False)
        self.show_plot(self.figure_picker.currentIndex())
        self.overrides_button.setEnabled(True)
        self.export.setEnabled(True)
        self.status.setText(f"{len(manager.figures)} plots · {len(manager.eligible_paths)} eligible of {len(manager.paths)} selected shots · {manager.dataset_label}")

    def clear_results(self):
        self.manager = None
        self.figure_picker.blockSignals(True)
        self.figure_picker.clear()
        self.figure_picker.blockSignals(False)
        self.overrides_button.setEnabled(False)
        self.export.setEnabled(False)
        self.figure_stack.setCurrentWidget(self.placeholder)
        for page, _ in self.figure_views.values():
            self.figure_stack.removeWidget(page)
            page.deleteLater()
        self.figure_views.clear()
        self.canvas = None

    def show_plot(self, index):
        if self.manager is None or index < 0:
            self.figure_stack.setCurrentWidget(self.placeholder)
            self.canvas = None
            return
        if index not in self.figure_views:
            _, figure = self.manager.figures[index]
            if hasattr(figure, "set_layout_engine"):
                figure.set_layout_engine("tight")
            else:
                figure.set_tight_layout(True)
            page = QtWidgets.QWidget()
            view = QtWidgets.QVBoxLayout(page)
            view.setContentsMargins(0, 0, 0, 0)
            canvas = FigureCanvasQTAgg(figure)
            view.addWidget(NavigationToolbar2QT(canvas, page))
            view.addWidget(canvas, 1)
            self.figure_stack.addWidget(page)
            # Keep each figure's canvas and toolbar together for this result set.
            self.figure_views[index] = (page, canvas)
        page, self.canvas = self.figure_views[index]
        self.figure_stack.setCurrentWidget(page)
        self.canvas.draw_idle()

    def show_lyse_overrides(self):
        if self.manager is None:
            return
        source = lyse_overrides_source(self.manager.overrides)
        print(source, end="")
        dialog = QtWidgets.QDialog(self)
        dialog.setWindowTitle("Lyse overrides")
        dialog.resize(640, 545)
        layout = QtWidgets.QVBoxLayout(dialog)
        hint = label("Replace the existing LYSE_OVERRIDES block in your Lyse multishot script with these settings.")
        hint.setWordWrap(True)
        layout.addWidget(hint)
        code = QtWidgets.QPlainTextEdit(source)
        code.setReadOnly(True)
        code.setFont(QtGui.QFontDatabase.systemFont(QtGui.QFontDatabase.SystemFont.FixedFont))
        code.setLineWrapMode(QtWidgets.QPlainTextEdit.LineWrapMode.NoWrap)
        layout.addWidget(code, 1)
        buttons = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.StandardButton.Close)
        copy = buttons.addButton("Copy to clipboard", QtWidgets.QDialogButtonBox.ButtonRole.ActionRole)

        def copy_source():
            QtWidgets.QApplication.clipboard().setText(source)
            copy.setText("Copied")

        copy.clicked.connect(copy_source)
        buttons.rejected.connect(dialog.reject)
        layout.addWidget(buttons)
        dialog.exec()

    def export_plots(self):
        if self.manager is None:
            return
        folder = QtWidgets.QFileDialog.getExistingDirectory(self, "Choose export folder")
        if not folder:
            return
        prefix = analysis.filename_stem(self.manager.paths, self.manager.settings.title)
        folder_suffix, accepted = QtWidgets.QInputDialog.getText(
            self,
            "Export folder name",
            f"Automatic folder name:\n{prefix}\n\n"
            "Optional suffix (leave blank to keep the original name):",
        )
        if not accepted:
            return
        try:
            outdir = write_export(self.manager, Path(folder), folder_suffix)
        except (OSError, ValueError) as exc:
            self.status.setText(f"Export failed. {exc}")
            return
        self.status.setText(f"Saved plots, tables, Lyse overrides, and source shots to {outdir}")


def lyse_overrides_source(overrides):
    lines = ["LYSE_OVERRIDES = {"]
    lines.extend(f"    {name!r}: {overrides[name]!r}," for name in analysis.DEFAULTS if name in overrides)
    lines.append("}")
    return "\n".join(lines) + "\n"


def unique_export_path(folder, name, suffix):
    stem = analysis.safe_output_stem(name)
    path = folder / f"{stem}{suffix}"
    copy_number = 2
    while path.exists():
        path = folder / f"{stem}_{copy_number}{suffix}"
        copy_number += 1
    return path


def write_export(manager, parent, folder_suffix=""):
    prefix = analysis.filename_stem(manager.paths, manager.settings.title)
    folder_suffix = folder_suffix.strip()
    if folder_suffix:
        # Match the existing folder naming convention and prevent path separators.
        safe_suffix = re.sub(r"[^a-zA-Z0-9_-]+", "_", folder_suffix).strip("_")
        if not safe_suffix:
            raise ValueError("Folder suffix must contain a letter, number, or hyphen.")
        prefix = f"{prefix}_{safe_suffix}"
    folder = Path(tempfile.mkdtemp(prefix=f"{prefix}_", dir=parent))
    for name, fig in manager.figures:
        fig.savefig(unique_export_path(folder, name, ".png"), dpi=200, bbox_inches="tight")
    for name, table in manager.tables.items():
        table.to_csv(unique_export_path(folder, name, ".csv"), index=False)
    if manager.fits:
        pd.DataFrame(manager.fits).to_csv(folder / "fits.csv", index=False)
    pd.DataFrame({"filepath": manager.paths.to_numpy()}).to_csv(folder / "source_shots.csv", index=False)
    (folder / "analysis_settings.json").write_text(json.dumps(asdict(manager.settings), indent=2), encoding="utf-8")
    (folder / "lyse_overrides.py").write_text(lyse_overrides_source(manager.overrides), encoding="utf-8")
    return folder


def main():
    app = QtWidgets.QApplication([])
    app.setApplicationName("Tweezer Analysis")
    window = TweezerWindow()
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())

"""Generic, Runmanager-configured tweezer analysis for lyse.

Drop-in replacement for analysislib/Multi_Analyser_36_tweez.py.

Every shot carries Analysis_* Runmanager globals. The latest shot chooses which
acquisition group to analyze; ONLY shots with matching saved Analysis_* settings
contribute. Optional LYSE_OVERRIDES alter how that group is analyzed and plotted,
without changing shot files or Runmanager. No experimental mode names are hard-coded.

The existing FluoAnalyser_tweez.py is responsible for recording twN_occupied,
twN_occupied_2nd, twN_occupied_3rd and their twN_integral counterparts.

Runmanager settings and examples: README_Runmanager_Analysis.md
"""
from __future__ import annotations

import hashlib
import itertools
import math
import ntpath
import re
import traceback
from dataclasses import dataclass
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from scipy.optimize import curve_fit
from matplotlib.figure import Figure

ANALYSER_GROUP = "FluoAnalyser_tweez"
ROUND_DIGITS = 6
FIGURE_IDS = range(100, 250)

plt.rcParams.update({
    "font.family": "DejaVu Sans", "font.size": 11, "axes.labelsize": 12,
    "axes.titlesize": 13, "axes.spines.top": False, "axes.spines.right": False,
    "axes.axisbelow": True, "xtick.direction": "out", "ytick.direction": "out",
    "legend.frameon": False, "figure.facecolor": "white", "figure.dpi": 120,
})

# These are experiment-INDEPENDENT metadata. Add them once to Runmanager.
DEFAULTS = {
    "Analysis_Enable": True,
    "Analysis_Scan_Mode": "1D",      # none / 1D / 2D
    "Analysis_X_Param": "",          # actual numeric Runmanager global name
    "Analysis_Y_Param": "",
    "Analysis_Series_Param": "",     # optional second grouping, e.g. pulse duration
    "Analysis_Extra_Scan_Params": "",# extra scanned dimensions to slice
    "Analysis_Fixed_Values": "",     # e.g. CoolingPow=4.0;Detuning=-1.2
    "Analysis_X_Scale": 1.0,         # multiply raw global; e.g. Hz -> kHz = 0.001
    "Analysis_Y_Scale": 1.0,
    "Analysis_Series_Scale": 1.0,
    "Analysis_X_Unit": "",
    "Analysis_Y_Unit": "",
    "Analysis_Series_Unit": "",
    "Analysis_Metric": "survival", # survival, fluorescence, occupancy, all or comma list
    "Analysis_Survival_Pair": "1->2",# 1->2 / 2->3 / both
    "Analysis_Images": "1,2,3",    # images for fluorescence/occupancy
    "Analysis_ROI_Set": "all",      # all / target_4x4 / selected
    "Analysis_ROIs": "",           # 1-based ROI numbers; e.g. 1-16,22,24
    "Analysis_Per_Tweezer": False,
    "Analysis_Tweezers_To_Plot": "", # blank = all selected ROIs
    "Analysis_Fit": "none",        # gaussian_loss/gaussian_peak/asymmetric_gaussian_peak/sigmoid/exponential_decay
    "Analysis_Fit_X_Min": "",       # optional X-axis fit bounds (display units)
    "Analysis_Fit_X_Max": "",
    "Analysis_Plot_Name": "Scan analysis",
    "Analysis_Save_Plots": True,
    "Analysis_Save_CSV": True,
    "Analysis_Average_Array": False,
    "Analysis_Average_Orca_Image": False,
}


# ===========================================================================
# OPTIONAL LYSE OVERRIDES (edit here and rerun this multishot analysis in Lyse)
# ===========================================================================
# Runmanager values are the defaults. Only entries listed in this dictionary
# override them for the current analysis run. Shot HDF5 files are NOT modified.
# Examples:
#   "Analysis_Per_Tweezer": True,
#   "Analysis_Tweezers_To_Plot": "11-16",
#   "Analysis_ROI_Set": "selected", "Analysis_ROIs": "11-16",
#   "Analysis_Metric": "fluorescence",
#   "Analysis_Survival_Pair": "2->3",
#   "Analysis_Fit": "gaussian_loss",
#   "Analysis_Save_Plots": False, "Analysis_Save_CSV": False,
#   "Analysis_X_Param": "SisyphusImg_Pow", "Analysis_X_Unit": "dBm",
#   "Analysis_Scan_Mode": "2D", "Analysis_Y_Param": "Other_Scanned_Global",
# NOTE: Changing an axis does NOT automatically fix unplotted scan dimensions.
# Use Analysis_Extra_Scan_Params / Analysis_Fixed_Values if required.
LYSE_OVERRIDES = {
    # "Analysis_Enable": True,

    # # Scan configuration
    # "Analysis_Scan_Mode": "2D",
    # "Analysis_X_Param": "SisyphusImg_Frq",
    # "Analysis_X_Unit": "MHz",
    # "Analysis_X_Scale": 1.0,

    # # Remove previously configured scan dimensions
    # "Analysis_Y_Param": "SisyphusImg_SetPoint",
    # "Analysis_Y_Unit": "V",
    # "Analysis_Y_Scale": 1.0,
    # "Analysis_Series_Param": "",
    # "Analysis_Extra_Scan_Params": "",
    # "Analysis_Fixed_Values": "",

    # # Survival configuration
    # "Analysis_Metric": "survival,fluorescence",
    # "Analysis_Survival_Pair": "1->2",
    # "Analysis_Images": "1,2",

    # # Tweezer selection
    # "Analysis_ROI_Set": "all",
    # "Analysis_ROIs": "",
    # "Analysis_Per_Tweezer": False,
    # "Analysis_Tweezers_To_Plot": "",

    # # Additional plots
    # "Analysis_Average_Array": False,
    # "Analysis_Average_Orca_Image": False,

    # # Fit and title
    # "Analysis_Fit": "none",
    # "Analysis_Fit_X_Min": "",
    # "Analysis_Fit_X_Max": "",
    # "Analysis_Plot_Name": "cooling duration",
}
IMAGE_SUFFIX = {1: "", 2: "_2nd", 3: "_3rd"}
VALID_FITS = {"none", "gaussian_loss", "gaussian_peak", "asymmetric_gaussian_peak", "sigmoid", "exponential_decay"}


@dataclass
class Settings:
    enabled: bool
    mode: str
    x: str
    y: str
    series: str
    extra_scan: tuple[str, ...]
    fixed_values: dict[str, float]
    x_scale: float
    y_scale: float
    series_scale: float
    x_unit: str
    y_unit: str
    series_unit: str
    metrics: tuple[str, ...]
    pairs: tuple[tuple[int, int], ...]
    images: tuple[int, ...]
    roi_set: str
    roi_spec: str
    per_tweezer: bool
    plotted_roi_spec: str
    fit: str
    fit_x_min: float | None
    fit_x_max: float | None
    title: str
    save_plots: bool
    save_csv: bool
    average_array: bool
    average_orca_image: bool
    @property
    def scan_axes(self) -> tuple[str, ...]:
        return tuple(p for p in (self.x, self.y) if p)

    @property
    def group_axes(self) -> list[str]:
        # Series comes first to keep curves grouped in multi-line plots.
        return ([self.series] if self.series else []) + list(self.scan_axes)


def unwrap(value):
    """Unwrap exactly one value from Lyse's scalar-like dataframe cells."""
    if isinstance(value, (np.ndarray, pd.Series, pd.DataFrame, list, tuple)):
        arr = np.asarray(value)
        if arr.size != 1:
            raise ValueError(f"Expected scalar Runmanager global, got shape {arr.shape}")
        value = arr.reshape(-1)[0]
    if isinstance(value, np.generic):
        value = value.item()
    if isinstance(value, bytes):
        value = value.decode("utf-8")
    return value


def string(value) -> str:
    value = unwrap(value)
    if value is None or (isinstance(value, float) and np.isnan(value)):
        return ""
    return str(value).strip()


def truth(value) -> bool:
    value = unwrap(value)
    if isinstance(value, str):
        s = value.strip().lower()
        if s in ("true", "yes", "1", "on"):
            return True
        if s in ("false", "no", "0", "off", "", "none", "nan"):
            return False
        raise ValueError(f"Cannot interpret boolean Runmanager value {value!r}")
    if value is None or pd.isna(value):
        return False
    return bool(value)


def number(value) -> float:
    value = unwrap(value)
    if value is None or string(value) == "":
        return float("nan")
    try:
        return float(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"Expected numeric scalar, got {value!r}") from exc


def global_series(df: pd.DataFrame, name: str) -> pd.Series:
    """Read a scalar global from either flat or Lyse MultiIndex columns."""
    if name not in df.columns:
        raise KeyError(f"Missing scalar global {name!r}")
    result = df[name]
    if isinstance(result, pd.DataFrame):
        if result.shape[1] != 1:
            raise ValueError(f"Expected one global column for {name!r}; got {result.shape[1]}")
        result = result.iloc[:, 0]
    return result


def numeric_column(df: pd.DataFrame, name: str) -> np.ndarray:
    if name not in df.columns:
        raise KeyError(f"Runmanager global or analyser result {name!r} was not found")
    return np.array([number(v) for v in global_series(df, name)], dtype=float)


def comma_names(value: str) -> tuple[str, ...]:
    return tuple(x.strip() for x in re.split(r"[,;]", string(value)) if x.strip())


def parse_indices(value: str) -> list[int]:
    """Parse 1-based ROI list e.g. '1-6,9,12-16'."""
    output = []
    for part in comma_names(value):
        match = re.fullmatch(r"(\d+)\s*-\s*(\d+)", part)
        if match:
            a, b = (int(z) for z in match.groups())
            if a > b:
                raise ValueError(f"Invalid ROI range {part!r}")
            output.extend(range(a, b + 1))
        elif part.isdigit():
            output.append(int(part))
        else:
            raise ValueError(f"Invalid ROI index/range {part!r}")
    return list(dict.fromkeys(output))


def parse_fixed(value: str) -> dict[str, float]:
    values = {}
    for token in comma_names(value):
        if "=" not in token:
            raise ValueError(f"Analysis_Fixed_Values entry should be global=value: {token!r}")
        name, val = token.split("=", 1)
        values[name.strip()] = float(val.strip())
    return values


def optional_number(value) -> float | None:
    return None if string(value) == "" else float(value)


def get_setting(row: pd.Series, name: str):
    value = row[name] if name in row.index else DEFAULTS[name]
    # Missing value from old datasets is handled by shot matching, not by
    # silently inventing an analysis configuration for the most recent shot.
    return DEFAULTS[name] if string(value) == "" and name not in {
        "Analysis_X_Param", "Analysis_Y_Param", "Analysis_Series_Param",
        "Analysis_Extra_Scan_Params", "Analysis_Fixed_Values", "Analysis_X_Unit",
        "Analysis_Y_Unit", "Analysis_Series_Unit", "Analysis_ROIs",
        "Analysis_Tweezers_To_Plot", "Analysis_Fit_X_Min", "Analysis_Fit_X_Max",
    } else value


def read_settings(row: pd.Series) -> Settings:
    g = lambda name: get_setting(row, name)
    mode = string(g("Analysis_Scan_Mode")).lower()
    if mode not in ("none", "1d", "2d"):
        raise ValueError("Analysis_Scan_Mode must be 'none', '1D', or '2D'")
    x = string(g("Analysis_X_Param")) if mode != "none" else ""
    y = string(g("Analysis_Y_Param")) if mode == "2d" else ""
    if mode != "none" and not x:
        raise ValueError("Set Analysis_X_Param to the name of a scanned numeric Runmanager global")
    if mode == "2d" and not y:
        raise ValueError("2D scans require Analysis_Y_Param")
    series = string(g("Analysis_Series_Param")) if mode != "none" else ""
    chosen = [q for q in (x, y, series) if q]
    if len(set(chosen)) != len(chosen):
        raise ValueError("Analysis_X_Param, Y_Param and Series_Param must be different")
    extra_scan = comma_names(g("Analysis_Extra_Scan_Params"))
    if set(extra_scan) & set(chosen):
        raise ValueError("Extra scan parameters cannot be X, Y or Series axes")
    fixed = parse_fixed(g("Analysis_Fixed_Values"))
    if set(fixed) & set(chosen):
        raise ValueError("Fixed values cannot include plotted X, Y or Series parameters")
    map_requested = truth(g("Analysis_Average_Array")) or truth(g("Analysis_Average_Orca_Image"))
    metrics_raw = comma_names(row["Analysis_Metric"] if map_requested and "Analysis_Metric" in row.index else g("Analysis_Metric"))
    if len(metrics_raw) == 1 and metrics_raw[0].lower() == "all":
        metrics = ("survival", "fluorescence", "occupancy")
    else:
        metrics = tuple(t.lower() for t in metrics_raw)
    if (not metrics and not map_requested) or any(m not in {"survival", "fluorescence", "occupancy"} for m in metrics):
        raise ValueError("Analysis_Metric: survival, fluorescence, occupancy, all or comma-separated metrics")
    pair_raw = string(g("Analysis_Survival_Pair")).replace(" ", "").lower()
    pair_map = {"1->2": ((1, 2),), "2->3": ((2, 3),),
                "both": ((1, 2), (2, 3))}
    if pair_raw not in pair_map:
        raise ValueError("Analysis_Survival_Pair must be '1->2', '2->3', or 'both'")
    images = tuple(int(s) for s in comma_names(g("Analysis_Images")))
    if not images or any(i not in IMAGE_SUFFIX for i in images):
        raise ValueError("Analysis_Images must contain 1, 2 and/or 3")
    fit = string(g("Analysis_Fit")).lower()
    if fit not in VALID_FITS:
        raise ValueError(f"Analysis_Fit must be one of {sorted(VALID_FITS)}")
    roi_set = string(g("Analysis_ROI_Set")).lower()
    if roi_set not in ("all", "target_4x4", "selected"):
        raise ValueError("Analysis_ROI_Set must be all, target_4x4 or selected")
    xscale, yscale, sscale = (number(g(k)) for k in (
        "Analysis_X_Scale", "Analysis_Y_Scale", "Analysis_Series_Scale"))
    if not all(np.isfinite(v) and v != 0 for v in (xscale, yscale, sscale)):
        raise ValueError("Analysis axis scales must be finite and nonzero")
    return Settings(
        enabled=truth(g("Analysis_Enable")), mode=mode, x=x, y=y,
        series=series, extra_scan=extra_scan, fixed_values=fixed,
        x_scale=xscale, y_scale=yscale, series_scale=sscale,
        x_unit=string(g("Analysis_X_Unit")), y_unit=string(g("Analysis_Y_Unit")),
        series_unit=string(g("Analysis_Series_Unit")), metrics=metrics,
        pairs=pair_map[pair_raw], images=images, roi_set=roi_set,
        roi_spec=string(g("Analysis_ROIs")),
        per_tweezer=truth(g("Analysis_Per_Tweezer")),
        plotted_roi_spec=string(g("Analysis_Tweezers_To_Plot")),
        fit=fit, fit_x_min=optional_number(g("Analysis_Fit_X_Min")),
        fit_x_max=optional_number(g("Analysis_Fit_X_Max")),
        title=string(g("Analysis_Plot_Name")),
        save_plots=truth(g("Analysis_Save_Plots")),
        save_csv=truth(g("Analysis_Save_CSV")),
        average_array=truth(g("Analysis_Average_Array")),
        average_orca_image=truth(g("Analysis_Average_Orca_Image")),
    )
    


def effective_settings(last_shot: pd.Series, overrides: dict | None = None) -> Settings:
    """Parse shot-stored defaults with local postprocessing overrides applied.

    Important: only analysis settings are overridden. Shot acquisition metadata
    and the matching cohort of shots are never rewritten.
    """
    if overrides is None:
        overrides = LYSE_OVERRIDES
    unknown = set(overrides) - set(DEFAULTS)
    if unknown:
        raise KeyError(f"Unknown LYSE_OVERRIDES settings: {sorted(unknown)}")
    values = {name: get_setting(last_shot, name) for name in DEFAULTS}
    values.update(overrides)
    if overrides:
        print(f"Lyse postprocessing overrides: {overrides}")
    return read_settings(pd.Series(values))


def normalized_config_value(value):
    value = unwrap(value)
    if value is None or (isinstance(value, float) and np.isnan(value)):
        return None
    if isinstance(value, (int, float, bool)):
        return str(value).lower()
    return str(value).strip()


def select_matching_settings(df: pd.DataFrame) -> pd.DataFrame:
    """Do not mix old shots from experiments with different analysis settings."""
    if "Analysis_Scan_Mode" not in df or "Analysis_Metric" not in df:
        raise KeyError("Missing Analysis_* Runmanager globals. See README_Runmanager_Analysis.md")
    last = df.iloc[-1]
    keep = np.ones(len(df), dtype=bool)
    for name in DEFAULTS:
        # If a global is absent in every shot, it contributes its default.
        if name not in df.columns:
            continue
        expected = normalized_config_value(last[name])
        keep &= np.array([normalized_config_value(v) == expected for v in global_series(df, name)])
    result = df.loc[keep].copy()
    print(f"Analysis configuration: selected {len(result)}/{len(df)} matching shots")
    return result


def filter_rearrangement(df: pd.DataFrame) -> pd.DataFrame:
    """Apply the same rearrangement_valid filter as the original analyser."""
    if "rearrangement" not in df.columns:
        return df
    rearranged = np.array([truth(v) for v in global_series(df, "rearrangement")])
    if not np.any(rearranged):
        return df
    analyser = df[ANALYSER_GROUP]
    if "rearrangement_valid" not in analyser:
        raise KeyError("Rearrangement shots need FluoAnalyser_tweez/rearrangement_valid. Rerun shot analysis.")
    valid = np.array([truth(v) for v in analyser["rearrangement_valid"]])
    keep = ~rearranged | valid
    print(f"Rearrangement filter: {int(np.sum(keep))}/{len(df)} shots retained")
    return df.iloc[np.flatnonzero(keep)].copy()


def infer_roi_count(analyser: pd.DataFrame) -> int:
    found = sorted(int(m.group(1)) for col in analyser.columns
                   if (m := re.fullmatch(r"tw(\d+)_occupied", str(col))))
    if not found:
        raise KeyError("No twN_occupied results found in FluoAnalyser_tweez")
    if found != list(range(1, found[-1] + 1)):
        raise ValueError("Tweezer ROI indices must be contiguous from 1 to N")
    return found[-1]


def choose_rois(settings: Settings, n_rois: int) -> list[int]:
    if settings.roi_set == "all":
        rois = list(range(1, n_rois + 1))
    elif settings.roi_set == "selected":
        rois = parse_indices(settings.roi_spec)
        if not rois:
            raise ValueError("Analysis_ROI_Set='selected' requires Analysis_ROIs, e.g. '1-16'")
    else:
        side = math.isqrt(n_rois)
        if side * side != n_rois or side < 4 or side % 2:
            raise ValueError("target_4x4 requires an even square array of at least 4x4 ROIs")
        first = (side - 4) // 2
        rois = [row * side + col + 1 for row in range(first, first + 4)
                for col in range(first, first + 4)]
    if any(i < 1 or i > n_rois for i in rois):
        raise ValueError(f"Requested ROIs outside available range 1-{n_rois}: {rois}")
    return rois


def plotted_rois(settings: Settings, rois: list[int]) -> list[int]:
    if not settings.plotted_roi_spec:
        return rois
    selected = parse_indices(settings.plotted_roi_spec)
    if any(i not in rois for i in selected):
        raise ValueError("Analysis_Tweezers_To_Plot must be a subset of selected ROIs")
    return selected


def load_matrix(analyser: pd.DataFrame, rois: list[int], image: int, kind: str,
                optional: bool = False) -> np.ndarray | None:
    suffix = IMAGE_SUFFIX[image]
    columns = [f"tw{i}_{kind}{suffix}" for i in rois]
    missing = [c for c in columns if c not in analyser.columns]
    if missing:
        if optional:
            print(f"Skipping image {image} {kind}: missing {missing[:4]}")
            return None
        raise KeyError(f"Missing {kind} image {image} result columns: {missing[:6]}")
    # Rows=shots, columns=ROIs; NaNs represent missing images for individual shots.
    return analyser.loc[:, columns].to_numpy(dtype=float)


def scan_measurements(df: pd.DataFrame, settings: Settings) -> tuple[pd.DataFrame, np.ndarray, dict[str, float]]:
    """Create converted scan coordinates and select one N-D slice."""
    samples = pd.DataFrame(index=df.index)
    valid = np.ones(len(df), dtype=bool)
    for name, scale in ((settings.x, settings.x_scale),
                        (settings.y, settings.y_scale),
                        (settings.series, settings.series_scale)):
        if not name:
            continue
        values = np.round(numeric_column(df, name) * scale, ROUND_DIGITS)
        samples[name] = values
        valid &= np.isfinite(values)

    if settings.mode == "none":
        samples["__single_point__"] = 0.0

    fixed = dict(settings.fixed_values)
    for name in settings.extra_scan:
        if name in fixed:
            continue
        available = np.unique(numeric_column(df, name))
        available = np.sort(available[np.isfinite(available)])
        if not len(available):
            raise ValueError(f"Cannot select N-D slice: no finite values for {name}")
        fixed[name] = float(available[len(available) // 2])

    for name, value in fixed.items():
        values = numeric_column(df, name)
        valid &= np.isfinite(values) & np.isclose(values, value, rtol=1e-7, atol=1e-9)

    if not np.any(valid):
        raise ValueError(f"No shots remain in selected N-D slice: {fixed}")
    if fixed:
        print(f"Fixed additional scan parameters: {fixed}")
    return samples, valid, fixed


def aggregation_axes(settings: Settings) -> list[str]:
    return settings.group_axes or ["__single_point__"]


def summarize_survival(data: pd.DataFrame, axes: list[str]) -> pd.DataFrame:
    """Pooled conditional probability, weighting by initially occupied atoms."""
    grouped = (data.groupby(axes, sort=True, dropna=False, as_index=False)
               .agg(n_initial=("n_initial", "sum"),
                    n_survived=("n_survived", "sum"),
                    n_shots=("n_initial", "size")))
    grouped = grouped[grouped["n_initial"] > 0].copy()
    grouped["survival"] = grouped["n_survived"] / grouped["n_initial"]
    grouped["sem"] = np.sqrt(grouped["survival"] * (1 - grouped["survival"]) / grouped["n_initial"])
    return grouped


def make_survival_data(base: pd.DataFrame, valid_scan: np.ndarray,
                       initial: np.ndarray, final: np.ndarray, axes: list[str]) -> pd.DataFrame:
    both_valid = np.isfinite(initial) & np.isfinite(final)
    if np.any(both_valid & ~np.isin(initial, (0, 1))) or np.any(both_valid & ~np.isin(final, (0, 1))):
        raise ValueError("Occupancy entries must be binary 0/1 (or NaN if unavailable)")
    loaded = both_valid & (initial == 1)
    n_initial = loaded.sum(axis=1)
    n_survived = (loaded & (final == 1)).sum(axis=1)
    data = base.copy()
    data["n_initial"] = n_initial
    data["n_survived"] = n_survived
    data = data.loc[valid_scan & (n_initial > 0)].copy()
    return data


def mean_and_sem(values: np.ndarray) -> tuple[float, float]:
    values = values[np.isfinite(values)]
    if len(values) == 0:
        return float("nan"), float("nan")
    return float(np.mean(values)), (float(np.std(values, ddof=1) / np.sqrt(len(values)))
                                    if len(values) > 1 else float("nan"))


def aggregate_fluorescence(base: pd.DataFrame, valid_scan: np.ndarray, matrix: np.ndarray,
                           axes: list[str], rois: list[int]) -> pd.DataFrame:
    """Preserve original statistics: repeat-mean PER ROI, then SEM across ROIs."""
    included = base.iloc[np.flatnonzero(valid_scan)].copy()
    fluorescence = matrix[valid_scan]
    rows = []
    for key, positions in included.groupby(axes, sort=True, dropna=False).indices.items():
        block = fluorescence[positions, :]
        roi_means = np.array([mean_and_sem(block[:, i])[0] for i in range(block.shape[1])])
        roi_sems = np.array([mean_and_sem(block[:, i])[1] for i in range(block.shape[1])])
        overall, sem = mean_and_sem(roi_means)
        if not isinstance(key, tuple):
            key = (key,)
        row = dict(zip(axes, key))
        row.update(mean_roi_integral=overall, sem_roi_integral=sem,
                   n_repetitions=len(positions), n_tweezers=int(np.isfinite(roi_means).sum()))
        for i, roi in enumerate(rois):
            row[f"tw{roi}_mean"] = roi_means[i]
            row[f"tw{roi}_sem"] = roi_sems[i]
        rows.append(row)
    return pd.DataFrame(rows)


def aggregate_occupancy(base: pd.DataFrame, valid_scan: np.ndarray, matrix: np.ndarray,
                        axes: list[str], rois: list[int]) -> pd.DataFrame:
    """Mean occupied fraction of a selected ROI set, per complete shot."""
    included = base.iloc[np.flatnonzero(valid_scan)].copy()
    occupied = matrix[valid_scan]
    complete = np.all(np.isfinite(occupied), axis=1)
    if np.any(np.isfinite(occupied) & ~np.isin(occupied, (0, 1))):
        raise ValueError("Occupancy results must be binary 0/1")
    included = included.iloc[np.flatnonzero(complete)].copy()
    occupied = occupied[complete]
    if included.empty:
        return pd.DataFrame()
    occupied_fraction = occupied.mean(axis=1)
    included["occupancy_fraction"] = occupied_fraction
    rows = []
    for key, positions in included.groupby(axes, sort=True, dropna=False).indices.items():
        avg, sem = mean_and_sem(occupied_fraction[positions])
        if not isinstance(key, tuple):
            key = (key,)
        row = dict(zip(axes, key))
        row.update(occupancy_fraction=avg, sem_occupancy=sem,
                   mean_occupied_count=avg * len(rois), n_shots=len(positions))
        for j, roi in enumerate(rois):
            p_roi = float(np.mean(occupied[positions, j]))
            row[f"tw{roi}_occupancy"] = p_roi
            row[f"tw{roi}_sem"] = float(np.sqrt(p_roi * (1 - p_roi) / len(positions)))
        rows.append(row)
    return pd.DataFrame(rows)


def gaussian_loss(x, baseline, loss_fraction, center, sigma):
    return baseline * (1 - loss_fraction * np.exp(-0.5 * ((x - center) / sigma)**2))


def gaussian_peak(x, baseline, amplitude, center, sigma):
    return baseline + amplitude * np.exp(-0.5 * ((x - center) / sigma)**2)


def asymmetric_gaussian_peak(x, baseline, amplitude, center, sigma_left, sigma_right):
    sigma = np.where(x < center, sigma_left, sigma_right)
    return baseline + amplitude * np.exp(-0.5 * ((x - center) / sigma)**2)


def sigmoid(x, baseline, amplitude, center, width):
    return baseline + amplitude / (1 + np.exp(-np.clip((x - center) / width, -500, 500)))


def exponential_decay(x, baseline, amplitude, rate):
    return baseline + amplitude * np.exp(-rate * (x - np.min(x)))


def fit_curve(x, y, sem, model: str, fit_min=None, fit_max=None,
              n_initial=None, n_survived=None):
    """Return fit metadata or None; does not depend on experiment names."""
    if model == "none":
        return None
    x, y, sem = (np.asarray(v, dtype=float) for v in (x, y, sem))
    keep = np.isfinite(x) & np.isfinite(y)
    if fit_min is not None:
        keep &= x >= fit_min
    if fit_max is not None:
        keep &= x <= fit_max
    x, y, sem = x[keep], y[keep], sem[keep]
    parameter_count = 5 if model == "asymmetric_gaussian_peak" else 3 if model == "exponential_decay" else 4
    if np.unique(x).size < max(5, parameter_count + 1) or np.ptp(y) <= 0:
        return None
    span = float(np.ptp(x))
    low, high = float(np.min(y)), float(np.max(y))
    ymin, ymax = float(np.min(x)), float(np.max(x))
    tiny = max(span * 1e-6, 1e-12)
    if model == "gaussian_loss":
        if low < -1e-9 or high > 1 + 1e-9:
            return None  # This model is defined for conditional probabilities.
        func = gaussian_loss
        baseline = np.clip(high, 1e-6, 1)
        p0 = [baseline, np.clip(1 - low / baseline, 1e-5, 1), float(x[np.argmin(y)]), span / 6]
        bounds = ([0, 0, ymin, tiny], [1, 1, ymax, np.inf])
    elif model in ("gaussian_peak", "asymmetric_gaussian_peak"):
        func = gaussian_peak if model == "gaussian_peak" else asymmetric_gaussian_peak
        p0 = [low, max(high - low, 1e-8), float(x[np.argmax(y)]), span / 6]
        bounds = ([-np.inf, 0, ymin, tiny], [np.inf, np.inf, ymax, span * 10])
        if model == "asymmetric_gaussian_peak":
            p0.append(span / 6)
            bounds[0].append(tiny)
            bounds[1].append(span * 10)
    elif model == "sigmoid":
        func = sigmoid
        p0 = [float(y[0]), float(y[-1] - y[0]), float(x[np.argmin(abs(y - np.mean(y)))]), span / 10]
        bounds = ([-np.inf, -np.inf, ymin, -span * 20], [np.inf, np.inf, ymax, span * 20])
        # Width cannot be zero. Fit with signed width, then reject singular fits.
        if abs(p0[-1]) < tiny:
            p0[-1] = span / 10
    else:
        func = exponential_decay
        p0 = [float(y[-1]), float(y[0] - y[-1]), 1 / span]
        bounds = ([-np.inf, -np.inf, 0], [np.inf, np.inf, np.inf])

    # Binomial endpoint points (0 or 1) have zero plug-in SEM; use a
    # regularized finite error estimate for fitting, while retaining raw p.
    if n_initial is not None and n_survived is not None:
        n = np.asarray(n_initial, dtype=float)[keep]
        s = np.asarray(n_survived, dtype=float)[keep]
        p_reg = (s + 0.5) / (n + 1)
        sigma = np.sqrt(p_reg * (1 - p_reg) / (n + 2))
    else:
        sigma = sem
    sigma_ok = np.all(np.isfinite(sigma) & (sigma > 0))
    try:
        popt, pcov = curve_fit(func, x, y, p0=p0, bounds=bounds,
                               sigma=sigma if sigma_ok else None,
                               absolute_sigma=bool(sigma_ok), maxfev=30000)
    except (RuntimeError, ValueError, FloatingPointError):
        return None
    errors = np.sqrt(np.clip(np.diag(pcov), 0, np.inf))
    if not np.all(np.isfinite(popt)):
        return None
    return {"model": model, "func": func, "params": popt, "errors": errors,
            "x_min": ymin, "x_max": ymax}


class PlotManager:
    def __init__(self, settings: Settings, dataset_label: str, *, embedded: bool = False):
        self.settings = settings
        self.embedded = embedded
        self.paths = pd.Series(dtype=str)
        self.overrides: dict = {}
        self.dataset_label = dataset_label
        self.figure_ids = itertools.count(100)
        self.figures: list[tuple[str, plt.Figure]] = []
        self.tables: dict[str, pd.DataFrame] = {}
        self.fits: list[dict] = []
        if self.embedded:
            return
        # Avoid stale plots in Lyse across switches between analyses.
        for identifier in plt.get_fignums():
            if identifier in FIGURE_IDS:
                try:
                    plt.close(identifier)
                except KeyError:
                    pass

    def figure(self, name: str, figsize=(10, 6)):
        if self.embedded:
            fig = Figure(figsize=figsize)
            self.figures.append((name, fig))
            return fig
        number = next(self.figure_ids)
        if number >= FIGURE_IDS.stop:
            raise RuntimeError("Too many figures; expand FIGURE_IDS")
        fig = plt.figure(number, figsize=figsize)
        fig.clear()
        self.figures.append((name, fig))
        return fig

    def record_fit(self, fit, metric: str, image_label: str, roi=None, series=None):
        if fit is None:
            return
        row = {"metric": metric, "image_pair_or_number": image_label,
               "roi": roi, "series": series, "model": fit["model"]}
        names = {"gaussian_loss": ["baseline", "loss_fraction", "center", "sigma"],
                 "gaussian_peak": ["baseline", "amplitude", "center", "sigma"],
                 "asymmetric_gaussian_peak": ["baseline", "amplitude", "center", "sigma_left", "sigma_right"],
                 "sigmoid": ["baseline", "amplitude", "center", "width"],
                 "exponential_decay": ["baseline", "amplitude", "rate"]}[fit["model"]]
        for name, value, error in zip(names, fit["params"], fit["errors"]):
            row[name] = float(value)
            row[name + "_error"] = float(error)
        self.fits.append(row)


def axis_label(name: str, unit: str):
    label = name.replace("_", " ") if name else "Scan"
    return f"{label} ({unit})" if unit else label


def make_title(settings: Settings, manager: PlotManager, suffix: str, fixed: dict):
    title = f"{settings.title} - {suffix}\n{manager.dataset_label}"
    if fixed:
        title += "\n" + ", ".join(f"{k}={v:g}" for k, v in fixed.items())
    return title


def draw_fit(ax, x, fit, color=None):
    if fit is None:
        return
    xline = np.linspace(min(x), max(x), 400)
    ax.plot(xline, fit["func"](xline, *fit["params"]), "--", color=color, lw=1.6)


def plot_metric(manager: PlotManager, settings: Settings, table: pd.DataFrame,
                metric: str, ylabel: str, value_name: str, sem_name: str,
                label: str, stem: str, fixed: dict, fit_enabled: bool = True):
    if table.empty:
        print(f"No valid {label} measurements")
        return
    manager.tables[stem] = table
    if settings.mode == "none":
        fig = manager.figure(stem, figsize=(7, 5))
        ax = fig.add_subplot(111)
        for i, (_, row) in enumerate(table.iterrows()):
            ax.bar(i, row[value_name], yerr=row.get(sem_name, np.nan), capsize=4)
        ax.set_xticks(range(len(table)), [label] * len(table))
        ax.set_ylabel(ylabel)
        ax.set_title(make_title(settings, manager, label, fixed))
        fig.tight_layout()
        return

    if settings.mode == "1d":
        fig = manager.figure(stem)
        ax = fig.add_subplot(111)
        if settings.series:
            groups = list(table.groupby(settings.series, sort=True))
        else:
            groups = [(None, table)]
        for series_value, points in groups:
            points = points.sort_values(settings.x)
            x = points[settings.x].to_numpy(dtype=float)
            y = points[value_name].to_numpy(dtype=float)
            err = points[sem_name].to_numpy(dtype=float)
            legend = (f"{settings.series}={series_value:g} {settings.series_unit}"
                      if series_value is not None else label)
            plot = ax.errorbar(x, y, yerr=err, fmt="o-", capsize=3, markersize=5, label=legend)
            if fit_enabled and settings.fit != "none":
                kwargs = {}
                if metric == "survival":
                    kwargs = {"n_initial": points["n_initial"], "n_survived": points["n_survived"]}
                fitted = fit_curve(x, y, err, settings.fit, settings.fit_x_min,
                                   settings.fit_x_max, **kwargs)
                manager.record_fit(fitted, metric, label, series=series_value)
                draw_fit(ax, x, fitted, plot[0].get_color())
        ax.set_xlabel(axis_label(settings.x, settings.x_unit))
        ax.set_ylabel(ylabel)
        if metric in ("survival", "occupancy"):
            ax.set_ylim(-0.05, 1.05)
        ax.grid(alpha=0.25)
        ax.legend(fontsize=8)
        ax.set_title(make_title(settings, manager, label, fixed))
        fig.tight_layout()
        return

    if settings.mode == "2d":
        groups = list(table.groupby(settings.series, sort=True)) if settings.series else [(None, table)]
        for series_value, points in groups:
            figure_stem = stem if series_value is None else f"{stem}_series_{series_value:g}"
            fig = manager.figure(figure_stem, figsize=(10, 7))
            ax = fig.add_subplot(111)
            pivot = (points.pivot_table(index=settings.y, columns=settings.x,
                                        values=value_name, aggfunc="mean")
                     .sort_index().sort_index(axis=1))
            if pivot.empty:
                continue
            data = pivot.to_numpy(dtype=float)
            im = ax.imshow(np.ma.masked_invalid(data), origin="lower", aspect="auto",
                           interpolation="nearest", cmap="viridis",
                           **({"vmin": 0, "vmax": 1} if metric in ("survival", "occupancy") else {}))
            ax.set_xticks(range(len(pivot.columns)), [f"{x:g}" for x in pivot.columns], rotation=45)
            ax.set_yticks(range(len(pivot.index)), [f"{y:g}" for y in pivot.index])
            ax.set_xlabel(axis_label(settings.x, settings.x_unit))
            ax.set_ylabel(axis_label(settings.y, settings.y_unit))
            for row_i in range(data.shape[0]):
                for col_i in range(data.shape[1]):
                    if np.isfinite(data[row_i, col_i]) and data.size <= 200:
                        ax.text(col_i, row_i, f"{data[row_i, col_i]:.3f}" if metric != "fluorescence"
                                else f"{data[row_i, col_i]:.1f}", ha="center", va="center",
                                fontsize=8, color="white" if data[row_i, col_i] > np.nanmean(data) else "black")
            extra = f"; {settings.series}={series_value:g}" if series_value is not None else ""
            ax.set_title(make_title(settings, manager, label + extra, fixed))
            fig.colorbar(im, ax=ax, label=ylabel)
            fig.tight_layout()


def plot_per_tweezer_survival(manager: PlotManager, settings: Settings, base: pd.DataFrame,
                             valid: np.ndarray, initial: np.ndarray, final: np.ndarray,
                             rois: list[int], pair_name: str, fixed: dict):
    if settings.mode != "1d":
        print("Individual tweezer survival curves require Analysis_Scan_Mode='1D'; skipping")
        return
    chosen = plotted_rois(settings, rois)
    stem = f"survival_{pair_name.replace('->', '_to_')}_per_tweezer"
    fig = manager.figure(stem, figsize=(12, 7))
    ax = fig.add_subplot(111)

    tables = []
    for roi in chosen:
        j = rois.index(roi)
        series = make_survival_data(base, valid, initial[:, [j]], final[:, [j]],
                                    aggregation_axes(settings))
        if series.empty:
            continue
        grouped = summarize_survival(series, aggregation_axes(settings))
        if grouped.empty:
            continue
        table = grouped.copy()
        table.insert(0, "tweezer", roi)
        tables.append(table)
        if settings.series:
            # Keep color per ROI while distinguishing series by line style.
            groups = list(grouped.groupby(settings.series, sort=True))
        else:
            groups = [(None, grouped)]
        for series_val, points in groups:
            points = points.sort_values(settings.x)
            x = points[settings.x].to_numpy(dtype=float)
            y = points["survival"].to_numpy(dtype=float)
            err = points["sem"].to_numpy(dtype=float)
            label = f"TW {roi}" + (f"; {settings.series}={series_val:g}" if series_val is not None else "")
            handle = ax.errorbar(x, y, yerr=err, fmt="o-", capsize=2,
                                 markersize=3, linewidth=1, label=label)
            fitted = fit_curve(x, y, err, settings.fit, settings.fit_x_min,
                               settings.fit_x_max, points["n_initial"], points["n_survived"])
            manager.record_fit(fitted, "survival", pair_name, roi=roi, series=series_val)
            draw_fit(ax, x, fitted, handle[0].get_color())
    ax.set_xlabel(axis_label(settings.x, settings.x_unit))
    ax.set_ylabel(f"P(image {pair_name[-1]} occupied | image {pair_name[0]} occupied)")
    ax.set_ylim(-0.05, 1.05)
    ax.set_title(make_title(settings, manager, f"Image {pair_name} per tweezer", fixed))
    ax.grid(alpha=0.25)
    if ax.has_data():
        ax.legend(ncol=4, fontsize=7, loc="upper center", bbox_to_anchor=(0.5, -0.12))
    fig.tight_layout()
    fig.subplots_adjust(bottom=0.20)
    if tables:
        manager.tables[stem] = (
        pd.concat(tables, ignore_index=True)
        .sort_values(["tweezer", *aggregation_axes(settings)])
        .reset_index(drop=True)
    )


def plot_per_tweezer_metric(manager, settings, grouped, rois, image, fixed, metric):
    if settings.mode != "1d":
        print(f"Individual {metric} curves require a 1D scan; skipping")
        return
    fig = manager.figure(f"{metric}_image_{image}_per_tweezer", figsize=(12, 7))
    ax = fig.add_subplot(111)
    for roi in plotted_rois(settings, rois):
        series_list = list(grouped.groupby(settings.series, sort=True)) if settings.series else [(None, grouped)]
        for val, points in series_list:
            points = points.sort_values(settings.x)
            x = points[settings.x].to_numpy(dtype=float)
            value_column = f"tw{roi}_mean" if metric == "fluorescence" else f"tw{roi}_occupancy"
            y = points[value_column].to_numpy(dtype=float)
            err = points[f"tw{roi}_sem"].to_numpy(dtype=float)
            label = f"TW {roi}" + (f"; {settings.series}={val:g}" if val is not None else "")
            handle = ax.errorbar(x, y, yerr=err, fmt="o-", capsize=2, markersize=3, label=label)
            fitted = fit_curve(x, y, err, settings.fit, settings.fit_x_min, settings.fit_x_max)
            manager.record_fit(fitted, metric, str(image), roi=roi, series=val)
            draw_fit(ax, x, fitted, handle[0].get_color())
    ax.set_xlabel(axis_label(settings.x, settings.x_unit))
    ax.set_ylabel("Mean ROI integral" if metric == "fluorescence" else "Occupancy fraction")
    if metric == "occupancy":
        ax.set_ylim(-0.05, 1.05)
    ax.set_title(make_title(settings, manager, f"Image {image} {metric} per tweezer", fixed))
    ax.grid(alpha=0.25)
    if ax.has_data():
        ax.legend(ncol=4, fontsize=7, loc="upper center", bbox_to_anchor=(0.5, -0.12))
    fig.tight_layout()
    fig.subplots_adjust(bottom=0.20)
def plot_average_array(manager, settings, analyser, valid, image, fixed):
    
    n_rois = infer_roi_count(analyser)
    side = math.isqrt(n_rois)

    if side * side != n_rois:
        print(f"Average array requires a square array, got {n_rois} ROIs")
        return

    # Always use the entire array, regardless of selected ROIs.
    rois = list(range(1, n_rois + 1))

    matrix = load_matrix(analyser, rois, image, "occupied", optional=True)

    if matrix is None:
        return

    # Include all shots within the selected analysis slice.
    matrix = matrix[valid]

    # Exclude missing measurements independently for each tweezer.
    n_valid = np.isfinite(matrix).sum(axis=0)
    n_occupied = (matrix == 1).sum(axis=0)

    average = np.divide(
        n_occupied,
        n_valid,
        out=np.full(n_rois, np.nan),
        where=n_valid > 0
    )

    if not np.any(np.isfinite(average)):
        return

    average_grid = average.reshape(side, side)

    mean_occupancy = np.nanmean(average)

    stem = f"average_array_image_{image}"

    fig = manager.figure(stem, figsize=(9, 8))
    ax = fig.add_subplot(111)

    im = ax.imshow(
        average_grid,
        cmap="viridis",
        origin="upper",
        interpolation="nearest",
        vmin=0,
        vmax=1
    )

    # Display loading probability for each tweezer.
    for row in range(side):
        for col in range(side):

            value = average_grid[row, col]

            if np.isfinite(value):
                ax.text(
                    col, row, f"{value:.2f}",
                    ha="center", va="center",
                    fontsize=8,
                    color="black" if value > 0.6 else "white"
                )

    ax.set_xticks(range(side), range(1, side + 1))
    ax.set_yticks(range(side), range(1, side + 1))

    ax.set_xlabel("Tweezer column")
    ax.set_ylabel("Tweezer row")

    ax.set_title(make_title(
        settings, manager,
        f"Image {image} — Average occupancy\n"
        f"{side}x{side} array | {len(matrix)} shots | "
        f"Mean loading: {mean_occupancy:.1%}",
        fixed
    ))

    fig.colorbar(im, ax=ax, label="Occupancy probability")

    fig.tight_layout()

    # Save individual tweezer statistics to CSV.
    manager.tables[stem] = pd.DataFrame({
        "tweezer": rois,
        "row": np.arange(n_rois) // side + 1,
        "column": np.arange(n_rois) % side + 1,
        "occupancy": average,
        "n_valid_shots": n_valid,
        "n_occupied_shots": n_occupied
    })
def plot_average_orca_image(manager, settings, df, analyser, valid, image, fixed):
    
    from lyse import Run


    image_names = {
        1: "TweezFluo",
        2: "second-shot",
        3: "third-shot",
    }

    background_names = {
        1: "background_mean",
        2: "background_mean_2nd",
        3: "background_mean_3rd",
    }

    image_name = image_names[image]
    background_name = background_names[image]

    selected_df = df.iloc[np.flatnonzero(valid)]
    selected_analyser = analyser.iloc[np.flatnonzero(valid)]
    # Read ROI geometry directly from FluoAnalyser_tweez results.
    def read_geometry(name):
        if name not in selected_analyser.columns:
            raise ValueError(
                f"Missing {name}. Rerun FluoAnalyser_tweez "
                "for the selected shots."
            )

        values = selected_analyser[name].to_numpy(dtype=float)

        if not np.all(np.isfinite(values)):
            raise ValueError(f"Missing ROI geometry in some shots: {name}")

        unique = np.unique(values)

        if len(unique) != 1:
            raise ValueError(
                f"Inconsistent ROI geometry across shots: "
                f"{name} = {unique}"
            )

        return int(unique[0])


    NROWS = read_geometry("roi_nrows")
    NCOLS = read_geometry("roi_ncols")

    X0 = read_geometry("roi_x0")
    Y0 = read_geometry("roi_y0")

    DX = read_geometry("roi_dx")
    DY = read_geometry("roi_dy")

    print(
        f"Using saved ROI geometry: {NROWS}x{NCOLS}, "
        f"X0={X0}, Y0={Y0}, DX={DX}, DY={DY}"
    )
    paths = global_series(selected_df, "filepath")
    camera_rois = global_series(selected_df, "Orca_ROI")

    if camera_rois.nunique() != 1:
        raise ValueError("Cannot average different camera ROI configurations")

    if str(camera_rois.iloc[0]) not in ("mot", "tweez"):
        raise ValueError("Average image requires Orca_ROI='mot' or 'tweez'")

    if background_name not in selected_analyser.columns:
        print(f"No background results for image {image}")
        return

    backgrounds = selected_analyser[background_name].to_numpy(dtype=float)

    rois = list(range(1, NROWS * NCOLS + 1))
    occupancy = load_matrix(selected_analyser, rois, image, "occupied", optional=True)

    if occupancy is None:
        return

    image_sum = None
    image_count = None
    pixel_tweezer = None
    n_images = 0

    # ========================================================
    # CONDITIONAL IMAGE AVERAGING
    # ========================================================

    for filepath, background, occ_row in zip(paths, backgrounds, occupancy):

        if not np.isfinite(background):
            continue

        try:
            with Run(str(filepath)).open("r") as shot:
                raw = shot.get_image("Orca_Camera", image_name, "frame")

        except (KeyError, OSError) as exc:
            print(f"Skipping {filepath}: {exc}")
            continue

        if raw.ndim == 3:
            raw = np.mean(raw, axis=0, dtype=np.float64)
        else:
            raw = raw.astype(np.float64)

        if raw.ndim != 2:
            raise ValueError(f"Unexpected camera image shape: {raw.shape}")

        corrected = raw - background

        if image_sum is None:

            image_sum = np.zeros_like(corrected, dtype=np.float64)
            image_count = np.zeros_like(corrected, dtype=np.int64)

            # Assign every camera pixel to its nearest tweezer.
            yy, xx = np.indices(corrected.shape)

            col = np.clip(
                np.rint((xx - X0) / DX).astype(int),
                0, NCOLS - 1
            )

            row = np.clip(
                np.rint((yy - Y0) / DY).astype(int),
                0, NROWS - 1
            )

            pixel_tweezer = row * NCOLS + col

        if corrected.shape != image_sum.shape:
            raise ValueError("Camera image shape changed between shots")

        # Only include pixels associated with occupied tweezers.
        occupied_pixels = occ_row[pixel_tweezer] == 1

        mask = occupied_pixels & np.isfinite(corrected)

        image_sum[mask] += corrected[mask]
        image_count[mask] += 1

        if np.any(mask):
            n_images += 1

    if image_sum is None or n_images == 0:
        print(f"No occupied atom images available for image {image}")
        return

    average_image = np.divide(
        image_sum,
        image_count,
        out=np.full_like(image_sum, np.nan),
        where=image_count > 0
    )

    # ========================================================
    # PLOT FULL CONDITIONAL ORCA IMAGE
    # ========================================================

    stem = f"conditional_orca_image_{image}"

    fig = manager.figure(stem, figsize=(10, 9))
    ax = fig.add_subplot(111)

    im = ax.imshow(
        average_image,
        cmap="plasma",
        interpolation="nearest",
        origin="upper",
        aspect="equal",
        vmin=0,
        vmax=None
    )

    ax.set_xlabel("Camera x (pixels)")
    ax.set_ylabel("Camera y (pixels)")

    ax.set_title(make_title(
        settings,
        manager,
        f"Conditional ORCA image {image} ({n_images} shots)",
        fixed
    ))

    fig.colorbar(
        im,
        ax=ax,
        label="Mean conditional fluorescence (camera counts)"
    )

    fig.tight_layout()

    manager.tables[stem] = pd.DataFrame(average_image)
    manager.tables[f"{stem}_counts"] = pd.DataFrame(image_count)

    print(f"Conditional ORCA average: {n_images}/{len(paths)} shots")
def run_analysis(df: pd.DataFrame, analyser: pd.DataFrame, settings: Settings,
                 manager: PlotManager):
    #print("Available analyser results:", analyser.columns.tolist(), flush=True)

    n_rois = infer_roi_count(analyser)
    # print("\n--- DEBUG: FluoAnalyser_tweez columns ---")
    # print(f"Number of columns: {len(analyser.columns)}")
    # print(analyser.columns.tolist())
    # print("-----------------------------------------\n")
    rois = choose_rois(settings, n_rois)
    #print(f"Analyzing {len(rois)} of {n_rois} ROIs; requested metrics: {settings.metrics}")
    base, valid, fixed = scan_measurements(df, settings)
    manager.paths = global_series(df.iloc[np.flatnonzero(valid)], "filepath").copy()
    if manager.embedded:
        manager.dataset_label = dataset_label(manager.paths)
        if fixed:
            manager.overrides["Analysis_Fixed_Values"] = ";".join(
                f"{name}={value!r}" for name, value in fixed.items()
            )
    axes = aggregation_axes(settings)
    # Average tweezer occupancy probability.
    if settings.average_array:
        for image in settings.images:
            plot_average_array(manager, settings, analyser, valid, image, fixed)

    # Average actual ORCA camera images.
    if settings.average_orca_image:
        for image in settings.images:
            plot_average_orca_image(manager, settings, df, analyser, valid, image, fixed)
    if "survival" in settings.metrics:
        for initial_image, final_image in settings.pairs:
            pair_name = f"{initial_image}->{final_image}"
            optional = len(settings.pairs) > 1 and final_image == 3
            initial = load_matrix(analyser, rois, initial_image, "occupied", optional=optional)
            final = load_matrix(analyser, rois, final_image, "occupied", optional=optional)
            if initial is None or final is None:
                continue
            data = make_survival_data(base, valid, initial, final, axes)
            grouped = summarize_survival(data, axes) if not data.empty else pd.DataFrame()
            if not grouped.empty:
                print(f"\nSURVIVAL {pair_name}:")
                print(grouped.to_string(index=False))
                plot_metric(manager, settings, grouped, "survival",
                            f"P(image {final_image} occupied | image {initial_image} occupied)",
                            "survival", "sem", f"Survival {pair_name}",
                            f"survival_{initial_image}_to_{final_image}", fixed)
            if settings.per_tweezer and not grouped.empty:
                plot_per_tweezer_survival(manager, settings, base, valid, initial,
                                          final, rois, pair_name, fixed)

    for image in settings.images:
        if "fluorescence" in settings.metrics:
            matrix = load_matrix(analyser, rois, image, "integral", optional=(image == 3))
            if matrix is not None and np.any(np.isfinite(matrix)):
                grouped = aggregate_fluorescence(base, valid, matrix, axes, rois)
                plot_metric(manager, settings, grouped, "fluorescence", "Mean ROI integral",
                            "mean_roi_integral", "sem_roi_integral",
                            f"Image {image} fluorescence", f"fluorescence_image_{image}", fixed)
                if settings.per_tweezer and not grouped.empty:
                    plot_per_tweezer_metric(manager, settings, grouped, rois, image, fixed, "fluorescence")
        if "occupancy" in settings.metrics:
            matrix = load_matrix(analyser, rois, image, "occupied", optional=(image == 3))
            if matrix is not None and np.any(np.isfinite(matrix)):
                grouped = aggregate_occupancy(base, valid, matrix, axes, rois)
                plot_metric(manager, settings, grouped, "occupancy", "Fraction of occupied ROIs",
                            "occupancy_fraction", "sem_occupancy",
                            f"Image {image} occupancy", f"occupancy_image_{image}", fixed)
                if settings.per_tweezer and not grouped.empty:
                    plot_per_tweezer_metric(manager, settings, grouped, rois, image, fixed, "occupancy")


def dataset_label(paths: pd.Series) -> str:
    names = [ntpath.basename(str(p)) for p in paths]
    labels = []
    for path in names:
        date = path[:10]
        m = re.search(r"_(\d{4})_", path)
        if m:
            labels.append((date, int(m.group(1))))
    if not labels:
        return f"{len(names)} loaded shots"
    grouped = {}
    for d, i in labels:
        grouped.setdefault(d, set()).add(i)
    return "; ".join(f"{day} datasets " + ", ".join(f"{n:04d}" for n in sorted(values))
                     for day, values in sorted(grouped.items()))


def filename_stem(paths: pd.Series, title: str) -> str:
    names = [ntpath.basename(str(p)) for p in paths]
    date = names[-1][:10] if names else "unknown-date"
    ds = sorted(set(int(m.group(1)) for name in names
                    if (m := re.search(r"_(\d{4})_", name))))
    span = f"ds{ds[0]:04d}-{ds[-1]:04d}" if ds else "loaded"
    digest = hashlib.sha1("\n".join(sorted(paths.astype(str))).encode()).hexdigest()[:8]
    safe_title = re.sub(r"[^a-zA-Z0-9_-]+", "_", title)[:35].strip("_") or "analysis"
    return f"{date}_{span}_n{len(paths)}_{digest}_{safe_title}"


def safe_output_stem(name: str) -> str:
    """Keep plot and table names usable as Windows and POSIX filenames."""
    stem = re.sub(r"[^a-zA-Z0-9_.-]+", "_", name.replace("->", "_to_")).strip("._")
    if re.fullmatch(r"CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9]", stem.partition(".")[0], re.IGNORECASE):
        return f"_{stem}"
    return stem or "result"


def save_outputs(manager: PlotManager, paths: pd.Series):
    settings = manager.settings
    # Consistent with original script: parent of the individual run folder.
    outdir = Path(str(paths.iloc[-1])).parent.parent
    stem = filename_stem(paths, settings.title)
    if settings.save_plots or settings.save_csv:
        outdir.mkdir(parents=True, exist_ok=True)
    if settings.save_plots:
        for name, fig in manager.figures:
            path = outdir / f"{stem}_{safe_output_stem(name)}.png"
            fig.savefig(path, dpi=200, bbox_inches="tight")
            print(f"Saved plot: {path}")
    if settings.save_csv:
        for name, table in manager.tables.items():
            path = outdir / f"{stem}_{safe_output_stem(name)}.csv"
            table.to_csv(path, index=False)
            print(f"Saved numerical results: {path}")
        if manager.fits:
            path = outdir / f"{stem}_fits.csv"
            pd.DataFrame(manager.fits).to_csv(path, index=False)
            print(f"Saved fit parameters: {path}")
    if manager.fits:
        print("\nFIT RESULTS:")
        print(pd.DataFrame(manager.fits).to_string(index=False))


def analyze_dataframe(dataframe: pd.DataFrame, display: bool = True, *,
                      overrides: dict | None = None, explicit_selection: bool = False,
                      embedded: bool = False) -> PlotManager | None:
    """Run on a Lyse dataframe or on the exact sequence selection supplied by the GUI."""
    if dataframe.empty:
        raise RuntimeError("Lyse has no loaded shots")
    if "filepath" not in dataframe:
        raise KeyError("Lyse dataframe has no filepath column")
    if ANALYSER_GROUP not in dataframe:
        raise KeyError(f"Lyse dataframe lacks results group {ANALYSER_GROUP!r}")
    settings = effective_settings(dataframe.iloc[-1], overrides)
    if not settings.enabled:
        print("Analysis_Enable=False on latest shot: no plots requested")
        return None
    df = dataframe if explicit_selection else select_matching_settings(dataframe)
    df = filter_rearrangement(df)
    if df.empty:
        raise RuntimeError("No shots remain after analysis and rearrangement filtering")
    analyser = df[ANALYSER_GROUP].copy()

    # Flatten Lyse MultiIndex result columns.
    if isinstance(analyser.columns, pd.MultiIndex):
        analyser.columns = analyser.columns.get_level_values(0)

    if analyser.columns.duplicated().any():
        raise ValueError("Duplicate analyser columns after flattening")
    if explicit_selection:
        analyser = analyser.dropna(axis=1, how="all")
    manager = PlotManager(settings, dataset_label(global_series(df, "filepath")), embedded=embedded)
    if overrides is not None:
        manager.overrides = dict(overrides)
    run_analysis(df, analyser, settings, manager)
    if not embedded:
        save_outputs(manager, global_series(df, "filepath"))
    if display and manager.figures:
        plt.show()
    return manager


def main():
    import lyse
    # Lyse automatically collects figures; avoid plt.show() inside its worker.
    analyze_dataframe(lyse.data(), display=False)


if __name__ == "__main__":
    try:
        main()
    except Exception:
        traceback.print_exc()
        raise

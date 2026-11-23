"""
N-dimensional fluorescence tweezer ROI analysis for Lyse.

- Supports any number of scan parameters.
- Averages over all tweezers at each N-D scan coordinate.
- Treats first and second fluorescence images separately.
- 1D scan: error-bar plot
- 2D scan: heatmap
- 3D+ scan: 2D heatmap slice with other dimensions fixed
- Saves the complete N-D results table as CSV
"""

from __future__ import annotations

from collections import defaultdict
from datetime import datetime
from pathlib import Path
from scipy.optimize import curve_fit

import lyse
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import seaborn as sns
plt.rcParams.update({
    "font.family": "DejaVu Sans",
    "font.size": 11,
    "axes.labelsize": 12,
    "axes.titlesize": 13,
    "axes.titleweight": "normal",
    "axes.linewidth": 0.8,
    "axes.spines.top": False,
    "axes.spines.right": False,
    "axes.axisbelow": True,
    "xtick.direction": "out",
    "ytick.direction": "out",
    "legend.frameon": False,
    "figure.facecolor": "white",
    "axes.facecolor": "white",
    "figure.dpi": 120,
})

def close_lyse_figure_if_open(identifier):
    """Close a plot safely under Lyse's custom matplotlib figure manager.

    Unlike matplotlib.pyplot.close, Lyse's override raises KeyError if
    an identifier hasn't been allocated in the current analysis worker.
    That is normal when switching Runmanager modes (e.g. MJ0 to PH).
    """
    try:
        plt.close(identifier)
    except KeyError:
        pass


# =============================================================================
# CONFIGURATION
# =============================================================================
#
# EXPERIMENT MODES
# ----------------
# The experiment mode is selected in RUNMANAGER, not here:
#
#   MJ0 spectroscopy:
#       MJ0_Spectroscopy = True
#
#   MJ1 spectroscopy:
#       MJ1_Spectroscopy = True
#
#   Parametric heating:
#       Parametric_heating = True  (automatic survival vs Parametric_Mod_Freq)
#       No edits to PLOT_AXES / SCAN_NAMES / One_D required.
#
#   Release and recapture:
#       release_recapture = True
#
#   Rearrangement:
#       rearrangement = True
#
#   Normal fluorescence scan:
#       MJ0_Spectroscopy = False
#       MJ1_Spectroscopy = False
#       release_recapture = False
#
# IMPORTANT:
#   The corresponding spectroscopy/survival plots are selected
#   automatically from these globals inside main().
#
#   When MJ0, MJ1, or release_recapture is enabled, main()
#   returns after producing the spectroscopy/survival plots.
#   The normal fluorescence plotting options will not execute.
#   
# =============================================================================


# =============================================================================
# 1. TWEEZER ARRAY CONFIGURATION
# =============================================================================

N_TWEEZERS = 100
One_D = True
# Which tweezers to include in individual survival plots.
# Numbering is 1-based: TW 1 to TW 36.
TWEEZERS_TO_PLOT = list(range(1, N_TWEEZERS + 1))
TWEEZERS_TO_PLOT = list(range(4, 21))  # Includes TW 20
PLOT_SURVIVAL_PER_TWEEZER = False
# Examples:
TWEEZERS_TO_PLOT = [12,13]
TWEEZERS_TO_PLOT = [11, 12, 13, 14, 15, 16]
# TWEEZERS_TO_PLOT = [33]

# =============================================================================
# 2. GENERAL PLOTTING AND FILE OUTPUT
# =============================================================================

SAVE_PLOTS = True
SAVE_CSV = False

# General fluorescence plots (normal N-D scan branch only).

# 6x6 grid: one subplot per tweezer
PLOT_INDIVIDUAL_TWEEZERS = False

# Three panels: all selected tweezers, grouped by image number
PLOT_ALL_TWEEZERS = False

# Survival probability versus the selected normal scan parameter.
PLOT_SURV_PROB_SCAN = True

# Survival versus hold time between images 1 and 2.
PLOT_SURV_PROB = True


# =============================================================================
# 3. MJ0 SPECTROSCOPY SETTINGS
# =============================================================================
#
# RUNMANAGER:
#   MJ0_Spectroscopy = True
#
# Scan parameter:
#   SisyphusMJ0_Freq
#
# Main output:
#   Overall conditional survival: image 1 -> image 2
#
# Optional output:
#   Individual survival curves for the selected tweezers
#
# NOTE:
#   PLOT_SURVIVAL_PER_TWEEZER is also used by MJ1,
#   release-and-recapture, and hold-survival analysis.
# =============================================================================
FIT_MJ0_LOSS_GAUSSIAN = False

# Display fitted widths in a 6x6 heatmap.
PLOT_SIGMA = False

# Storage for Gaussian fit widths.
sigma_array = np.full(N_TWEEZERS, np.nan)


# =============================================================================
# 4. MJ1 SPECTROSCOPY SETTINGS
# =============================================================================
#
# RUNMANAGER:
#   MJ1_Spectroscopy = True
#
# Survival definition:
#   Image 2 -> Image 3
#
# Main MJ1 plot:
#   plot_mj1_multiple_curves()
#   X-axis: MJ1_Recap_Release_duration
#   Separate curves: MJ1_Spectroscopy_duration
#
# Individual MJ1 survival plot:
#   Controlled by PLOT_SURVIVAL_PER_TWEEZER
#   Uses MJ1_SCAN_NAME below.
#
# IMPORTANT:
#   MJ1_SCAN_NAME does not change the X-axis of
#   plot_mj1_multiple_curves(), which currently has its
#   own hard-coded parameter selection.
# =============================================================================

# Individual MJ1 survival spectroscopy X-axis
MJ1_SCAN_NAME = "SisyphusMJ1_Freq"
MJ1_X_LABEL = "SisyphusMJ1_Freq (MHz)"
MJ1_X_SCALE = 1.0

# Alternative frequency scan:
# MJ1_SCAN_NAME = "SisyphusMJ1_Freq"
# MJ1_X_LABEL = "SisyphusMJ1_Freq (MHz)"
# MJ1_X_SCALE = 1.0

# =============================================================================
# 5. RELEASE-AND-RECAPTURE SETTINGS
# =============================================================================
#
# RUNMANAGER:
#   release_recapture = True
#
# Scan parameter:
#   release_time
#
# Survival definition:
#   Image 2 -> Image 3
#
# Main output:
#   Overall recapture probability
#
# Optional:
#   Individual recapture curves when
#   PLOT_SURVIVAL_PER_TWEEZER = True
#
# No additional dedicated switches are needed here.
# =============================================================================


# =============================================================================
# 6. REARRANGEMENT / FINAL 4x4 ARRAY
# =============================================================================
#
# RUNMANAGER:
#   rearrangement = True
#
# Initial array:
#   6x6 = 36 positions
#
# Target array:
#   4x4 = 16 positions
#
# The target ROI indices below refer to the original 6x6
# indexing (zero-based).
#
# The 4x4 fluorescence plot is only run when rearrangement
# is enabled for all retained shots.
#
# IMPORTANT:
#   The rearrangement-validity filter runs independently
#   of these plotting switches.
# =============================================================================

# Plot individual fluorescence of the final 16 tweezers.
PLOT_4X4_FLUORESCENCE = True

# Fit individual 4x4 fluorescence peaks with Gaussians.
FIT_4X4_GAUSSIAN = True

# Zero-based indices within the original 6x6 array.
TARGET_ROIS_4X4 = [
    7, 8, 9, 10,
    13, 14, 15, 16,
    19, 20, 21, 22,
    25, 26, 27, 28
]

# Select which of the final 16 tweezers to show.
# Numbering here is 1-based within the 4x4 target.
TWEEZERS_4X4_TO_PLOT = list(range(1, 17))

# Example:
# TWEEZERS_4X4_TO_PLOT = [1]


# =============================================================================
# 7. NORMAL FLUORESCENCE SCANS
# =============================================================================
#
# Used when the special MJ0, MJ1, and release-recapture
# modes are disabled.
#
# SCAN_NAMES contains all parameters included in the
# N-dimensional aggregation.
#
# PLOT_AXES selects which parameter(s) to display.
#
# 1D: PLOT_AXES = (i,)
# 2D: PLOT_AXES = (i, j)
#
# The indices below are the ACTUAL Python list indices.
# =============================================================================

One_D = True
PLOT_GENERAL_SCANS = True
# Additional 2D heatmaps: average occupied sites divided by N_TWEEZERS.
# Uses the single-shot 0/1 occupancy results, not new image processing.
PLOT_OCCUPANCY_2D = True
SCAN_NAMES = [
    "Parametric_Mod_Freq",                     # 0
    "SisyphusImg_SetPoint",                     # 1
    # "Parametric_Mod_Freq",             # 2
    # "SisyphusImg_Pow",             # 3
    # "ImagingFluo_SetPoint",        # 4
    # "QuantizAxis_Y_Coils_Current",# 5
    # "MJ1_Recap_Release_duration",  # 6
    # "SisyphusImg_Frq_2",           # 7
    # "FluoImaging_duration",        # 8
]

SCAN_UNITS = [
    "kHz",  # LAC_Frq
    "V",   # LAC_Pow
#     "kHz",  # Parametric_Mod_Freq
#     "dB",   # SisyphusImg_Pow
#     "MHz",  # ImagingFluo_SetPoint (verify actual units)
#     "V",    # QuantizAxis_Y_Coils_Current
#     "us",   # MJ1_Recap_Release_duration
#     "MHz",  # SisyphusImg_Frq_2
#     "ms",   # FluoImaging_duration
]

# Choose which parameter(s) to plot.
if One_D:
    PLOT_AXES = (0,)      # SisyphusImg_Frq
else:
    PLOT_AXES = (0, 1)    # SisyphusImg_Frq vs SisyphusImg_Pow


# =============================================================================
# 8. FIXED PARAMETERS FOR N-D SCANS
# =============================================================================
#
# When plotting a 1D or 2D slice of a larger scan, every
# remaining scan dimension must be fixed.
#
# Leave FIXED_VALUES empty to automatically select the
# middle available value for each non-plotted dimension.
#
# Alternatively, specify values explicitly.
# =============================================================================

FIXED_VALUES = {}

# Example:
# FIXED_VALUES = {
#     "LAC_Frq": -1.2,
#     "LAC_Pow": 17,
# }


# =============================================================================
# 9. OPTIONAL SIGMOID FITS
# =============================================================================
#
# Used for sigmoid fitting of fluorescence data in the
# normal all-tweezer plotting branch.
#
# FIT_SIGMOID:
#   Fit individual tweezers in image 2.
#
# FIT_SIGMOID_MEAN:
#   Reserved switch for mean-fluorescence fitting.
# =============================================================================

FIT_SIGMOID = False
FIT_SIGMOID_MEAN = False

FIT_X_MIN = -3.0
FIT_X_MAX = -2.0


# =============================================================================
# END CONFIGURATION
# =============================================================================

def scalar_per_shot(values, name: str) -> np.ndarray:
    """
    Convert one Lyse dataframe column to exactly one finite scalar per shot.

    Raises a clear error instead of silently accepting arrays or lists.
    """
    output = []

    for index, value in enumerate(values):
        array = np.asarray(value)

        if array.size != 1:
            raise ValueError(
                f"'{name}' must contain one scalar per shot. "
                f"Shot {index} contains shape {array.shape}."
            )

        output.append(float(array.reshape(-1)[0]))

    return np.asarray(output, dtype=float)

def plot_parametric_heating_survival(
    df: pd.DataFrame,
    analyser: pd.DataFrame,
    dataset_label: str,
):
    """Automatically plot Image 1 -> Image 2 survival for PH shots.

    Runmanager flag: Parametric_heating
    Scan variable: Parametric_Mod_Freq (stored in Hz; plotted in kHz)

    FluoAnalyser_tweez saves mj0_n_initial and mj0_n_survived for
    every second-shot measurement, even when MJ0_Spectroscopy is False.
    Hence these counts also correctly describe survival during PH.
    """
    figure_number = 111  # Lyse requires integer Matplotlib figure identifiers.

    required_globals = ["Parametric_heating", "Parametric_Mod_Freq"]
    required_results = ["mj0_n_initial", "mj0_n_survived"]
    missing = (
        [name for name in required_globals if name not in df.columns]
        + [name for name in required_results if name not in analyser.columns]
    )
    if missing:
        print(f"Skipping parametric heating survival: missing {missing}")
        close_lyse_figure_if_open(figure_number)
        return None

    enabled = scalar_per_shot(df["Parametric_heating"], "Parametric_heating") != 0
    if not enabled[-1]:
        close_lyse_figure_if_open(figure_number)
        return None

    frequency_hz = scalar_per_shot(df["Parametric_Mod_Freq"], "Parametric_Mod_Freq")
    n_initial = scalar_per_shot(analyser["mj0_n_initial"], "mj0_n_initial")
    n_survived = scalar_per_shot(analyser["mj0_n_survived"], "mj0_n_survived")

    # Parametric heating is performed between Image 1 and Image 2.
    valid = (
        enabled
        & np.isfinite(frequency_hz)
        & (frequency_hz > 0)
        & np.isfinite(n_initial)
        & np.isfinite(n_survived)
        & (n_initial > 0)
        & (n_survived >= 0)
        & (n_survived <= n_initial)
    )
    if "second_shot" in df.columns:
        valid &= scalar_per_shot(df["second_shot"], "second_shot") != 0

    if not np.any(valid):
        print("No valid parametric heating survival measurements yet.")
        close_lyse_figure_if_open(figure_number)
        return None

    # Pool repetitions at each modulation frequency, weighting by the
    # number of initially occupied sites (same definition as the MJ0 plot).
    measurements = pd.DataFrame({
        "frequency_kHz": np.round(frequency_hz[valid] , 6),
        "n_initial": n_initial[valid],
        "n_survived": n_survived[valid],
    })
    grouped = (
        measurements.groupby("frequency_kHz", sort=True)
        .agg(
            n_initial=("n_initial", "sum"),
            n_survived=("n_survived", "sum"),
            n_shots=("frequency_kHz", "size"),
        )
        .reset_index()
    )
    grouped["survival"] = grouped["n_survived"] / grouped["n_initial"]
    grouped["sem"] = np.sqrt(
        grouped["survival"] * (1 - grouped["survival"]) / grouped["n_initial"]
    )

    fig = plt.figure(figure_number, figsize=(9, 6))
    fig.clear()
    ax = fig.add_subplot(111)
    ax.errorbar(
        grouped["frequency_kHz"], grouped["survival"],
        yerr=grouped["sem"], fmt="o-", capsize=4, markersize=5,
    )
    ax.set_xlabel("Parametric modulation frequency (kHz)")
    ax.set_ylabel("Conditional survival: Image 1 -> Image 2")
    ax.set_ylim(-0.03, 1.03)
    ax.set_title(f"Parametric heating — {dataset_label}")
    ax.grid(axis="y", alpha=0.25)
    fig.tight_layout()

    print("\nPARAMETRIC HEATING SURVIVAL (Image 1 -> Image 2):")
    print(grouped.to_string(index=False))
    return fig


def plot_mj0_survival(
    df: pd.DataFrame,
    analyser: pd.DataFrame,
    dataset_label: str,
):
    """
    Plot conditional survival versus SisyphusMJ0_Freq.

    For each frequency:

        P_survival =
            sum(N_survived) / sum(N_initial)

    where N_initial is the number of occupied tweezers in image 1,
    and N_survived is the number of those same tweezers occupied
    in image 2.
    """

    figure_name = "MJ0 loss spectroscopy"

    # ---------------------------------------------------------
    # Check required globals/results
    # ---------------------------------------------------------

    required_globals = [
        "MJ0_Spectroscopy",
        "SisyphusMJ0_Freq",
    ]

    required_results = [
        "mj0_n_initial",
        "mj0_n_survived",
    ]

    missing_globals = [
        name for name in required_globals
        if name not in df.columns
    ]

    missing_results = [
        name for name in required_results
        if name not in analyser.columns
    ]

    if missing_globals or missing_results:
        print(
            "Skipping MJ0 plot. Missing:",
            missing_globals + missing_results,
        )
        return None


    # ---------------------------------------------------------
    # Read values for every loaded shot
    # ---------------------------------------------------------

    mj0_raw = scalar_per_shot(
        df["MJ0_Spectroscopy"],
        "MJ0_Spectroscopy",
    )

    mj0_enabled = (
        np.isfinite(mj0_raw)
        & (mj0_raw != 0)
    )

    # If the CURRENT shot does not have MJ0 enabled,
    # do not show an old/stale spectroscopy plot.
    if not mj0_enabled[-1]:
        close_lyse_figure_if_open(101)
        return None


    frequencies = scalar_per_shot(
        df["SisyphusMJ0_Freq"],
        "SisyphusMJ0_Freq",
    )

    n_initial = scalar_per_shot(
        analyser["mj0_n_initial"],
        "mj0_n_initial",
    )

    n_survived = scalar_per_shot(
        analyser["mj0_n_survived"],
        "mj0_n_survived",
    )


    # ---------------------------------------------------------
    # Only use valid MJ0 shots
    # ---------------------------------------------------------

    valid = (
        mj0_enabled
        & np.isfinite(frequencies)
        & np.isfinite(n_initial)
        & np.isfinite(n_survived)
        & (n_initial > 0)
    )

    if not np.any(valid):
        print("No valid MJ0 spectroscopy shots yet.")
        return None


    mj0_data = pd.DataFrame({
        "frequency": frequencies[valid],
        "n_initial": n_initial[valid],
        "n_survived": n_survived[valid],
    })


    # ---------------------------------------------------------
    # Combine repetitions at each frequency
    # ---------------------------------------------------------

    grouped = (
        mj0_data
        .groupby("frequency", sort=True)
        .agg(
            n_initial=("n_initial", "sum"),
            n_survived=("n_survived", "sum"),
            n_shots=("frequency", "size"),
        )
        .reset_index()
    )

    grouped["survival"] = (
        grouped["n_survived"]
        / grouped["n_initial"]
    )

    # Binomial standard error
    grouped["sem"] = np.sqrt(
        grouped["survival"]
        * (1.0 - grouped["survival"])
        / grouped["n_initial"]
    )


    # ---------------------------------------------------------
    # Plot
    # ---------------------------------------------------------

    fig = plt.figure(
        101,
        figsize=(9, 6),
    )

    fig.clear()

    ax = fig.add_subplot(111)

    ax.errorbar(
        grouped["frequency"],
        grouped["survival"],
        yerr=grouped["sem"],
        fmt="o-",
        capsize=4,
    )

    ax.set_xlabel("SisyphusMJ0_Freq")
    ax.set_ylabel(
        r"$P(\mathrm{image\ 2\ occupied}\mid"
        r"\mathrm{image\ 1\ occupied})$"
    )

    ax.set_ylim(-0.05, 1.05)

    ax.set_title(
        f"mJ = 0 loss spectroscopy - {dataset_label}"
    )

    ax.grid(alpha=0.25)

    fig.tight_layout()


    # ---------------------------------------------------------
    # Useful terminal output
    # ---------------------------------------------------------

    # print("\nMJ0 CONDITIONAL SURVIVAL:")

    # print(
    #     grouped.to_string(
    #         index=False,
    #         formatters={
    #             "frequency": "{:.6f}".format,
    #             "survival": "{:.4f}".format,
    #             "sem": "{:.4f}".format,
    #         },
    #     )
    # )

    return fig


def plot_mj0_4x4_survival(df, analyser, dataset_label):
    """
    MJ0 spectroscopy after rearrangement.

    Conditional survival: Image 2 -> Image 3.
    Uses only the 16 central 4x4 target tweezers.
    """

    mode = "MJ0_after_rearrangement"
    scan = "SisyphusMJ0_Freq"

    if mode not in df.columns or scan not in df.columns:
        print(f"Missing {mode} or {scan}.")
        return None, None

    mode_values = scalar_per_shot(df[mode], mode)
    enabled = np.isfinite(mode_values) & (mode_values != 0)

    if not enabled[-1]:
        close_lyse_figure_if_open(103)
        close_lyse_figure_if_open(104)
        return None, None

    frequencies = np.round(
        scalar_per_shot(df[scan], scan), 6
    )

    valid_shots = enabled & np.isfinite(frequencies)

    n_initial = np.zeros(len(df), dtype=int)
    n_survived = np.zeros(len(df), dtype=int)

    occupancy = []

    # ---------------------------------------------------------
    # Read image 2 and image 3 occupancy for the central 4x4
    # ---------------------------------------------------------

    for roi_zero_based in TARGET_ROIS_4X4:

        roi = roi_zero_based + 1

        col2 = f"tw{roi}_occupied_2nd"
        col3 = f"tw{roi}_occupied_3rd"

        if col2 not in analyser.columns or col3 not in analyser.columns:
            print(f"Missing occupancy results: {col2} or {col3}")
            return None, None

        occ2 = scalar_per_shot(analyser[col2], col2)
        occ3 = scalar_per_shot(analyser[col3], col3)

        valid = (
            valid_shots
            & np.isfinite(occ2)
            & np.isfinite(occ3)
        )

        loaded = valid & (occ2 == 1)
        survived = loaded & (occ3 == 1)

        n_initial += loaded.astype(int)
        n_survived += survived.astype(int)

        occupancy.append((loaded, survived))

    valid = valid_shots & (n_initial > 0)

    if not np.any(valid):
        print("No valid 4x4 MJ0 survival measurements.")
        return None, None

    # ---------------------------------------------------------
    # Group repetitions at each MJ0 frequency
    # ---------------------------------------------------------

    grouped = (
        pd.DataFrame({
            "frequency": frequencies[valid],
            "n_initial": n_initial[valid],
            "n_survived": n_survived[valid],
        })
        .groupby("frequency", sort=True)
        .sum()
        .reset_index()
    )

    grouped["survival"] = (
        grouped["n_survived"] / grouped["n_initial"]
    )

    grouped["sem"] = np.sqrt(
        grouped["survival"]
        * (1 - grouped["survival"])
        / grouped["n_initial"]
    )

    # ---------------------------------------------------------
    # Overall conditional survival plot
    # ---------------------------------------------------------

    fig = plt.figure(103, figsize=(9, 6))
    fig.clear()

    ax = fig.add_subplot(111)

    ax.errorbar(
        grouped["frequency"],
        grouped["survival"],
        yerr=grouped["sem"],
        fmt="o-",
        capsize=4,
    )

    ax.set_xlabel("SisyphusMJ0_Freq (MHz)")
    ax.set_ylabel(
        "P(image 3 occupied | image 2 occupied)"
    )
    ax.set_ylim(-0.05, 1.05)
    ax.set_title(
        f"MJ0 after rearrangement - 4x4 - {dataset_label}"
    )
    ax.grid(alpha=0.25)

    fig.tight_layout()

    # ---------------------------------------------------------
    # Optional individual tweezer survival curves
    # ---------------------------------------------------------

    individual_fig = None

    if PLOT_SURVIVAL_PER_TWEEZER:

        individual_fig = plt.figure(104, figsize=(12, 7))
        individual_fig.clear()

        ax = individual_fig.add_subplot(111)

        colors = plt.cm.turbo(np.linspace(0, 1, 16))
        valley_array = np.full(16, np.nan)

        plotted = 0

        for tw in TWEEZERS_4X4_TO_PLOT:

            if not 1 <= tw <= 16:
                raise ValueError(
                    f"4x4 tweezer index must be 1-16: {tw}"
                )

            loaded, survived = occupancy[tw - 1]

            xs = np.unique(frequencies[valid_shots])

            initial_counts = np.array([
                np.count_nonzero(
                    loaded & (frequencies == x)
                )
                for x in xs
            ])

            survived_counts = np.array([
                np.count_nonzero(
                    survived & (frequencies == x)
                )
                for x in xs
            ])

            keep = initial_counts > 0

            xs = xs[keep]
            initial_counts = initial_counts[keep]
            survived_counts = survived_counts[keep]

            if len(xs) == 0:
                continue

            p = survived_counts / initial_counts

            sem = np.sqrt(
                p * (1 - p) / initial_counts
            )

            color = colors[tw - 1]

            ax.errorbar(
                xs,
                p,
                yerr=sem,
                fmt="o-",
                capsize=2,
                markersize=4,
                color=color,
                label=f"TW {tw}",
            )

            plotted += 1

            # Reuse the existing MJ0 Gaussian-loss fitter
            if FIT_MJ0_LOSS_GAUSSIAN:

                result = fit_mj0_loss_gaussian(
                    ax=ax,
                    frequencies=xs,
                    n_initial=initial_counts,
                    n_survived=survived_counts,
                    tweezer=tw,
                    color=color,
                )

                if result is not None:
                    valley_array[tw - 1] = result[0][2]

        if plotted:

            ax.set_xlabel("SisyphusMJ0_Freq (MHz)")
            ax.set_ylabel(
                "P(image 3 occupied | image 2 occupied)"
            )
            ax.set_ylim(-0.05, 1.05)
            ax.set_title(
                f"4x4 MJ0 survival per tweezer - {dataset_label}"
            )
            ax.grid(alpha=0.25)

            ax.legend(
                loc="upper center",
                bbox_to_anchor=(0.5, -0.12),
                ncol=8,
                fontsize=8,
                frameon=False,
            )

            individual_fig.tight_layout()
            individual_fig.subplots_adjust(bottom=0.20)

            if FIT_MJ0_LOSS_GAUSSIAN:
                print(
                    "MJ0_4x4_valley_array =",
                    repr(valley_array.tolist())
                )

        else:
            close_lyse_figure_if_open(individual_fig)
            individual_fig = None

    return fig, individual_fig

def plot_individual_survival_vs_scan(df, analyser, dataset_label):
    if len(PLOT_AXES) != 1:
        print("Individual survival requires a 1D scan.")
        return None

    parameter = SCAN_NAMES[PLOT_AXES[0]]
    unit = SCAN_UNITS[PLOT_AXES[0]]

    if "second_shot" not in df.columns:
        print("Missing global: second_shot")
        return None

    x = np.round(scalar_per_shot(df[parameter], parameter), 6)
    valid = np.isfinite(x)
    valid &= scalar_per_shot(df["second_shot"], "second_shot") != 0

    # Use the same fixed scan dimensions as the pooled plot.
    for name in SCAN_NAMES:
        if name == parameter:
            continue
        value = choose_fixed_value(df, name)
        values = scalar_per_shot(df[name], name)
        valid &= np.isfinite(values)
        valid &= np.isclose(values, value, rtol=1e-7, atol=1e-9)

    fig = plt.figure(105, figsize=(12, 8))
    fig.clear()
    ax = fig.add_subplot(111)
    colors = plt.cm.tab20(np.linspace(0, 1, len(TWEEZERS_TO_PLOT)))
    plotted = 0

    for color, tw in zip(colors, TWEEZERS_TO_PLOT):
        col1 = f"tw{tw}_occupied"
        col2 = f"tw{tw}_occupied_2nd"

        if col1 not in analyser.columns or col2 not in analyser.columns:
            print(f"Missing occupancy data for TW {tw}")
            continue

        occ1 = scalar_per_shot(analyser[col1], col1)
        occ2 = scalar_per_shot(analyser[col2], col2)

        loaded = (
            valid
            & np.isfinite(occ1)
            & np.isfinite(occ2)
            & (occ1 == 1)
        )
        if not np.any(loaded):
            continue

        grouped = (
            pd.DataFrame({
                "x": x[loaded],
                "survived": (occ2[loaded] == 1).astype(int),
            })
            .groupby("x", sort=True)["survived"]
            .agg(["sum", "count"])
        )

        probability = grouped["sum"] / grouped["count"]
        sem = np.sqrt(
            probability * (1 - probability) / grouped["count"]
        )

        ax.errorbar(
            grouped.index, probability, yerr=sem,
            fmt="o-", capsize=2, markersize=3,
            color=color, label=f"TW {tw}",
        )
        plotted += 1

    if not plotted:
        close_lyse_figure_if_open(fig)
        return None

    ax.set_xlabel(f"{parameter} ({unit})")
    ax.set_ylabel("Conditional survival probability")
    ax.set_title(f"Individual survival Image 1 → 2 — {dataset_label}")
    ax.set_ylim(-0.05, 1.05)
    ax.grid(alpha=0.25)
    ax.legend(title="Tweezer", ncol=3, fontsize=8)
    fig.tight_layout()
    return fig
def plot_4x4_fluorescence(results, dataset_label):

    parameter = "SisyphusImg_Frq_2"


    def gaussian(x, baseline, amplitude, center, sigma_left, sigma_right):
        sigma = np.where(x < center, sigma_left, sigma_right)

        return baseline + amplitude * np.exp(
            -0.5 * ((x - center) / sigma) ** 2
        )

    if parameter not in results.columns:
        print(f"Missing scan parameter: {parameter}")
        return None

    if any(tw < 1 or tw > 16 for tw in TWEEZERS_4X4_TO_PLOT):
        raise ValueError("4x4 tweezer numbers must be 1-16.")

    # Only use Image 2
    data = results[
        results["shot"] == "second"
    ].copy()

    # Select the same N-D slice as the cooling scan
    fixed_dimensions = {
        name: choose_fixed_value(results, name)
        for name in SCAN_NAMES
        if name != parameter
    }

    for name, value in fixed_dimensions.items():
        data = data[
            np.isclose(data[name], value)
        ]

    data = data.sort_values(parameter)

    fig, ax = plt.subplots(
        figsize=(12, 7),
        constrained_layout=True
    )

    colors = plt.cm.turbo(np.linspace(0, 1, 16))

    # One entry per 4x4 tweezer, row-major
    peak_array = np.full(16, np.nan)
    peak_errors = np.full(16, np.nan)

    for tw in range(1, 17):

        roi = TARGET_ROIS_4X4[tw - 1] +1

        x = data[parameter].to_numpy(dtype=float)
        y = data[f"tw{roi}_mean"].to_numpy(dtype=float)
        yerr = data[f"tw{roi}_sem"].to_numpy(dtype=float)

        valid = np.isfinite(x) & np.isfinite(y)
        x = x[valid]
        y = y[valid]
        yerr = yerr[valid]

        if x.size < 5 or np.unique(x).size < 5:
            print(f"TW {tw}: insufficient points for Gaussian fit")
            continue

        color = colors[tw - 1]
        show = tw in TWEEZERS_4X4_TO_PLOT


        if show:
            ax.errorbar(
                x, y,
                yerr=np.where(
                    np.isfinite(yerr) & (yerr >= 0),
                    yerr, 0
                ),
                fmt="o-",           # Points connected by solid lines
                color=color,
                capsize=3,
                markersize=5,
                linewidth=1.2,
                alpha=0.8,
                label=f"TW {tw} (ROI {roi})"
            )


        if not FIT_4X4_GAUSSIAN:
            continue

        # Initial parameter estimates
        baseline_guess = float(np.min(y))
        amplitude_guess = float(np.max(y) - baseline_guess)
        center_guess = float(x[np.argmax(y)])
        span = float(np.ptp(x))

        if amplitude_guess <= 0 or span <= 0:
            print(f"TW {tw}: no identifiable fluorescence peak")
            continue

        p0 = [
            baseline_guess,
            amplitude_guess,
            center_guess,
            span / 6,
            span / 6
        ]

        use_weights = np.all(
            np.isfinite(yerr) & (yerr > 0)
        )

        fit_kwargs = {}

        if use_weights:
            fit_kwargs["sigma"] = yerr
            fit_kwargs["absolute_sigma"] = True

        try:
            popt, pcov = curve_fit(
                gaussian,
                x,
                y,
                p0=p0,
                bounds=(
                    [-np.inf, 0, np.min(x), span * 1e-4, span * 1e-4],
                    [np.inf, np.inf, np.max(x), span * 5, span * 5]
                ),
                maxfev=30000,
                **fit_kwargs
            )

            baseline, amplitude, center, sigma_left, sigma_right = popt

            center_error = np.sqrt(
                max(float(pcov[2, 2]), 0)
            )

            peak_array[tw - 1] = center
            peak_errors[tw - 1] = center_error

            if show:
                x_fit = np.linspace(np.min(x), np.max(x), 500)

                ax.plot(
                    x_fit,
                    gaussian(x_fit, *popt),
                    "--",
                    color=color,
                    linewidth=2
                )

                ax.axvline(
                    center,
                    color=color,
                    alpha=0.2,
                    linewidth=1
                )

            # print(
            #     f"TW {tw:2d} | ROI {roi:2d} | "
            #     f"Peak = {center:.6f} +/- {center_error:.6f} MHz | "
            #     f"Left width = {sigma_left:.4f} MHz | "
            #     f"Right width = {sigma_right:.4f} MHz"
            # )

        except (RuntimeError, ValueError) as error:
            print(f"TW {tw}: Gaussian fit failed: {error}")


    # =========================================================
    # PRINT ARRAYS IN 4x4 ORDER
    # =========================================================

    def numpy_array_string(values):
        return "np.array([" + ", ".join(
            f"{v:.8f}" if np.isfinite(v) else "np.nan"
            for v in values
        ) + "])"

    print("\n===== 4x4 COOLING PEAK FREQUENCIES =====")

    print("peak_array = " + numpy_array_string(peak_array))
    #print("peak_errors = " + numpy_array_string(peak_errors))

    print("\n4x4 peak frequency grid (MHz):")
    print(
        np.array2string(
            peak_array.reshape(4, 4),
            precision=6,
            suppress_small=True
        )
    )

    print("=======================================\n")

    ax.set_xlabel("SisyphusImg_Frq_2 (MHz)")
    ax.set_ylabel("Mean fluorescence ROI integral")
    ax.set_title(
        f"4x4 Gaussian cooling fits - Image 2 - {dataset_label}"
    )
    ax.grid(alpha=0.25)
    ax.legend(title="4x4 tweezer", ncol=2, fontsize=9)

    return fig


def fit_mj0_loss_gaussian(
    ax, frequencies, n_initial, n_survived,
    tweezer, color, x_min=None, x_max=None,
):
    def loss_gaussian(x, baseline, loss_fraction, x0, sigma):
        return baseline * (
            1 - loss_fraction * np.exp(-0.5 * ((x - x0) / sigma) ** 2)
        )

    x = np.asarray(frequencies, dtype=float)
    n = np.asarray(n_initial, dtype=float)
    survived = np.asarray(n_survived, dtype=float)

    mask = (
        np.isfinite(x)
        & np.isfinite(n)
        & np.isfinite(survived)
        & (n > 0)
        & (survived >= 0)
        & (survived <= n)
    )

    if x_min is not None:
        mask &= x >= x_min
    if x_max is not None:
        mask &= x <= x_max

    x, n, survived = x[mask], n[mask], survived[mask]

    if np.unique(x).size < 5:
        print(f"TW {tweezer}: not enough frequencies for Gaussian fit")
        return None

    y = survived / n

    if np.ptp(y) == 0:
        print(f"TW {tweezer}: survival is flat")
        return None

    # Positive fit uncertainties, including survival values of 0 and 1.
    p_regularized = (survived + 0.5) / (n + 1)
    yerr = np.sqrt(
        p_regularized * (1 - p_regularized) / (n + 2)
    )

    span = np.ptp(x)
    baseline_guess = np.clip(np.max(y), 1e-6, 1 - 1e-6)
    loss_guess = np.clip(
        1 - np.min(y) / baseline_guess, 1e-6, 1 - 1e-6
    )

    try:
        popt, pcov = curve_fit(
            loss_gaussian,
            x,
            y,
            p0=[
                baseline_guess,
                loss_guess,
                x[np.argmin(y)],
                span / 6,
            ],
            bounds=(
                [0, 0, np.min(x), span * 1e-6],
                [1, 1, np.max(x), np.inf],
            ),
            sigma=yerr,
            absolute_sigma=True,
            maxfev=20000,
        )
    except (RuntimeError, ValueError) as error:
        print(f"TW {tweezer}: Gaussian fit failed: {error}")
        return None

    baseline, loss_fraction, x0, sigma = popt
    dx0 = np.sqrt(max(pcov[2, 2], 0))

    p_min = baseline * (1 - loss_fraction)

    # Include covariance when calculating the minimum's uncertainty.
    gradient = np.array([1 - loss_fraction, -baseline, 0, 0])
    dp_min = (
        np.sqrt(max(float(gradient @ pcov @ gradient), 0))
        if np.all(np.isfinite(pcov))
        else np.nan
    )

    x_curve = np.linspace(np.min(x), np.max(x), 500)

    ax.plot(
        x_curve,
        loss_gaussian(x_curve, *popt),
        "--",
        color=color,
        linewidth=2,
    )
    ax.plot(
        x0, p_min,
        marker="v",
        linestyle="none",
        color=color,
        markersize=9,
    )
    #print(f"SIGMA {sigma}")
    # print(
    #     f"TW {tweezer}: loss minimum = {x0:.6f} ± {dx0:.6f} MHz; "
    #     f"P_min = {p_min:.4f} ± {dp_min:.4f}"
    # )

    return popt, pcov
def plot_mj0_survival_per_tweezer(
    df: pd.DataFrame,
    analyser: pd.DataFrame,
    dataset_label: str,
):
    """
    Plot conditional survival versus SisyphusMJ0_Freq
    separately for selected tweezers.

    For tweezer i:

        P_i =
            N(first occupied AND second occupied)
            / N(first occupied)

    Only tweezers listed in TWEEZERS_TO_PLOT are shown.
    """

    figure_name = "MJ0 survival per tweezer"

    # ---------------------------------------------------------
    # Check globals
    # ---------------------------------------------------------

    if "MJ0_Spectroscopy" not in df.columns:
        return None

    if "SisyphusMJ0_Freq" not in df.columns:
        return None

    mj0_raw = scalar_per_shot(
        df["MJ0_Spectroscopy"],
        "MJ0_Spectroscopy",
    )

    mj0_enabled = (
        np.isfinite(mj0_raw)
        & (mj0_raw != 0)
    )

    # Do not show a stale MJ0 plot if current shot has MJ0 off
    if not mj0_enabled[-1]:
        close_lyse_figure_if_open(102)
        return None

    frequencies = scalar_per_shot(
        df["SisyphusMJ0_Freq"],
        "SisyphusMJ0_Freq",
    )

    fig = plt.figure(
        102,
        figsize=(10, 6),
    )
    fig.clear()

    ax = fig.add_subplot(111)

    colors = plt.cm.turbo(
        np.linspace(0, 1, N_TWEEZERS)
    )

    # ---------------------------------------------------------
    # One survival curve per selected tweezer
    # ---------------------------------------------------------
    valley_array = np.full(N_TWEEZERS, np.nan)
    for tweezer in TWEEZERS_TO_PLOT:

        first_column = f"tw{tweezer}_occupied"
        second_column = f"tw{tweezer}_occupied_2nd"

        if first_column not in analyser.columns:
            print(
                f"Skipping TW {tweezer}: "
                f"missing {first_column}"
            )
            continue

        if second_column not in analyser.columns:
            print(
                f"Skipping TW {tweezer}: "
                f"missing {second_column}"
            )
            continue

        first_occ = scalar_per_shot(
            analyser[first_column],
            first_column,
        )

        second_occ = scalar_per_shot(
            analyser[second_column],
            second_column,
        )

        valid = (
            mj0_enabled
            & np.isfinite(frequencies)
            & np.isfinite(first_occ)
            & np.isfinite(second_occ)
        )

        unique_frequencies = np.sort(
            np.unique(frequencies[valid])
        )

        survival_values = []
        survival_errors = []
        initial_counts = []
        survived_counts = []
        for frequency in unique_frequencies:

            frequency_mask = (
                valid
                & np.isclose(
                    frequencies,
                    frequency,
                )
            )

            # Only repetitions where THIS tweezer
            # contained an atom in image 1
            initially_loaded = (
                frequency_mask
                & (first_occ == 1)
            )

            n_initial = np.count_nonzero(
                initially_loaded
            )

            survived = (
                initially_loaded
                & (second_occ == 1)
            )

            n_survived = np.count_nonzero(
                survived
            )
            initial_counts.append(n_initial)
            survived_counts.append(n_survived)
            if n_initial > 0:

                p_survival = (
                    n_survived / n_initial
                )

                sem = np.sqrt(
                    p_survival
                    * (1.0 - p_survival)
                    / n_initial
                )

            else:

                p_survival = np.nan
                sem = np.nan

            survival_values.append(
                p_survival
            )

            survival_errors.append(
                sem
            )

        color = colors[tweezer - 1]

        ax.errorbar(
            unique_frequencies,
            survival_values,
            yerr=survival_errors,
            fmt="o-",
            capsize=3,
            markersize=5,
            linewidth=1.2,
            color=color,
            label=f"TW {tweezer}",
        )

        if FIT_MJ0_LOSS_GAUSSIAN:
            fit_result = fit_mj0_loss_gaussian(
                ax=ax,
                frequencies=unique_frequencies,
                n_initial=initial_counts,
                n_survived=survived_counts,
                tweezer=tweezer,
                color=color,
            )

            if fit_result is not None:
                popt, pcov = fit_result

                valley_array[tweezer - 1] = popt[2]
                sigma_array[tweezer - 1] = abs(popt[3])
    values = ", ".join(
        repr(float(value)) if np.isfinite(value) else "np.nan"
        for value in valley_array
    )
    print(f"\nvalley_array = np.array([{values}])")

    if PLOT_SIGMA:
        sigma_fig = plot_sigma_heatmap(
            sigma_array,
            dataset_label=dataset_label,
        )

    # ---------------------------------------------------------
    # Figure formatting
    # ---------------------------------------------------------

    ax.set_xlabel(
        "SisyphusMJ0_Freq (MHz)"
    )

    ax.set_ylabel(
        "Conditional survival"
    )

    ax.set_ylim(
        -0.05,
        1.05,
    )

    ax.set_title(
        f"mJ = 0 loss spectroscopy - "
        f"{dataset_label}"
    )

    ax.grid(alpha=0.25)

    ax.legend(
        title="Tweezer",
        loc="upper center",
        bbox_to_anchor=(0.5, -0.12),
        ncol=9,
        fontsize=8,
        title_fontsize=9,
        markerscale=0.8,
        handlelength=1.5,
        columnspacing=0.8,
        handletextpad=0.4,
        frameon=False,
    )
    fig.tight_layout()

    return fig
def plot_sigma_heatmap(
    sigma_array,
    dataset_label="",
    plot_number=1,
):
    """
    Display sigma values for 36 tweezers in a 6x6 heatmap.
    Each cell is labeled with its tweezer number and sigma.
    """

    sigma_array = np.asarray(sigma_array, dtype=float)

    if sigma_array.size != 36:
        raise ValueError("Expected exactly 36 sigma values.")

    sigma_grid = sigma_array.reshape(6, 6)

    fig, ax = plt.subplots(figsize=(9, 7))

    sns.heatmap(
        sigma_grid,
        annot=True,
        fmt=".4f",
        cmap="viridis",
        linewidths=1,
        linecolor="white",
        mask=~np.isfinite(sigma_grid),
        cbar_kws={"label": "Fitted sigma"},
        ax=ax,
    )

    # Tweezer numbers: 1-6, 7-12, ..., 31-36
    ax.set_xticklabels(range(1, 7))
    ax.set_yticklabels(
        [f"{i*6 + 1}-{i*6 + 6}" for i in range(6)],
        rotation=0,
    )

    ax.set_xlabel("Column within tweezer array")
    ax.set_ylabel("Tweezer row")

    ax.set_title(
        f"Gaussian fit sigma - {dataset_label}\n"
        f"Heatmap {plot_number}"
    )

    fig.tight_layout()

    return fig
def plot_survival_per_tweezer(
    df,
    analyser,
    dataset_label,
    mode_flag,
    scan_name,
    x_label,
    figure_name,
    x_scale=1.0,
):
    """
    Plot conditional survival for selected individual tweezers.

    MJ1: Image 2 -> Image 3 vs SisyphusMJ1_Freq
    R&R: Image 2 -> Image 3 vs release_time

    Only shots where the selected experiment is enabled are used.
    """

    if mode_flag not in df.columns or scan_name not in df.columns:
        print(f"Skipping {figure_name}: missing experiment globals.")
        return None

    # ---------------------------------------------------------
    # Select shots belonging to this experiment.
    # ---------------------------------------------------------

    mode_values = scalar_per_shot(df[mode_flag], mode_flag)

    enabled = (
        np.isfinite(mode_values)
        & (mode_values != 0)
    )

    if not enabled[-1]:
        close_lyse_figure_if_open(107)
        return None

    x_values = (
        scalar_per_shot(df[scan_name], scan_name)
        * x_scale
    )

    # Group identical scan values, suppressing tiny float differences.
    x_values = np.round(x_values, 6)

    fig = plt.figure(107, figsize=(10, 6))
    fig.clear()

    ax = fig.add_subplot(111)

    colors = plt.cm.turbo(
        np.linspace(0, 1, N_TWEEZERS)
    )

    plotted = 0

    # ---------------------------------------------------------
    # Plot one conditional-survival curve per selected tweezer.
    # ---------------------------------------------------------

    for tweezer in TWEEZERS_TO_PLOT:

        if not 1 <= tweezer <= N_TWEEZERS:
            raise ValueError(
                f"Invalid tweezer index: {tweezer}"
            )

        initial_column = f"tw{tweezer}_occupied_2nd"
        final_column = f"tw{tweezer}_occupied_3rd"

        if (
            initial_column not in analyser.columns
            or final_column not in analyser.columns
        ):
            print(
                f"Skipping TW {tweezer}: "
                "missing occupancy results."
            )
            continue

        initial_occ = scalar_per_shot(
            analyser[initial_column],
            initial_column,
        )

        final_occ = scalar_per_shot(
            analyser[final_column],
            final_column,
        )

        valid = (
            enabled
            & np.isfinite(x_values)
            & np.isfinite(initial_occ)
            & np.isfinite(final_occ)
        )

        if not np.any(valid):
            continue

        unique_x = np.sort(np.unique(x_values[valid]))

        survival_values = []
        survival_errors = []

        # -----------------------------------------------------
        # Calculate conditional survival at each scan value.
        # -----------------------------------------------------

        for x in unique_x:

            frequency_mask = valid & (x_values == x)

            # Only count shots where THIS tweezer was occupied
            # before MJ1 spectroscopy or release-and-recapture.
            initially_loaded = (
                frequency_mask
                & (initial_occ == 1)
            )

            n_initial = np.count_nonzero(initially_loaded)

            survived = (
                initially_loaded
                & (final_occ == 1)
            )

            n_survived = np.count_nonzero(survived)

            if n_initial > 0:

                p_survival = n_survived / n_initial

                sem = np.sqrt(
                    p_survival
                    * (1.0 - p_survival)
                    / n_initial
                )

            else:

                p_survival = np.nan
                sem = np.nan

            survival_values.append(p_survival)
            survival_errors.append(sem)

        # Don't draw an empty curve.
        if not np.any(np.isfinite(survival_values)):
            continue

        color = colors[tweezer - 1]

        ax.errorbar(
            unique_x,
            survival_values,
            yerr=survival_errors,
            fmt="o-",
            capsize=3,
            markersize=5,
            linewidth=1.2,
            color=color,
            label=f"TW {tweezer}",
        )

        plotted += 1

    if plotted == 0:
        close_lyse_figure_if_open(fig)
        print(f"No valid individual-tweezer data for {figure_name}.")
        return None

    # ---------------------------------------------------------
    # Figure formatting
    # ---------------------------------------------------------

    ax.set_xlabel(x_label)

    ax.set_ylabel(
        r"$P(\mathrm{image\ 3\ occupied}\mid"
        r"\mathrm{image\ 2\ occupied})$"
    )

    ax.set_ylim(-0.05, 1.05)

    ax.set_title(
        f"{figure_name} - {dataset_label}"
    )

    ax.grid(alpha=0.25)

    ax.legend(
        title="Tweezer",
        ncol=2,
    )

    fig.tight_layout()

    return fig
def validate_scan_configuration(df: pd.DataFrame):
    """Check scan-parameter and plot configuration before running."""
    if not SCAN_NAMES:
        raise ValueError("SCAN_NAMES cannot be empty.")

    if len(SCAN_NAMES) != len(SCAN_UNITS):
        raise ValueError(
            "SCAN_NAMES and SCAN_UNITS must have the same number of entries."
        )

    duplicates = sorted(
        name
        for name in set(SCAN_NAMES)
        if SCAN_NAMES.count(name) > 1
    )

    if duplicates:
        raise ValueError(
            f"Duplicate names in SCAN_NAMES: {', '.join(duplicates)}"
        )

    missing = [
        name
        for name in SCAN_NAMES
        if name not in df.columns
    ]

    if missing:
        raise KeyError(
            "The following scan globals are not present in Lyse data: "
            + ", ".join(missing)
        )

    # PLOT_AXES may select either one plotted parameter or two:
    if len(PLOT_AXES) not in (1, 2):
        raise ValueError(
            "PLOT_AXES must contain either one index, e.g. (0,), "
            "or two indices, e.g. (0, 1)."
        )

    if len(set(PLOT_AXES)) != len(PLOT_AXES):
        raise ValueError("PLOT_AXES cannot contain duplicate indices.")

    if any(index < 0 or index >= len(SCAN_NAMES) for index in PLOT_AXES):
        raise ValueError(
            "PLOT_AXES contains an index outside SCAN_NAMES."
        )

    unknown_fixed = set(FIXED_VALUES) - set(SCAN_NAMES)

    if unknown_fixed:
        raise KeyError(
            "FIXED_VALUES contains unknown scan names: "
            + ", ".join(sorted(unknown_fixed))
        )

def load_roi_integrals(analyser: pd.DataFrame, suffix: str = "") -> np.ndarray:
    """
    Return ROI integrals as an array of shape:

        (number_of_tweezers, number_of_shots)
    """
    columns = [
        f"tw{i}_integral{suffix}"
        for i in range(1, N_TWEEZERS + 1)
    ]

    missing = [column for column in columns if column not in analyser.columns]
    if missing:
        raise KeyError(
            f"Missing ROI-integral columns for suffix '{suffix}': "
            + ", ".join(missing)
        )

    values = analyser.loc[:, columns].to_numpy(dtype=float).T

    if values.shape[0] != N_TWEEZERS:
        raise RuntimeError("Unexpected number of loaded tweezer ROIs.")

    return values


def load_roi_occupancies(analyser: pd.DataFrame, suffix: str = "") -> np.ndarray:
    """Load the existing thresholded per-tweezer occupancy (0 or 1).

    Shape: (N_TWEEZERS, number_of_shots); 0 = empty, 1 = occupied.
    Same threshold decisions as FluoAnalyser_tweez.py, without reading images.
    """
    columns = [f"tw{i}_occupied{suffix}" for i in range(1, N_TWEEZERS + 1)]
    missing = [name for name in columns if name not in analyser.columns]
    if missing:
        raise KeyError(f"Missing occupancy results for image '{suffix}': {missing[:5]}")
    occupancy = analyser.loc[:, columns].to_numpy(dtype=float).T
    finite = occupancy[np.isfinite(occupancy)]
    if np.any((finite != 0) & (finite != 1)):
        raise ValueError("Occupancy results must be binary (0 or 1).")
    return occupancy


def make_dataset_label(paths: pd.Series) -> str:
    """List exact dataset numbers, grouped by experimental date."""
    filenames = paths.astype(str).map(lambda p: Path(p).name)

    labels = pd.DataFrame({
        "date": filenames.str[:10],
        "dataset": filenames.str.extract(r"_(\d{4})_")[0],
    }).dropna()

    if labels.empty:
        return "loaded dataset"

    labels["dataset"] = labels["dataset"].astype(int)

    parts = []
    for date, group in labels.groupby("date", sort=True):
        numbers = sorted(group["dataset"].unique())
        prefix = "dataset" if len(numbers) == 1 else "datasets"
        number_text = ", ".join(f"{number:04d}" for number in numbers)
        parts.append(f"{date} - {prefix} {number_text}")

    return "; ".join(parts)


def make_short_save_label(paths: pd.Series) -> str:
    """A short, collision-resistant stem for Windows plot/CSV filenames.

    Display titles can still use the detailed make_dataset_label(paths).
    Filename examples: 2026-11-22_ds0063-0103_n29_a82f64d0
    The short digest distinguishes different sets with identical endpoints.
    """
    import hashlib

    import ntpath
    filenames = [ntpath.basename(str(p)) for p in paths]
    date = filenames[0][:10] if filenames else "unknown-date"
    dataset_numbers = []
    import re
    for filename in filenames:
        match = re.search(r"_(\d{4})_", filename)
        if match:
            dataset_numbers.append(int(match.group(1)))

    unique_numbers = sorted(set(dataset_numbers))
    if unique_numbers:
        if len(unique_numbers) == 1:
            range_part = f"ds{unique_numbers[0]:04d}"
        else:
            range_part = f"ds{unique_numbers[0]:04d}-{unique_numbers[-1]:04d}"
    else:
        range_part = "loaded"

    # Order-independent digest of the actual included shot paths.
    digest_input = "\n".join(sorted(str(p) for p in paths))
    digest = hashlib.sha1(digest_input.encode("utf-8")).hexdigest()[:8]
    return f"{date}_{range_part}_n{len(paths)}_{digest}"


def output_directory(paths: pd.Series) -> Path:
    """
    Keep the original convention:
    save one directory above the run-file directory.
    """
    return Path(paths.iloc[-1]).parent.parent


def aggregate_nd_scan(
    scan_values: list[np.ndarray],
    roi_integrals: np.ndarray,
    shot_name: str,
    roi_occupancies: np.ndarray | None = None,
) -> pd.DataFrame:
    """
    Aggregate all loaded shots by their full N-dimensional scan coordinate.

    For each coordinate:
    1. average repeated experimental shots for each tweezer;
    2. calculate the mean across the 36 tweezers;
    3. calculate SEM across the 36 tweezer means.
    """
    n_shots = roi_integrals.shape[1]
    if roi_occupancies is not None and roi_occupancies.shape != (N_TWEEZERS, n_shots):
        raise ValueError(
            f"Expected occupancy shape {(N_TWEEZERS, n_shots)}, "
            f"got {roi_occupancies.shape}"
        )

    if any(values.size != n_shots for values in scan_values):
        raise ValueError("Each scan parameter must have one value per shot.")

    bins = defaultdict(list)

    for shot_index in range(n_shots):
        coordinate = tuple(
            values[shot_index]
            for values in scan_values
        )
        bins[coordinate].append(shot_index)

    rows = []

    for coordinate in sorted(bins):
        shot_indices = bins[coordinate]

        # Shape: (N_TWEEZERS, repetitions at this N-D coordinate)
        samples = roi_integrals[:, shot_indices]

        # One mean value per tweezer at this coordinate:
        tweezer_means = np.nanmean(samples, axis=1)

        n_valid = np.sum(np.isfinite(samples), axis=1)

        tweezer_sems = np.full(N_TWEEZERS, np.nan)

        valid = n_valid > 1

        tweezer_sems[valid] = (
            np.nanstd(samples[valid], axis=1, ddof=1)
            / np.sqrt(n_valid[valid])
        )


        n_valid_tweezers = np.sum(np.isfinite(tweezer_means))
        mean_value = np.nanmean(tweezer_means)

        if n_valid_tweezers > 1:
            sem_value = (
                np.nanstd(tweezer_means, ddof=1)
                / np.sqrt(n_valid_tweezers)
            )
        else:
            sem_value = np.nan

        row = {
            "shot": shot_name,
            "mean_roi_integral": mean_value,
            "sem_roi_integral": sem_value,
            "n_tweezers": n_valid_tweezers,
            "n_repetitions": len(shot_indices),
        }

        if roi_occupancies is not None:
            # Each column is a single shot's binary occupation vector.
            # Repetitions at the same scan coordinate are averaged.
            # Only complete 100-ROI measurements are included.
            occupied = roi_occupancies[:, shot_indices]
            complete = np.all(np.isfinite(occupied), axis=0)
            if np.any(complete):
                occupied_per_shot = np.sum(occupied[:, complete] == 1, axis=0)
                row["mean_occupied_count"] = float(np.mean(occupied_per_shot))
                row["occupancy_fraction"] = float(
                    np.mean(occupied_per_shot) / N_TWEEZERS
                )
            else:
                row["mean_occupied_count"] = np.nan
                row["occupancy_fraction"] = np.nan

        for i, (mean, sem) in enumerate(
            zip(tweezer_means, tweezer_sems),
            start=1,
        ):
            row[f"tw{i}_mean"] = mean
            row[f"tw{i}_sem"] = sem


        for name, value in zip(SCAN_NAMES, coordinate):
            row[name] = value

        rows.append(row)

    return pd.DataFrame(rows)


def choose_fixed_value(results, parameter_name):
    available = np.sort(
        results[parameter_name].dropna().unique()
    )
    available = available[np.isfinite(available)]

    if available.size == 0:
        raise ValueError(
            f"No valid values found for {parameter_name}."
        )

    if parameter_name in FIXED_VALUES:
        requested = FIXED_VALUES[parameter_name]
        return available[
            np.argmin(np.abs(available - requested))
        ]

    return available[len(available) // 2]

def plot_1d(results: pd.DataFrame, dataset_label: str):
    """Plot both fluorescence shots for a one-parameter scan."""
    parameter = SCAN_NAMES[0]
    unit = SCAN_UNITS[0]

    fig, ax = plt.subplots(figsize=(10, 6), constrained_layout=True)

    for shot, color, marker in (
        ("first", "black", "o"),
        ("second", "tab:blue", "s"),
    ):
        data = results[results["shot"] == shot].sort_values(parameter)

        ax.errorbar(
            data[parameter],
            data["mean_roi_integral"],
            yerr=data["sem_roi_integral"],
            fmt=f"{marker}--",
            color=color,
            capsize=4,
            label=shot.capitalize() + " shot",
        )

    ax.set_title(f"Tweezer ROI integral - {dataset_label}")
    ax.set_xlabel(f"{parameter} ({unit})")
    ax.set_ylabel("Mean ROI integral")
    ax.grid(alpha=0.25)
    ax.legend()

    return fig


def plot_2d_heatmap(
    results: pd.DataFrame,
    shot_name: str,
    x_parameter: str,
    y_parameter: str,
    fixed_dimensions: dict[str, float],
    dataset_label: str,
):
    """Create one heatmap, optionally at a fixed slice of higher dimensions."""
    data = results[results["shot"] == shot_name].copy()

    for parameter, value in fixed_dimensions.items():
        data = data[np.isclose(data[parameter], value)]

    heatmap = data.pivot_table(
        index=y_parameter,
        columns=x_parameter,
        values="mean_roi_integral",
        aggfunc="mean",
    )

    heatmap = heatmap.sort_index().sort_index(axis=1)

    fig, ax = plt.subplots(figsize=(10, 7), constrained_layout=True)

    sns.heatmap(
        heatmap,
        cmap="viridis",
        annot=True,
        fmt=".1f",
        linewidths=0.4,
        ax=ax,
    )

    # Force one tick per heatmap value and format to 2 decimal places
    ax.set_xticks(np.arange(len(heatmap.columns)) + 0.5)
    ax.set_xticklabels([f"{x:.2f}" for x in heatmap.columns])

    ax.set_yticks(np.arange(len(heatmap.index)) + 0.5)
    ax.set_yticklabels([f"{y:.2f}" for y in heatmap.index])

    x_unit = SCAN_UNITS[SCAN_NAMES.index(x_parameter)]
    y_unit = SCAN_UNITS[SCAN_NAMES.index(y_parameter)]

    slice_text = ", ".join(
        f"{name}={value:g}"
        for name, value in fixed_dimensions.items()
    )

    title = f"Tweezer ROI integral - {shot_name} shot ({dataset_label})"
    if slice_text:
        title += f"\n{slice_text}"

    ax.set_title(title)
    ax.set_xlabel(f"{x_parameter} ({x_unit})")
    ax.set_ylabel(f"{y_parameter} ({y_unit})")

    return fig


def plot_2d_occupancy_heatmap(
    results: pd.DataFrame,
    shot_name: str,
    x_parameter: str,
    y_parameter: str,
    fixed_dimensions: dict[str, float],
    dataset_label: str,
):
    """Plot mean number of occupied sites / N_TWEEZERS on the same scan grid."""
    data = results[results["shot"] == shot_name].copy()
    for parameter, value in fixed_dimensions.items():
        data = data[np.isclose(data[parameter], value)]
    if data.empty or not data["occupancy_fraction"].notna().any():
        return None

    heatmap = data.pivot_table(
        index=y_parameter,
        columns=x_parameter,
        values="occupancy_fraction",
        aggfunc="mean",
    ).sort_index().sort_index(axis=1)
    if heatmap.empty:
        return None

    fig, ax = plt.subplots(figsize=(10, 7), constrained_layout=True)
    sns.heatmap(
        heatmap,
        cmap="viridis",
        vmin=0.0,
        vmax=1.0,
        annot=True,
        fmt=".2f",
        linewidths=0.4,
        mask=heatmap.isna(),
        cbar_kws={"label": f"Occupied fraction (N/{N_TWEEZERS})"},
        ax=ax,
    )
    ax.set_xticks(np.arange(len(heatmap.columns)) + 0.5)
    ax.set_xticklabels([f"{x:.2f}" for x in heatmap.columns])
    ax.set_yticks(np.arange(len(heatmap.index)) + 0.5)
    ax.set_yticklabels([f"{y:.2f}" for y in heatmap.index])

    x_unit = SCAN_UNITS[SCAN_NAMES.index(x_parameter)]
    y_unit = SCAN_UNITS[SCAN_NAMES.index(y_parameter)]
    ax.set_xlabel(f"{x_parameter} ({x_unit})")
    ax.set_ylabel(f"{y_parameter} ({y_unit})")

    slice_text = ", ".join(
        f"{name}={value:g}" for name, value in fixed_dimensions.items()
    )
    title = f"Occupied tweezers / {N_TWEEZERS} - {shot_name} image ({dataset_label})"
    if slice_text:
        title += f"\n{slice_text}"
    ax.set_title(title)
    return fig


def plot_nd(
    results: pd.DataFrame,
    dataset_label: str,
) -> list[tuple[str, plt.Figure]]:
    """
    Plot either:

    PLOT_AXES = (i,)      -> 1D error-bar plot versus SCAN_NAMES[i]
    PLOT_AXES = (i, j)    -> 2D heatmap with all other parameters fixed

    Any number of scan parameters in SCAN_NAMES is supported.
    """
    n_plot_axes = len(PLOT_AXES)

    if n_plot_axes not in (1, 2):
        raise ValueError(
            "PLOT_AXES must contain either one index, e.g. (0,), "
            "or two indices, e.g. (0, 1)."
        )

    if len(set(PLOT_AXES)) != n_plot_axes:
        raise ValueError("PLOT_AXES cannot contain the same index twice.")

    if any(index < 0 or index >= len(SCAN_NAMES) for index in PLOT_AXES):
        raise ValueError(
            "An index in PLOT_AXES is outside SCAN_NAMES."
        )

    # =====================================================================
    # 1D plot
    # =====================================================================
    if n_plot_axes == 1:
        parameter = SCAN_NAMES[PLOT_AXES[0]]
        unit = SCAN_UNITS[PLOT_AXES[0]]

        # Fix every other scan parameter to the chosen/default value:
        fixed_dimensions = {
            name: choose_fixed_value(results, name)
            for name in SCAN_NAMES
            if name != parameter
        }

        fig, ax = plt.subplots(
            figsize=(10, 6),
            constrained_layout=True,
        )

        for shot_name, color, marker in (
            ("first", "black", "o"),
            ("second", "tab:blue", "s"),
             ("third", "tab:red", "^"),
        ):
            data = results[
                results["shot"] == shot_name
            ].copy()

            # Select the desired N-D slice:
            for name, value in fixed_dimensions.items():
                data = data[
                    np.isclose(data[name], value)
                ]

            data = data.sort_values(parameter)

            ax.errorbar(
                data[parameter],
                data["mean_roi_integral"],
                yerr=data["sem_roi_integral"],
                fmt=f"{marker}--",
                color=color,
                ecolor=color,
                capsize=4,
                label=f"{shot_name.capitalize()} image",
            )

        fixed_text = ", ".join(
            f"{name}={value:g}"
            for name, value in fixed_dimensions.items()
        )

        title = f"Tweezer ROI integral - {dataset_label}"
        if fixed_text:
            title += f"\n{fixed_text}"

        ax.set_title(title)
        ax.set_xlabel(f"{parameter} ({unit})")
        ax.set_ylabel("Mean ROI integral")
        ax.grid(alpha=0.25)
        ax.legend()

        return [("1D_scan", fig)]

    # =====================================================================
    # 2D plot
    # =====================================================================
    x_parameter = SCAN_NAMES[PLOT_AXES[0]]
    y_parameter = SCAN_NAMES[PLOT_AXES[1]]

    fixed_dimensions = {
        name: choose_fixed_value(results, name)
        for name in SCAN_NAMES
        if name not in (x_parameter, y_parameter)
    }

    figures = []

    for shot_name in ("first", "second","third"):
        figure = plot_2d_heatmap(
            results=results,
            shot_name=shot_name,
            x_parameter=x_parameter,
            y_parameter=y_parameter,
            fixed_dimensions=fixed_dimensions,
            dataset_label=dataset_label,
        )

        figures.append((f"{shot_name}_heatmap", figure))

        if PLOT_OCCUPANCY_2D:
            occupancy_figure = plot_2d_occupancy_heatmap(
                results=results,
                shot_name=shot_name,
                x_parameter=x_parameter,
                y_parameter=y_parameter,
                fixed_dimensions=fixed_dimensions,
                dataset_label=dataset_label,
            )
            if occupancy_figure is not None:
                figures.append((f"{shot_name}_occupancy_heatmap", occupancy_figure))

    return figures

def plot_individual_tweezers(results, dataset_label):
    parameter = SCAN_NAMES[PLOT_AXES[0]]
    unit = SCAN_UNITS[PLOT_AXES[0]]

    fig, axes = plt.subplots(
        np.sqrt(N_TWEEZERS), np.sqrt(N_TWEEZERS),
        figsize=(18, 16),
        constrained_layout=True,
    )

    axes = axes.flatten()

    for tweezer in range(1, N_TWEEZERS + 1):
        ax = axes[tweezer - 1]

        for shot_name, color, marker in (
            ("first", "black", "o"),
            ("second", "tab:blue", "s"),
            ("third", "tab:red", "^"),
        ):
            data = results[
                results["shot"] == shot_name
            ].copy()

            data = data.sort_values(parameter)

            ax.plot(
                data[parameter],
                data[f"tw{tweezer}_mean"],
                f"{marker}--",
                color=color,
                markersize=3,
                label=shot_name.capitalize(),
            )

        ax.set_title(f"TW {tweezer}", fontsize=10)
        ax.grid(alpha=0.25)

    fig.suptitle(
        f"Individual tweezer ROI - {dataset_label}",
        fontsize=16,
    )

    # Una sola legenda per tutta la figura
    handles, labels = axes[0].get_legend_handles_labels()
    fig.legend(
        handles,
        labels,
        loc="upper right",
    )

    return [("individual_tweezers", fig)]
def plot_survival_scan(
    df,
    analyser,
    dataset_label,
    mode_flag,
    scan_name,
    x_label,
    figure_name,
    x_scale=1.0,
):
    """
    Plot conditional survival over all tweezers and repetitions.

    MJ1: Image 2 -> Image 3 vs SisyphusMJ1_Freq
    R&R: Image 2 -> Image 3 vs release_time
    """

    required_globals = [mode_flag, scan_name]
    required_results = [
        "recapture_n_initial",
        "recapture_n_survived",
    ]

    missing = (
        [name for name in required_globals if name not in df.columns]
        + [name for name in required_results if name not in analyser.columns]
    )

    if missing:
        print(f"Skipping {figure_name}. Missing: {missing}")
        return None

    # Only use shots where this experiment was enabled.
    mode_values = scalar_per_shot(df[mode_flag], mode_flag)
    enabled = np.isfinite(mode_values) & (mode_values != 0)

    if not enabled[-1]:
        close_lyse_figure_if_open(110)
        return None

    x_values = (
        scalar_per_shot(df[scan_name], scan_name) * x_scale
    )

    n_initial = scalar_per_shot(
        analyser["recapture_n_initial"],
        "recapture_n_initial",
    )

    n_survived = scalar_per_shot(
        analyser["recapture_n_survived"],
        "recapture_n_survived",
    )

    valid = (
        enabled
        & np.isfinite(x_values)
        & np.isfinite(n_initial)
        & np.isfinite(n_survived)
        & (n_initial > 0)
        & (n_survived >= 0)
        & (n_survived <= n_initial)
    )

    if not np.any(valid):
        print(f"No valid measurements for {figure_name}.")
        return None

    # Group repetitions at each scanned value.
    measurements = pd.DataFrame({
        "x": np.round(x_values[valid], 6),
        "n_initial": n_initial[valid],
        "n_survived": n_survived[valid],
    })

    grouped = (
        measurements
        .groupby("x", sort=True)
        .agg(
            n_initial=("n_initial", "sum"),
            n_survived=("n_survived", "sum"),
            n_shots=("x", "size"),
        )
        .reset_index()
    )

    grouped["survival"] = (
        grouped["n_survived"] / grouped["n_initial"]
    )

    grouped["sem"] = np.sqrt(
        grouped["survival"]
        * (1.0 - grouped["survival"])
        / grouped["n_initial"]
    )

    # Plot.
    # Lyse requires an integer Matplotlib figure identifier.
    fig = plt.figure(110, figsize=(9, 6))
    fig.clear()
    ax = fig.add_subplot(111)

    ax.errorbar(
        grouped["x"],
        grouped["survival"],
        yerr=grouped["sem"],
        fmt="o-",
        capsize=4,
        markersize=6,
    )

    ax.set_xlabel(x_label)
    ax.set_ylabel(
        r"$P(\mathrm{image\ 3\ occupied}\mid"
        r"\mathrm{image\ 2\ occupied})$"
    )
    ax.set_ylim(-0.05, 1.05)
    ax.set_title(f"{figure_name} - {dataset_label}")
    ax.grid(alpha=0.25)

    fig.tight_layout()

    print(f"\n{figure_name.upper()}:")
    print(grouped.to_string(index=False))

    return fig


def plot_mj1_multiple_curves(
    df,
    analyser,
    dataset_label,
    x_scale=1.0,
    duration_scale=1.0,
):
    figure_name = "MJ1 cooling spectroscopy"

    x_name = "SisyphusMJ1_Freq"
    duration_name = "MJ1_Spectroscopy_duration"

    required_globals = [
        "MJ1_Spectroscopy",
        x_name,
        duration_name,
    ]
    required_results = [
        "recapture_n_initial",
        "recapture_n_survived",
    ]

    missing = (
        [name for name in required_globals if name not in df.columns]
        + [name for name in required_results
           if name not in analyser.columns]
    )

    if missing:
        print(f"Skipping {figure_name}. Missing: {missing}")
        return None

    # Seleziona solo gli shot MJ1 attivi
    enabled = scalar_per_shot(
        df["MJ1_Spectroscopy"], "MJ1_Spectroscopy"
    ) != 0

    if not enabled[-1]:
        close_lyse_figure_if_open(106)
        return None

    # Parametro sull'asse X
    x_values = (
        scalar_per_shot(df[x_name], x_name) * x_scale
    )

    # Parametro che distingue le curve
    duration_values = (
        scalar_per_shot(df[duration_name], duration_name)
        * duration_scale
    )

    n_initial = scalar_per_shot(
        analyser["recapture_n_initial"],
        "recapture_n_initial",
    )

    n_survived = scalar_per_shot(
        analyser["recapture_n_survived"],
        "recapture_n_survived",
    )

    valid = (
        enabled
        & np.isfinite(x_values)
        & np.isfinite(duration_values)
        & np.isfinite(n_initial)
        & np.isfinite(n_survived)
        & (n_initial > 0)
        & (n_survived >= 0)
        & (n_survived <= n_initial)
    )

    if not np.any(valid):
        print("No valid MJ1 measurements.")
        return None

    # Una riga per ogni shot valido
    measurements = pd.DataFrame({
        "x": np.round(x_values[valid], 6),
        "duration": np.round(duration_values[valid], 6),
        "n_initial": n_initial[valid],
        "n_survived": n_survived[valid],
    })

    # Raggruppa per entrambe le variabili
    grouped = (
        measurements
        .groupby(["duration", "x"], sort=True)
        .agg(
            n_initial=("n_initial", "sum"),
            n_survived=("n_survived", "sum"),
        )
        .reset_index()
    )

    # Probabilità di sopravvivenza
    grouped["survival"] = (
        grouped["n_survived"] / grouped["n_initial"]
    )

    # Errore binomiale
    grouped["sem"] = np.sqrt(
        grouped["survival"]
        * (1 - grouped["survival"])
        / grouped["n_initial"]
    )

    # Grafico con una curva per ogni durata
    fig = plt.figure(106, figsize=(10, 6))
    fig.clear()
    ax = fig.add_subplot(111)

    durations = np.sort(grouped["duration"].unique())
    colors = plt.cm.viridis(
        np.linspace(0, 1, len(durations))
    )

    for color, duration in zip(colors, durations):
        data = grouped[
            grouped["duration"] == duration
        ].sort_values("x")

        ax.errorbar(
            data["x"],
            data["survival"],
            yerr=data["sem"],
            fmt="o-",
            capsize=4,
            markersize=5,
            linewidth=1.5,
            color=color,
            label=f"{duration:g} ms",
        )

    ax.set_xlabel("SisyphusMJ1_Freq (MHz)")
    ax.set_ylabel(
        r"$P(\mathrm{image\ 3\ occupied}\mid"
        r"\mathrm{image\ 2\ occupied})$"
    )

    ax.set_ylim(-0.05, 1.05)
    ax.set_title(
        f"MJ1 cooling spectroscopy - {dataset_label}"
    )
    ax.grid(alpha=0.25)
    ax.legend(
        title="MJ1 Spectroscopy duration",
        loc="best",
    )

    fig.tight_layout()

    print("\nMJ1 MULTIPLE CURVES:")
    print(grouped.to_string(index=False))

    return fig



def plot_all_tweezers_three_shots(results, dataset_label):
    """
    Create one figure with three subplots:
        - first image
        - second image
        - third image

    Only the tweezers listed in TWEEZERS_TO_PLOT are plotted.

    Each tweezer has:
        - a unique color
        - points
        - connecting line
        - error bars
    """

    parameter = SCAN_NAMES[PLOT_AXES[0]]
    unit = SCAN_UNITS[PLOT_AXES[0]]

    shot_configs = (
        ("first", "o"),
        ("second", "s"),
        ("third", "^"),
    )

    # -------------------------------------------------------------
    # Colors are assigned according to tweezer number,
    # not according to the selected subset.
    # -------------------------------------------------------------
    colors = plt.cm.turbo(
        np.linspace(0, 1, N_TWEEZERS)
    )

    fig, axes = plt.subplots(
        3,
        1,
        figsize=(12, 16),
        sharex=True,
        constrained_layout=True,
    )

    fit_results_table = []

    for ax, (shot_name, marker) in zip(
        axes,
        shot_configs,
    ):

        data = results[
            results["shot"] == shot_name
        ].copy()

        data = data.sort_values(parameter)


        # ---------------------------------------------------------
        # Plot only selected tweezers
        # ---------------------------------------------------------
        for tweezer in TWEEZERS_TO_PLOT:

            color = colors[tweezer - 1]

            ax.errorbar(
                data[parameter],
                data[f"tw{tweezer}_mean"],
                yerr=data[f"tw{tweezer}_sem"],
                fmt=f"{marker}-",
                color=color,
                ecolor=color,
                linewidth=1.0,
                markersize=4,
                alpha=0.75,
                capsize=2,
                elinewidth=0.8,
                label=f"TW {tweezer}",
            )

            # =====================================================
            # SIGMOID FIT - SOLO SECOND IMAGE
            # =====================================================

            if FIT_SIGMOID and shot_name == "second":

                try:

                    fit_result = fit_sigmoid_tweezer(
                        data,
                        parameter,
                        tweezer,
                    )

                    if fit_result is not None:

                        popt = fit_result["popt"]
                        perr = fit_result["perr"]

                        y0, A, x0, k = popt
                        dy0, dA, dx0, dk = perr

                        # curva liscia del fit
                        x_curve = np.linspace(
                            FIT_X_MIN,
                            FIT_X_MAX,
                            300,
                        )

                        y_curve = sigmoid(
                            x_curve,
                            *popt,
                        )

                        ax.plot(
                            x_curve,
                            y_curve,
                            "--",
                            color=color,
                            linewidth=2,
                        )

                        fit_results_table.append({
                            "Tweezer": tweezer,
                            "y0": y0,
                            "dy0": dy0,
                            "A": A,
                            "dA": dA,
                            "x0_MHz": x0,
                            "dx0_MHz": dx0,
                            "k_MHz": k,
                            "dk_MHz": dk,
                        })

                        
                except Exception as error:

                    print(
                        f"Fit fallito per TW {tweezer}: {error}"
                    )

        ax.set_title(
            f"{shot_name.capitalize()} image",
            fontsize=13,
        )

        ax.set_ylabel("ROI integral")
        ax.grid(alpha=0.25)

    axes[-1].set_xlabel(
        f"{parameter} ({unit})"
    )

    fig.suptitle(
        f"Individual tweezer ROI - selected tweezers ({dataset_label})",
        fontsize=16,
    )

    # -------------------------------------------------------------
    # Single legend
    # -------------------------------------------------------------
    handles, labels = axes[0].get_legend_handles_labels()

    fig.legend(
        handles,
        labels,
        loc="center left",
        bbox_to_anchor=(1.01, 0.5),
        ncol=2,
        fontsize=9,
        title="Tweezers",
    )

    if fit_results_table:
    
        fit_df = pd.DataFrame(fit_results_table)

        print("\nSIGMOID FIT RESULTS - SECOND IMAGE")
        print(
            fit_df.to_string(
                index=False,
                formatters={
                    "y0": "{:.3f}".format,
                    "dy0": "{:.3f}".format,
                    "A": "{:.3f}".format,
                    "dA": "{:.3f}".format,
                    "x0_MHz": "{:.6f}".format,
                    "dx0_MHz": "{:.6f}".format,
                    "k_MHz": "{:.6f}".format,
                    "dk_MHz": "{:.6f}".format,
                }
            )
        )

        print("x0_array = np.array(" + repr(fit_df["x0_MHz"].to_numpy().tolist()) + ")")


    return [
        ("all_tweezers_three_shots", fig)
    ]


def sigmoid(x, y0, A, x0, k):
    """
    y0 = baseline
    A  = amplitude
    x0 = midpoint of the sigmoid
    k  = width/slope parameter
    """
    return y0 + A / (1 + np.exp(-(x - x0) / k))

def fit_sigmoid_tweezer(data, parameter, tweezer):
    
    x = data[parameter].to_numpy(dtype=float)
    y = data[f"tw{tweezer}_mean"].to_numpy(dtype=float)
    yerr = data[f"tw{tweezer}_sem"].to_numpy(dtype=float)

    # Seleziona solo la parte sinistra del grafico
    mask = (
        np.isfinite(x)
        & np.isfinite(y)
        & (x >= FIT_X_MIN)
        & (x <= FIT_X_MAX)
    )

    x_fit = x[mask]
    y_fit = y[mask]
    yerr_fit = yerr[mask]

    if len(x_fit) < 4:
        print(f"TW {tweezer}: non abbastanza punti per il fit")
        return None

    # -----------------------------------------------------
    # Initial guesses
    # -----------------------------------------------------

    y0_guess = np.min(y_fit)
    A_guess = np.max(y_fit) - np.min(y_fit)

    # metà altezza
    half_height = y0_guess + A_guess / 2

    x0_guess = x_fit[
        np.argmin(np.abs(y_fit - half_height))
    ]

    k_guess = 0.05

    p0 = [
        y0_guess,
        A_guess,
        x0_guess,
        k_guess,
    ]

    # -----------------------------------------------------
    # Usa le errorbar come pesi, se sono valide
    # -----------------------------------------------------

    valid_sigma = (
        np.all(np.isfinite(yerr_fit))
        and np.all(yerr_fit > 0)
    )

    if valid_sigma:

        popt, pcov = curve_fit(
            sigmoid,
            x_fit,
            y_fit,
            p0=p0,
            sigma=yerr_fit,
            absolute_sigma=True,
            maxfev=20000,
        )

    else:

        popt, pcov = curve_fit(
            sigmoid,
            x_fit,
            y_fit,
            p0=p0,
            maxfev=20000,
        )

    perr = np.sqrt(np.diag(pcov))

    return {
        "popt": popt,
        "perr": perr,
        "x_fit": x_fit,
        "y_fit": y_fit,
    }

def fit_sigmoid_mean(data, parameter):
    
    x = data[parameter].to_numpy(dtype=float)
    y = data["mean_roi_integral"].to_numpy(dtype=float)
    yerr = data["sem_roi_integral"].to_numpy(dtype=float)

    mask = (
        np.isfinite(x)
        & np.isfinite(y)
        & (x >= FIT_X_MIN)
        & (x <= FIT_X_MAX)
    )

    x_fit = x[mask]
    y_fit = y[mask]
    yerr_fit = yerr[mask]

    if len(x_fit) < 4:
        print("Mean second image: non abbastanza punti per il fit")
        return None

    # Initial guesses
    y0_guess = np.min(y_fit)
    A_guess = np.max(y_fit) - np.min(y_fit)

    half_height = y0_guess + A_guess / 2

    x0_guess = x_fit[
        np.argmin(np.abs(y_fit - half_height))
    ]

    k_guess = 0.05

    p0 = [
        y0_guess,
        A_guess,
        x0_guess,
        k_guess,
    ]

    # Use SEM as weights if valid
    valid_sigma = (
        np.all(np.isfinite(yerr_fit))
        and np.all(yerr_fit > 0)
    )

    if valid_sigma:

        popt, pcov = curve_fit(
            sigmoid,
            x_fit,
            y_fit,
            p0=p0,
            sigma=yerr_fit,
            absolute_sigma=True,
            maxfev=20000,
        )

    else:

        popt, pcov = curve_fit(
            sigmoid,
            x_fit,
            y_fit,
            p0=p0,
            maxfev=20000,
        )

    perr = np.sqrt(np.diag(pcov))

    return {
        "popt": popt,
        "perr": perr,
        "x_fit": x_fit,
        "y_fit": y_fit,
    }


def plot_hold_survival_1_2(df, analyser, dataset_label):

    figure_name = "Survival Image 1 to 2"

    scan_name = "holdTime_between_images_1_2"

    if scan_name not in df.columns:
        print(f"Missing global: {scan_name}")
        return None

    if "second_shot" in df.columns:
        second_enabled = scalar_per_shot(
            df["second_shot"], "second_shot"
        ) != 0
    else:
        print("Missing global: second_shot")
        return None

    hold_times = scalar_per_shot(
        df[scan_name], scan_name
    )

    # Use the units stored in GLOBALS (typically us).
    hold_times = np.round(hold_times / 1000, 9)

    n_initial = np.zeros(len(df))
    n_survived = np.zeros(len(df))

    for tweezer in TWEEZERS_TO_PLOT:

        col1 = f"tw{tweezer}_occupied"
        col2 = f"tw{tweezer}_occupied_2nd"

        if col1 not in analyser.columns or col2 not in analyser.columns:
            print(f"Missing occupancy data for TW {tweezer}")
            continue

        occ1 = scalar_per_shot(analyser[col1], col1)
        occ2 = scalar_per_shot(analyser[col2], col2)

        valid = (
            np.isfinite(occ1)
            & np.isfinite(occ2)
        )

        n_initial += (
            valid & (occ1 == 1)
        ).astype(int)

        n_survived += (
            valid & (occ1 == 1) & (occ2 == 1)
        ).astype(int)

    valid_shots = (
        second_enabled
        & np.isfinite(hold_times)
        & (n_initial > 0)
    )

    if not np.any(valid_shots):
        print("No valid Image 1 -> Image 2 survival data.")
        return None

    measurements = pd.DataFrame({
        "hold_time": hold_times[valid_shots],
        "n_initial": n_initial[valid_shots],
        "n_survived": n_survived[valid_shots],
    })

    grouped = (
        measurements
        .groupby("hold_time", sort=True)
        .agg(
            n_initial=("n_initial", "sum"),
            n_survived=("n_survived", "sum"),
            n_shots=("hold_time", "size"),
        )
        .reset_index()
    )

    grouped["survival"] = (
        grouped["n_survived"] / grouped["n_initial"]
    )

    grouped["sem"] = np.sqrt(
        grouped["survival"]
        * (1 - grouped["survival"])
        / grouped["n_initial"]
    )

    # Lyse requires an integer Matplotlib figure identifier.
    fig = plt.figure(108, figsize=(9, 6))
    fig.clear()
    ax = fig.add_subplot(111)

    ax.errorbar(
        grouped["hold_time"],
        grouped["survival"],
        yerr=grouped["sem"],
        fmt="o-",
        capsize=4,
        markersize=6,
    )

    ax.set_xlabel("Hold time between images 1 and 2 (s)")
    ax.set_ylabel("Conditional survival probability")
    ax.set_ylim(-0.05, 1.05)
    ax.set_title(f"Survival Image 1 -> 2 - {dataset_label}")
    ax.grid(alpha=0.25)

    fig.tight_layout()

    print("\nSURVIVAL IMAGE 1 -> 2:")
    print(grouped.to_string(index=False))

    return fig


def plot_hold_survival_per_tweezer_1_2(df, analyser, dataset_label):

    figure_name = "Hold survival per tweezer 1 to 2"
    scan_name = "holdTime_between_images_1_2"

    if scan_name not in df.columns or "second_shot" not in df.columns:
        print("Missing hold time or second_shot global.")
        return None

    enabled = scalar_per_shot(
        df["second_shot"], "second_shot"
    ) != 0

    if not enabled[-1]:
        close_lyse_figure_if_open(109)
        return None

    # Lyse stores ms; plot seconds.
    hold_times = np.round(
        scalar_per_shot(df[scan_name], scan_name) / 1000,
        9
    )

    # Lyse requires an integer Matplotlib figure identifier.
    fig = plt.figure(109, figsize=(10, 6))
    fig.clear()
    ax = fig.add_subplot(111)

    colors = plt.cm.turbo(
        np.linspace(0, 1, N_TWEEZERS)
    )

    plotted = 0

    for tweezer in TWEEZERS_TO_PLOT:

        first_column = f"tw{tweezer}_occupied"
        second_column = f"tw{tweezer}_occupied_2nd"

        if (
            first_column not in analyser.columns
            or second_column not in analyser.columns
        ):
            print(f"Missing occupancy data for TW {tweezer}")
            continue

        first_occ = scalar_per_shot(
            analyser[first_column], first_column
        )

        second_occ = scalar_per_shot(
            analyser[second_column], second_column
        )

        valid = (
            enabled
            & np.isfinite(hold_times)
            & np.isfinite(first_occ)
            & np.isfinite(second_occ)
        )

        unique_times = np.sort(
            np.unique(hold_times[valid])
        )

        survival_values = []
        survival_errors = []

        for hold_time in unique_times:

            time_mask = valid & (hold_times == hold_time)

            initially_loaded = (
                time_mask & (first_occ == 1)
            )

            n_initial = np.count_nonzero(initially_loaded)

            n_survived = np.count_nonzero(
                initially_loaded & (second_occ == 1)
            )

            if n_initial > 0:
                p_survival = n_survived / n_initial
                sem = np.sqrt(
                    p_survival * (1 - p_survival) / n_initial
                )
            else:
                p_survival = np.nan
                sem = np.nan

            survival_values.append(p_survival)
            survival_errors.append(sem)

        if not np.any(np.isfinite(survival_values)):
            continue

        color = colors[tweezer - 1]

        ax.errorbar(
            unique_times,
            survival_values,
            yerr=survival_errors,
            fmt="o-",
            capsize=3,
            markersize=5,
            linewidth=1.2,
            color=color,
            label=f"TW {tweezer}",
        )

        plotted += 1

    if plotted == 0:
        close_lyse_figure_if_open(fig)
        print("No valid individual tweezer survival data.")
        return None

    ax.set_xlabel("Hold time between images 1 and 2 (s)")
    ax.set_ylabel("Conditional survival probability")
    ax.set_ylim(-0.05, 1.05)
    ax.set_title(f"Survival Image 1 -> 2 - {dataset_label}")
    ax.grid(alpha=0.25)

    ax.legend(
        title="Tweezer",
        ncol=2,
    )

    fig.tight_layout()

    return fig



def plot_survival_vs_scan(df, analyser, dataset_label):

    figure_name = "Survival vs scan parameter"

    if len(PLOT_AXES) not in (1, 2):
        print("Survival plot requires 1 or 2 PLOT_AXES.")
        return None

    if "second_shot" not in df.columns:
        print("Missing global: second_shot")
        return None

    # Parameters used as plot axes
    parameters = [SCAN_NAMES[i] for i in PLOT_AXES]
    units = [SCAN_UNITS[i] for i in PLOT_AXES]

    # Fix all other scan dimensions
    fixed_dimensions = {
        name: choose_fixed_value(df, name)
        for name in SCAN_NAMES
        if name not in parameters
    }

    valid = scalar_per_shot(
        df["second_shot"], "second_shot"
    ) != 0

    # Select the requested N-D slice
    for name, value in fixed_dimensions.items():
        values = scalar_per_shot(df[name], name)
        valid &= np.isfinite(values)
        valid &= np.isclose(values, value, rtol=1e-7, atol=1e-9)

    scan_values = {}

    for name in parameters:
        values = scalar_per_shot(df[name], name)
        valid &= np.isfinite(values)
        scan_values[name] = np.round(values, 6)

    # Number of initially loaded and surviving atoms per shot
    n_initial = np.zeros(len(df))
    n_survived = np.zeros(len(df))

    for tweezer in range(1, N_TWEEZERS + 1):

        col1 = f"tw{tweezer}_occupied"
        col2 = f"tw{tweezer}_occupied_2nd"

        if col1 not in analyser.columns or col2 not in analyser.columns:
            print(f"Missing occupancy data for TW {tweezer}")
            continue

        occ1 = scalar_per_shot(analyser[col1], col1)
        occ2 = scalar_per_shot(analyser[col2], col2)

        valid_occ = (
            np.isfinite(occ1)
            & np.isfinite(occ2)
        )

        n_initial += (
            valid_occ & (occ1 == 1)
        ).astype(int)

        n_survived += (
            valid_occ & (occ1 == 1) & (occ2 == 1)
        ).astype(int)

    valid &= n_initial > 0

    if not np.any(valid):
        print("No valid survival data for scan.")
        return None

    measurements = pd.DataFrame({
        name: values[valid]
        for name, values in scan_values.items()
    })

    measurements["n_initial"] = n_initial[valid]
    measurements["n_survived"] = n_survived[valid]

    # Group repeated measurements at each scan coordinate
    grouped = (
        measurements
        .groupby(parameters, sort=True)
        .agg(
            n_initial=("n_initial", "sum"),
            n_survived=("n_survived", "sum"),
        )
        .reset_index()
    )

    grouped["survival"] = (
        grouped["n_survived"] / grouped["n_initial"]
    )

    grouped["sem"] = np.sqrt(
        grouped["survival"]
        * (1 - grouped["survival"])
        / grouped["n_initial"]
    )

    # =========================================================
    # 1D SCAN
    # =========================================================

    if len(PLOT_AXES) == 1:

        parameter = parameters[0]
        unit = units[0]

        fig = plt.figure(100, figsize=(8, 5))
        fig.clear()
        ax = fig.add_subplot(111)

        grouped = grouped.sort_values(parameter)

        ax.errorbar(
            grouped[parameter],
            grouped["survival"],
            yerr=grouped["sem"],
            fmt="o-",
            color="#0072B2",
            markersize=4,
            linewidth=1.2,
            elinewidth=0.9,
            capsize=2.5,
            capthick=0.9,
        )

        pretty_labels = {
            "Parametric_Mod_Freq": "Modulation frequency",
            "SisyphusMJ0_Freq": r"$m_J=0$ probe frequency",
            "SisyphusImg_Frq_2": "Cooling frequency",
        }

        label = pretty_labels.get(parameter, parameter.replace("_", " "))
        ax.set_xlabel(f"{label} ({unit})" if unit else label)
        ax.set_ylabel("Conditional survival probability")

        ax.set_ylim(-0.03, 1.03)
        ax.set_yticks(np.arange(0, 1.01, 0.2))
        ax.margins(x=0.025)

        # A light horizontal grid keeps the data prominent.
        ax.grid(False)
        ax.grid(axis="y", color="0.90", linewidth=0.7)

    # =========================================================
    # 2D SCAN
    # =========================================================

    else:

        x_parameter = parameters[0]
        y_parameter = parameters[1]

        x_unit = units[0]
        y_unit = units[1]

        heatmap = grouped.pivot(
            index=y_parameter,
            columns=x_parameter,
            values="survival",
        )

        heatmap = (
            heatmap
            .sort_index()
            .sort_index(axis=1)
        )

        fig = plt.figure(100, figsize=(10, 8))
        fig.clear()
        ax = fig.add_subplot(111)

        sns.heatmap(
            heatmap,
            cmap="viridis",
            vmin=0,
            vmax=1,
            annot=True,
            fmt=".3f",
            linewidths=0.4,
            mask=heatmap.isna(),
            cbar_kws={
                "label": "Conditional survival probability"
            },
            ax=ax,
        )

        ax.set_xlabel(f"{x_parameter} ({x_unit})")
        ax.set_ylabel(f"{y_parameter} ({y_unit})")

        ax.set_xticklabels(
            [f"{x:g}" for x in heatmap.columns],
            rotation=45,
        )

        ax.set_yticklabels(
            [f"{y:g}" for y in heatmap.index],
            rotation=0,
        )

    # =========================================================
    # TITLE AND OUTPUT
    # =========================================================

    fixed_text = ", ".join(
        f"{name}={value:g}"
        for name, value in fixed_dimensions.items()
    )

    title = f"Survival Image 1 -> 2 - {dataset_label}"

    if fixed_text:
        title += f"\n{fixed_text}"

    ax.set_title(title)

    fig.tight_layout()

    print("\nSURVIVAL VS SCAN:")
    print(grouped.to_string(index=False))

    return fig




def main():
    df = lyse.data()

    if df.empty:
        raise RuntimeError("Lyse has no loaded shots to analyse.")

    if "filepath" not in df.columns:
        raise KeyError("Missing filepath column.")

    print(df["filepath"].iloc[0])

    if "filepath" not in df.columns:
        raise KeyError("Lyse data does not contain the 'filepath' column.")

    if "FluoAnalyser_tweez" not in df.columns:
        raise KeyError(
            "No 'FluoAnalyser_tweez' results group was found in Lyse data."
        )
    # =========================================================
    # SURVIVAL ANALYSIS: MJ0, MJ1 OR RELEASE-AND-RECAPTURE
    # =========================================================

    # =========================================================
    # FILTER INVALID 4x4 REARRANGEMENT SHOTS
    # =========================================================

    # Lyse stores shot results under the analyser group

    # =========================================================
    # FILTER INVALID 4x4 REARRANGEMENT SHOTS
    # =========================================================

    if "rearrangement" in df.columns:

        rearr_enabled = (
            pd.to_numeric(
                df["rearrangement"], errors="coerce"
            ) == 1
        )

        if rearr_enabled.any():

            analyser = df["FluoAnalyser_tweez"]

            if "rearrangement_valid" not in analyser.columns:
                raise KeyError(
                    "Missing rearrangement_valid result. "
                    "Rerun FluoAnalyser_tweez.py."
                )

            valid = (
                pd.to_numeric(
                    analyser["rearrangement_valid"],
                    errors="coerce"
                ) == 1
            )

            keep = (~rearr_enabled) | valid

            n_before = len(df)
            df = df.loc[keep].copy()

            print(
                f"Rearrangement filter: "
                f"{len(df)}/{n_before} shots retained"
            )

    if df.empty:
        raise RuntimeError(
            "No valid shots remain after rearrangement filtering."
        )


    paths = df["filepath"]
    analyser = df["FluoAnalyser_tweez"]
    dataset_label = make_dataset_label(paths)
    save_label = make_short_save_label(paths)  # Short filename, full title retained.
    output_dir = output_directory(paths)



    if (
        "MJ0_Spectroscopy" in df.columns
        and bool(scalar_per_shot(
            df["MJ0_Spectroscopy"], "MJ0_Spectroscopy"
        )[-1])
    ):
        print("\n===== MJ0 RESULTS =====")
        print([
            str(column) for column in analyser.columns
            if "mj0" in str(column).lower()
        ])

    # Read the Runmanager switch directly. No Python plotting flags need
    # to be changed when switching between MJ0 and parametric heating.
    parametric_enabled = (
        "Parametric_heating" in df.columns
        and bool(scalar_per_shot(df["Parametric_heating"], "Parametric_heating")[-1])
    )
    if parametric_enabled:
        # Prevent old MJ0 / general / hold-time figures from lingering when
        # switching to PH. Numeric figure IDs are required by this Lyse.
        for figure_id in range(100, 111):
            close_lyse_figure_if_open(figure_id)
    else:
        close_lyse_figure_if_open(111)  # Do not leave a stale PH figure after switching modes.

    # Hold-time survival is an independent optional analysis, not the
    # parametric-heating scan. Suppress it automatically during PH shots.
    if PLOT_SURV_PROB and not parametric_enabled:

        hold_survival_figure = plot_hold_survival_1_2(
            df=df,
            analyser=analyser,
            dataset_label=dataset_label,
        )

        hold_individual_figure = None

        if PLOT_SURVIVAL_PER_TWEEZER:
            hold_individual_figure = plot_hold_survival_per_tweezer_1_2(
                df=df,
                analyser=analyser,
                dataset_label=dataset_label,
            )

        hold_figures = [
            ("hold_survival_1_2", hold_survival_figure),
            ("hold_survival_per_tweezer_1_2", hold_individual_figure),
        ]

        for suffix, fig in hold_figures:

            if fig is None:
                continue

            if SAVE_PLOTS:
                output_path = output_dir / (
                    f"{save_label}_{suffix}.png"
                )

                fig.savefig(
                    output_path,
                    dpi=200,
                    bbox_inches="tight",
                )

                print(f"Saved hold survival plot: {output_path}")

        if any(fig is not None for _, fig in hold_figures):
            plt.show()

    survival_figure = None
    plot_suffix = None

    individual_figure = None
    individual_suffix = None


    # Check which experiment is enabled in the latest shot.
    mj0_enabled = (
        "MJ0_Spectroscopy" in df.columns
        and bool(df["MJ0_Spectroscopy"].iloc[-1])
    )

    mj0_4x4_enabled = (
        "MJ0_after_rearrangement" in df.columns
        and bool(
            scalar_per_shot(
                df["MJ0_after_rearrangement"],
                "MJ0_after_rearrangement",
            )[-1]
        )
    )

    if not mj0_4x4_enabled:
        for figure_id in (103, 104):
            try:
                close_lyse_figure_if_open(figure_id)
            except KeyError:
                pass  # Figure hasn't been created; nothing to close.

    mj1_enabled = (
        "MJ1_Spectroscopy" in df.columns
        and bool(df["MJ1_Spectroscopy"].iloc[-1])
    )

    rr_enabled = (
        "release_recapture" in df.columns
        and bool(df["release_recapture"].iloc[-1])
    )

    # ---------------------------------------------------------
    # MJ0: Image 1 -> Image 2
    # ---------------------------------------------------------

    # ---------------------------------------------------------
    # MJ0 AFTER REARRANGEMENT: Image 2 -> Image 3
    # ---------------------------------------------------------

    # Runmanager selects PH automatically, just as it selects MJ0.
    # PH takes precedence if multiple spectroscopy switches are enabled;
    # in that case the measured survival includes all enabled pulses.
    if parametric_enabled:
        if mj0_enabled or mj0_4x4_enabled or mj1_enabled or rr_enabled:
            print("WARNING: Parametric_heating is enabled together with "
                  "another spectroscopy/survival mode. Disable other "
                  "modes if you want to isolate parametric heating.")
        survival_figure = plot_parametric_heating_survival(
            df=df, analyser=analyser, dataset_label=dataset_label,
        )
        plot_suffix = "parametric_heating_conditional_survival"

    elif mj0_4x4_enabled:

        survival_figure, individual_figure = (
            plot_mj0_4x4_survival(
                df=df,
                analyser=analyser,
                dataset_label=dataset_label,
            )
        )

        plot_suffix = "MJ0_4x4_conditional_survival"
        individual_suffix = "MJ0_4x4_per_tweezer"

    # ---------------------------------------------------------
    # ORIGINAL MJ0: Image 1 -> Image 2
    # ---------------------------------------------------------

    elif mj0_enabled:

        survival_figure = plot_mj0_survival(
            df=df,
            analyser=analyser,
            dataset_label=dataset_label,
        )
        plot_suffix = "MJ0_loss_spectroscopy"
        if PLOT_SURVIVAL_PER_TWEEZER:

            individual_figure = plot_mj0_survival_per_tweezer(
                df=df,
                analyser=analyser,
                dataset_label=dataset_label,
            )

            individual_suffix = "MJ0_survival_per_tweezer"
    # ---------------------------------------------------------
    # MJ1: Image 2 -> Image 3
    # ---------------------------------------------------------


    elif mj1_enabled:

        # survival_figure = plot_survival_scan(
        #     df=df,
        #     analyser=analyser,
        #     dataset_label=dataset_label,
        #     mode_flag="MJ1_Spectroscopy",
        #     scan_name=MJ1_SCAN_NAME,
        #     x_label=MJ1_X_LABEL,
        #     figure_name="MJ1 cooling spectroscopy",
        #     x_scale=MJ1_X_SCALE,
        # )

    
        survival_figure = plot_mj1_multiple_curves(
            df=df,
            analyser=analyser,
            dataset_label=dataset_label,
            x_scale=MJ1_X_SCALE,
            duration_scale=1.0,
        )

        plot_suffix = "MJ1_cooling_spectroscopy"

        if PLOT_SURVIVAL_PER_TWEEZER:

            individual_figure = plot_survival_per_tweezer(
                df=df,
                analyser=analyser,
                dataset_label=dataset_label,
                mode_flag="MJ1_Spectroscopy",
                scan_name=MJ1_SCAN_NAME,
                x_label=MJ1_X_LABEL,
                figure_name="MJ1 survival per tweezer",
                x_scale=MJ1_X_SCALE,
            )

            individual_suffix = "MJ1_survival_per_tweezer"
    # ---------------------------------------------------------
    # Release-and-recapture: Image 2 -> Image 3
    # ---------------------------------------------------------

    elif rr_enabled:

        survival_figure = plot_survival_scan(
            df=df,
            analyser=analyser,
            dataset_label=dataset_label,
            mode_flag="release_recapture",
            scan_name="release_time",
            x_label="Release time (µs)",
            figure_name="Release and recapture",
            x_scale=1e6,
        )

        plot_suffix = "release_recapture"
        if PLOT_SURVIVAL_PER_TWEEZER:

            individual_figure = plot_survival_per_tweezer(
                df=df,
                analyser=analyser,
                dataset_label=dataset_label,
                mode_flag="release_recapture",
                scan_name="release_time",
                x_label="Release time (µs)",
                figure_name="Release and recapture per tweezer",
                x_scale=1e6,
            )

            individual_suffix = "release_recapture_per_tweezer"

    # ---------------------------------------------------------
    # Save and display the selected survival plot
    # ---------------------------------------------------------

    # =========================================================
    # SAVE AND DISPLAY SURVIVAL FIGURES
    # =========================================================

    if plot_suffix is not None:

        figures_to_save = []

        if survival_figure is not None:
            figures_to_save.append(
                (plot_suffix, survival_figure)
            )

        if individual_figure is not None:
            figures_to_save.append(
                (individual_suffix, individual_figure)
            )

        if SAVE_PLOTS:

            for suffix, fig in figures_to_save:

                output_path = output_dir / (
                    f"{save_label}_{suffix}.png"
                )

                fig.savefig(
                    output_path,
                    dpi=200,
                    bbox_inches="tight",
                )

                print(f"Saved survival plot: {output_path}")

        if figures_to_save:
            plt.show()

    # Parametric heating must work with the Runmanager checkbox alone:
    # do not require One_D, PLOT_AXES, SCAN_NAMES, PLOT_SURV_PROB_SCAN,
    # PLOT_GENERAL_SCANS, or N_TWEEZERS to be edited for this plot.
    if parametric_enabled:
        return

    # Spectroscopy plots above remain available.
    # Continue into general 1D/2D plotting when requested.
    if not PLOT_GENERAL_SCANS:
        return

    validate_scan_configuration(df)
    paths = df["filepath"]
    analyser = df["FluoAnalyser_tweez"]
    dataset_label = make_dataset_label(paths)

    scan_values = [
        scalar_per_shot(df[name], name)
        for name in SCAN_NAMES
    ]

    # ============================================================
    # LOAD AVAILABLE CAMERA IMAGES
    # ============================================================

    first_shot = load_roi_integrals(analyser, suffix="")
    second_shot = load_roi_integrals(analyser, suffix="_2nd")

    # The 0/1 results were already computed by FluoAnalyser_tweez.py.
    # Keep all 100 ROI occupancies even when the fluorescence branch
    # restricts rearranged images to the final 4x4 sites.
    first_occupancy = load_roi_occupancies(analyser, suffix="")
    second_occupancy = load_roi_occupancies(analyser, suffix="_2nd")

    # Automatically detect whether image 3 is available
    third_columns = [
        f"tw{i}_integral_3rd"
        for i in range(1, N_TWEEZERS + 1)
    ]

    third_available = all(
        col in analyser.columns for col in third_columns
    )

    if third_available:
        third_shot = load_roi_integrals(analyser, suffix="_3rd")
        third_available = np.isfinite(third_shot).any()
    else:
        third_shot = None

    third_occupancy = (
        load_roi_occupancies(analyser, suffix="_3rd")
        if third_available else None
    )


    # ============================================================
    # REARRANGEMENT: KEEP ONLY FINAL 4x4 TARGET ROIS
    # ============================================================

    rearrangement_active = (
        "rearrangement" in df.columns
        and df["rearrangement"].astype(bool).all()
    )

    if rearrangement_active:

        mask = np.zeros(N_TWEEZERS, dtype=bool)
        mask[TARGET_ROIS_4X4] = True

        second_shot = second_shot.copy()
        second_shot[~mask, :] = np.nan

        if third_available:
            third_shot = third_shot.copy()
            third_shot[~mask, :] = np.nan

    # ============================================================
    # AGGREGATE AVAILABLE IMAGES
    # ============================================================

    first_results = aggregate_nd_scan(
        scan_values=scan_values,
        roi_integrals=first_shot,
        shot_name="first",
        roi_occupancies=first_occupancy,
    )

    second_results = aggregate_nd_scan(
        scan_values=scan_values,
        roi_integrals=second_shot,
        shot_name="second",
        roi_occupancies=second_occupancy,
    )

    all_results = [first_results, second_results]

    if third_available:

        third_results = aggregate_nd_scan(
            scan_values=scan_values,
            roi_integrals=third_shot,
            shot_name="third",
            roi_occupancies=third_occupancy,
        )

        all_results.append(third_results)

    results = pd.concat(
        all_results,
        ignore_index=True,
    )

    # Print every scanned value available for every parameter:
    parameter_values = {
        parameter_name: np.sort(results[parameter_name].unique())
        for parameter_name in SCAN_NAMES
    }





    date = Path(paths.iloc[0]).name[:10]

    # Numeri degli shot effettivamente analizzati
    shot_numbers = (
        paths.str.extract(r"_(\d{4})_")[0]
        .dropna()
        .astype(int)
        .unique()
    )

    shot_numbers = sorted(shot_numbers)

    # Keep filenames short even when hundreds of datasets are loaded.
    # The full dataset list remains in figure titles via dataset_label.
    save_label = make_short_save_label(paths)
    output_dir = output_directory(paths)

    stem = f"{save_label}_{'_'.join(SCAN_NAMES[index] for index in PLOT_AXES)}_ND_tweezer_ROI"

    if SAVE_CSV:
        csv_path = output_dir / f"{stem}.csv"
        results.to_csv(csv_path, index=False)
        print(f"Saved complete N-D data: {csv_path}")
    

    figures = plot_nd(results, dataset_label)
    if PLOT_4X4_FLUORESCENCE:
        
        if (
            "rearrangement" in df.columns
            and df["rearrangement"].astype(bool).all()
        ):
            fig = plot_4x4_fluorescence(
                results,
                dataset_label
            )

            if fig is not None:
                figures.append(
                    ("4x4_individual_fluorescence", fig)
                )
    if PLOT_SURV_PROB_SCAN:

        survival_scan_figure = plot_survival_vs_scan(
            df=df,
            analyser=analyser,
            dataset_label=dataset_label,
        )

        if survival_scan_figure is not None:
            figures.append(
                ("survival_vs_scan", survival_scan_figure)
            )
    if PLOT_SURVIVAL_PER_TWEEZER:
        individual_survival = plot_individual_survival_vs_scan(
            df, analyser, dataset_label
        )
        if individual_survival is not None:
            figures.append(
                ("individual_survival_vs_scan", individual_survival)
            )
    if PLOT_INDIVIDUAL_TWEEZERS:
        figures += plot_individual_tweezers(results, dataset_label)


    if PLOT_ALL_TWEEZERS:
        figures += plot_all_tweezers_three_shots(
        results,
        dataset_label,
    )

    if SAVE_PLOTS:
        for suffix, figure in figures:
            image_path = output_dir / f"{stem}_{suffix}.png"
            figure.savefig(image_path, dpi=200)
            print(f"Saved plot: {image_path}")

    plt.show()




    top_five_first = (
        results[results["shot"] == "first"]
        .sort_values("mean_roi_integral", ascending=False)
        .head(5)
    )

    top_five_second = (
        results[results["shot"] == "second"]
        .sort_values("mean_roi_integral", ascending=False)
        .head(5)
    )

    # print("\nTOP 5 - FIRST IMAGE")
    # print(top_five_first.to_string(index=False))

    # print("\nTOP 5 - SECOND IMAGE")
    # print(top_five_second.to_string(index=False))

    top_five = pd.concat(
        [top_five_first, top_five_second],
        ignore_index=True,
    )

    top_five.to_csv(
        output_dir / f"{stem}_top_5_first_and_second.csv",
        index=False,
    )






    
    available_values_csv = pd.DataFrame(
        [
            {
                "parameter": parameter_name,
                "available_value": value,
            }
            for parameter_name, values in parameter_values.items()
            for value in values
        ]
    )

    available_values_path = (
        output_dir / f"{stem}_available_parameter_values.csv"
    )

    available_values_csv.to_csv(
        available_values_path,
        index=False,
    )

    print(f"\nSaved available parameter values: {available_values_path}")






if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        print(f"N-D analysis failed: {error}")
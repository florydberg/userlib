import os
import time
import datetime
import copy

import h5py
import numpy as np
import matplotlib.pyplot as plt
from matplotlib.colors import Normalize
from matplotlib.collections import PatchCollection
from matplotlib.patches import Rectangle

import analysislib
from lyse import Run, data, path


# ============================================================
# SETTINGS
# ============================================================
# 6x6:
# NROWS = 6
# NCOLS = 6

# X0 = 131
# Y0 = 118
# DX = 9
# DY = 9
# 10x10
# ============================================================
# TWEEZER GRID
# ============================================================

NROWS = 10
NCOLS = 10

X0 = 64
Y0 = 137


DX = 9
DY = 9

TRAY = 3

# Target camera ROI geometry for centered 6x6, 24-bin SLM spacing.
# Estimated from the initial 18-bin -> 9-camera-pixel calibration.
# VERIFY against the actual IM2 fluorescence image and adjust these four values.
TARGET_ROWS = 6
TARGET_COLS = 6
TARGET_X0 = 75
TARGET_Y0 = 148
TARGET_DX = 12
TARGET_DY = 12
# ============================================================
# BACKGROUND GRID — INDEPENDENT CONFIGURATION
# ============================================================
BG_NROWS = 10
BG_NCOLS = 10

BG_X0 = 24
BG_Y0 = 24

BG_DX = 9
BG_DY = 9

BG_COLOR = "blue"


EFFECTIVE_PIXEL_SIZE_UM = 1.127

PLOT_FULL_IMAGES = True
PLOT_MOSAICS = True
PLOT_RAW_IMAGE = False
PLOT_BACKGROUND_MASK = False
SAVE_PLOT = False
SAVE_SCRIPT = True
ATOM_THRESHOLD_FIRST =200.0
ATOM_THRESHOLD_SECOND = ATOM_THRESHOLD_FIRST
ATOM_THRESHOLD_THIRD = ATOM_THRESHOLD_FIRST

# One common intensity scale for every panel.
VMIN = 0
VMAX = 60

MOSAIC_GAP = 2

# False preserves your original background masks.
# True uses the first-shot background region for both images.
USE_SAME_BACKGROUND_MASK = False



BACKGROUND_CENTER = (174, 174)
BACKGROUND_RADIUS = 55
USE_SAME_BACKGROUND_MASK = True

FIGURE_NAME = "Tweezer_analysis"


# ============================================================
# FUNCTIONS
# ============================================================

def load_image(shot, image_name, n_loop):
    """Read the image, averaging repeated frames when configured."""
    raw = shot.get_image("Orca_Camera", image_name, "frame")

    if n_loop > 1:
        if raw.ndim != 3:
            raise ValueError(
                f"{image_name}: expected a frame stack for "
                f"n_loop={n_loop}, received shape {raw.shape}."
            )

        # Avoid a separate float32 copy of the entire stack.
        image = np.mean(raw, axis=0, dtype=np.float32)

    else:
        image = raw.astype(np.float32, copy=False)

        # Accept a single frame with a leading singleton dimension.
        if image.ndim == 3 and image.shape[0] == 1:
            image = image[0]

    if image.ndim != 2:
        raise ValueError(
            f"{image_name}: expected a 2D image, got {image.shape}."
        )

    return image


def background_mask(shape, exclusion_centers, radius):
    """True pixels contribute to the background estimate."""
    height, width = shape
    mask = np.ones(shape, dtype=bool)

    for cx, cy in exclusion_centers:
        xmin = max(cx - radius, 0)
        xmax = min(cx + radius + 1, width)
        ymin = max(cy - radius, 0)
        ymax = min(cy + radius + 1, height)

        mask[ymin:ymax, xmin:xmax] = False

    if not mask.any():
        raise ValueError(
            "The background mask excludes the entire image. "
            "Reduce BACKGROUND_RADIUS or change the exclusion centres."
        )

    return mask


def extract_rois(image, centers):
    """Extract and validate all integration regions."""
    height, width = image.shape
    spots = []

    for index, (cx, cy) in enumerate(centers, start=1):
        xmin = cx - TRAY + 1
        xmax = cx + TRAY
        ymin = cy - TRAY + 1
        ymax = cy + TRAY

        if (
            xmin < 0 or ymin < 0
            or xmax > width or ymax > height
        ):
            raise ValueError(
                f"ROI {index}, centre ({cx}, {cy}), lies outside "
                f"the image of shape {image.shape}. "
                "Check the centre coordinates and camera ROI."
            )

        spots.append(image[ymin:ymax, xmin:xmax])

    return np.stack(spots)


def make_roi_mosaic(rois, nrows, ncols):
    """Combine all ROIs into one small image."""
    count, height, width = rois.shape

    if count != nrows * ncols:
        raise ValueError(
            f"Expected {nrows * ncols} ROIs, got {count}."
        )

    mosaic = np.full(
        (
            nrows * height + (nrows - 1) * MOSAIC_GAP,
            ncols * width + (ncols - 1) * MOSAIC_GAP,
        ),
        np.nan,
        dtype=np.float32,
    )

    for index, roi in enumerate(rois):
        row, column = divmod(index, ncols)
        y = row * (height + MOSAIC_GAP)
        x = column * (width + MOSAIC_GAP)
        mosaic[y:y + height, x:x + width] = roi

    return mosaic
def plot_mj1_survival():
    
    figure_name = "MJ1 cooling spectroscopy"

    # Load all shots currently available in Lyse.
    df = data()

    required_globals = [
        "MJ1_Spectroscopy",
        "SisyphusMJ1_Freq",
        "FluoAnalyser_tweez",
    ]

    missing = [
        name for name in required_globals
        if name not in df.columns
    ]

    if missing:
        print("Skipping MJ1 plot. Missing:", missing)
        return None

    analyser = df["FluoAnalyser_tweez"]

    required_results = [
        "recapture_n_initial",
        "recapture_n_survived",
    ]

    missing = [
        name for name in required_results
        if name not in analyser.columns
    ]

    if missing:
        print("Skipping MJ1 plot. Missing results:", missing)
        return None

    # ---------------------------------------------------------
    # Read all shots with MJ1 spectroscopy enabled.
    # ---------------------------------------------------------

    enabled = np.asarray(
        df["MJ1_Spectroscopy"],
        dtype=bool,
    )

    frequencies = np.asarray(
        df["SisyphusMJ1_Freq"],
        dtype=float,
    )

    n_initial = np.asarray(
        analyser["recapture_n_initial"],
        dtype=float,
    )

    n_survived = np.asarray(
        analyser["recapture_n_survived"],
        dtype=float,
    )

    valid = (
        enabled
        & np.isfinite(frequencies)
        & np.isfinite(n_initial)
        & np.isfinite(n_survived)
        & (n_initial > 0)
        & (n_survived >= 0)
        & (n_survived <= n_initial)
    )

    if not np.any(valid):
        print("No valid MJ1 spectroscopy shots available.")
        return None

    # ---------------------------------------------------------
    # Group repetitions at each spectroscopy frequency.
    # ---------------------------------------------------------

    unique_frequencies = np.sort(
        np.unique(frequencies[valid])
    )

    survival_values = []
    survival_errors = []

    for frequency in unique_frequencies:

        mask = valid & (frequencies == frequency)

        total_initial = np.sum(n_initial[mask])
        total_survived = np.sum(n_survived[mask])

        survival = total_survived / total_initial

        # Binomial standard error, same as MJ0.
        sem = np.sqrt(
            survival * (1 - survival) / total_initial
        )

        survival_values.append(survival)
        survival_errors.append(sem)

        print(
            f"MJ1 freq = {frequency:.6f}, "
            f"survival = {total_survived:.0f}/{total_initial:.0f} "
            f"= {survival:.4f} +/- {sem:.4f}"
        )

    # ---------------------------------------------------------
    # Plot
    # ---------------------------------------------------------

    fig = plt.figure(
        figure_name,
        figsize=(9, 6),
    )

    fig.clear()
    ax = fig.add_subplot(111)

    ax.errorbar(
        unique_frequencies,
        survival_values,
        yerr=survival_errors,
        fmt="o-",
        capsize=4,
        markersize=6,
    )

    ax.set_xlabel("SisyphusMJ1_Freq")
    ax.set_ylabel(
        r"$P(\mathrm{image\ 3\ occupied}\mid"
        r"\mathrm{image\ 2\ occupied})$"
    )

    ax.set_ylim(-0.05, 1.05)
    ax.set_title("MJ1 cooling spectroscopy - survival")
    ax.grid(alpha=0.3)

    fig.tight_layout()

    return fig

def save_script_copy(shot_path):
    """Archive this script once, using a single writable file handle."""
    file_path = os.path.realpath(__file__)
    prefix = os.path.dirname(os.path.realpath(analysislib.__file__))
    relative_path = os.path.relpath(file_path, prefix)

    # Avoid creating paths outside the analysislib archive group.
    if relative_path == ".." or relative_path.startswith(".." + os.sep):
        relative_path = os.path.basename(file_path)

    archive_path = "analysislib/" + relative_path.replace("\\", "/")

    with h5py.File(shot_path, "r+") as handle:
        if archive_path in handle:
            return

        with open(file_path, "r", encoding="utf-8-sig") as source:
            script_text = source.read()

        parent, name = archive_path.rsplit("/", 1)
        group = handle.require_group(parent)
        group.create_dataset(
            name,
            data=script_text,
            dtype=h5py.string_dtype(encoding="utf-8"),
        )
def plot_release_recapture():
    
    df = data()  # All shots currently loaded in Lyse

    required = [
        "release_time",
        "release_recapture",
        "FluoAnalyser_tweez",
    ]

    if any(name not in df.columns for name in required):
        print("Missing release-recapture data in Lyse.")
        return None

    analyser = df["FluoAnalyser_tweez"]

    required_results = [
        "recapture_n_initial",
        "recapture_n_survived",
    ]

    if any(name not in analyser.columns for name in required_results):
        print("Missing recapture results.")
        return None

    # Read all previous shots.
    release_times = np.asarray(df["release_time"], dtype=float) * 1e6
    enabled = np.asarray(df["release_recapture"], dtype=bool)

    n_initial = np.asarray(analyser["recapture_n_initial"], dtype=float)
    n_survived = np.asarray(analyser["recapture_n_survived"], dtype=float)

    valid = (
        enabled
        & np.isfinite(release_times)
        & np.isfinite(n_initial)
        & np.isfinite(n_survived)
        & (n_initial > 0)
    )

    if not np.any(valid):
        print("No valid release-recapture data.")
        return None

    # Group repeated measurements at identical release times.
    unique_times = np.unique(release_times[valid])

    survival_values = []
    survival_errors = []

    for release_time in unique_times:

        mask = valid & np.isclose(
            release_times,
            release_time,
            rtol=0,
            atol=1e-6,
        )

        total_initial = np.sum(n_initial[mask])
        total_survived = np.sum(n_survived[mask])

        p = total_survived / total_initial

        # Binomial standard error.
        sem = np.sqrt(p * (1 - p) / total_initial)

        survival_values.append(p)
        survival_errors.append(sem)

    fig = plt.figure("Release and recapture", figsize=(9, 6))
    fig.clear()
    ax = fig.add_subplot(111)

    ax.errorbar(
        unique_times,
        survival_values,
        yerr=survival_errors,
        fmt="o-",
        capsize=4,
        markersize=6,
    )

    ax.set_xlabel("Release time (100us)")
    ax.set_ylabel("Recapture probability")
    ax.set_ylim(-0.05, 1.05)
    ax.set_title("Release-and-recapture survival")
    ax.grid(alpha=0.3)

    fig.tight_layout()

    return fig
def plot_diagnostic_images(image, background_mask_array, centers, background_value):
    
    fig, axes = plt.subplots(1, 2, figsize=(12, 5))

    # -------------------------------------------------
    # 1. Raw image
    # -------------------------------------------------
    axes[0].imshow(image, cmap="plasma", interpolation="nearest")
    axes[0].set_title("Raw image")
    axes[0].set_xlabel("x-axis (pixel)")
    axes[0].set_ylabel("y-axis (pixel)")

    # -------------------------------------------------
    # 2. Background region
    # -------------------------------------------------
    axes[1].imshow(image, cmap="plasma", interpolation="nearest")

    # Coordinates of excluded region
    cx, cy = BACKGROUND_CENTER
    r = BACKGROUND_RADIUS

    xmin = cx - r
    xmax = cx + r
    ymin = cy - r
    ymax = cy + r

    # Shade ONLY the excluded region
    axes[1].fill(
        [xmin, xmax, xmax, xmin],
        [ymin, ymin, ymax, ymax],
        color="red",
        alpha=0.35,
    )

    # Border around excluded region
    axes[1].plot(
        [xmin, xmax, xmax, xmin, xmin],
        [ymin, ymin, ymax, ymax, ymin],
        "r-",
        linewidth=2,
    )

    fig.colorbar(
        axes[0].images[0],
        ax=axes,
        label="Camera counts",
    )

    # Background center
    axes[1].plot(
        cx, cy,
        "wo",
        markersize=5,
    )

    axes[1].set_title(
        "Background calculation\n"
        "NORMAL = USED     RED = EXCLUDED"
    )
    axes[1].set_xlabel("x-axis (pixel)")
    axes[1].set_ylabel("y-axis (pixel)")

    fig.suptitle(
        f"Calculated background = {background_value:.3f} counts"
    )

    # fig.tight_layout()

    return fig

def plot_results(images, roi_sets, labels, centers_by_image, shapes_by_image, bg_centers):
    """One figure: shots in columns, views in rows, shared colour bar."""
    view_count = int(PLOT_FULL_IMAGES) + int(PLOT_MOSAICS)

    if view_count == 0:
        return None

    shot_count = len(images)
    plt.rcParams.update({
        "font.size": 10,
        "axes.titlesize": 11,
        "axes.labelsize": 10,
        "xtick.labelsize": 8,
        "ytick.labelsize": 8,
    })
    # fig = plt.figure(
    #     FIGURE_NAME,
    #     figsize=(8 * shot_count + 1, 4.5 * view_count),
    # )
    fig = plt.figure(
        figsize=(8 * shot_count + 1, 4.5 * view_count),
    )
    fig.clear()

    # Reserve a dedicated column for the shared colour bar.
    grid = fig.add_gridspec(
        view_count,
        shot_count + 1,
        width_ratios=[1] * shot_count + [0.045],
        left=0.08,
        right=0.94,
        bottom=0.09,
        top=0.93,
        wspace=0.28,
        hspace=0.32,
    )

    cmap = copy.copy(plt.cm.plasma)
    cmap.set_bad("white")
    norm = Normalize(vmin=VMIN, vmax=VMAX)

    mappable = None

    for column, (image, rois, label, centers, shape) in enumerate(
        zip(images, roi_sets, labels, centers_by_image, shapes_by_image)
    ):
        row = 0

        if PLOT_FULL_IMAGES:
            ax = fig.add_subplot(grid[row, column])

            mappable = ax.imshow(
                image,
                cmap=cmap,
                norm=norm,
                interpolation="nearest",
            )

            # Match the actual 5 x 5 pixel integration regions.
            rectangles = [
                Rectangle(
                    (
                        cx - TRAY + 0.5,
                        cy - TRAY + 0.5,
                    ),
                    2 * TRAY - 1,
                    2 * TRAY - 1,
                )
                for cx, cy in centers
            ]

            ax.add_collection(
                PatchCollection(
                    rectangles,
                    facecolors="none",
                    edgecolors="red",
                    linewidths=0.8,
                )
            )
            # Blue rectangles for background ROIs
            bg_rectangles = [
                Rectangle(
                    (
                        cx - TRAY + 0.5,
                        cy - TRAY + 0.5,
                    ),
                    2 * TRAY - 1,
                    2 * TRAY - 1,
                )
                for cx, cy in bg_centers
            ]

            ax.add_collection(
                PatchCollection(
                    bg_rectangles,
                    facecolors="none",
                    edgecolors="blue",
                    linewidths=0.8,
                )
            )
            height, width = image.shape
            xticks = np.linspace(0, width - 1, 5)
            yticks = np.linspace(0, height - 1, 5)

            ax.set_xticks(xticks)
            ax.set_xticklabels(
                [f"{x * EFFECTIVE_PIXEL_SIZE_UM:.1f}" for x in xticks]
            )

            ax.set_yticks(yticks)
            ax.set_yticklabels(
                [f"{y * EFFECTIVE_PIXEL_SIZE_UM:.1f}" for y in yticks]
            )

            ax.set_xlabel(r"y-axis ($\mu$m)")
            ax.set_ylabel(r"z-axis($\mu$m)")
            ax.set_title(f"{label}")
            row += 1

        if PLOT_MOSAICS:
            ax = fig.add_subplot(grid[row, column])

            mappable = ax.imshow(
                make_roi_mosaic(rois, *shape),
                cmap=cmap,
                norm=norm,
                interpolation="nearest",
            )

            ax.set_title(f"Tweezer ROIs - {label}")
            ax.set_xticks([])
            ax.set_yticks([])

    colorbar_ax = fig.add_subplot(grid[:, -1])
    fig.colorbar(
        mappable,
        cax=colorbar_ax,
        label="Background-subtracted camera counts",
    )

    return fig


def save_roi_integral_summary(save_result, integrals, suffix=""):
    """Save one scalar sum and mean per image for Lyse's shot table.

    Values are background-subtracted ROI integrals in camera-count units.
    The mean is the per-shot constituent of the multi-shot 2D heatmap.
    """
    values = np.asarray(integrals, dtype=np.float64)
    values = values[np.isfinite(values)]
    if values.size:
        total = float(np.sum(values))
        mean = float(np.mean(values))
    else:
        total = float("nan")
        mean = float("nan")

    save_result(f"total_roi_integral{suffix}", total)
    save_result(f"mean_roi_integral{suffix}", mean)


# ============================================================
# FAST HDF5 RESULT WRITES ON REANALYSIS
# ============================================================
def make_fast_result_writer(shot):
    """Preserve every existing Lyse scalar result and its column name.

    When a shot is marked "Not done", most result attributes already exist.
    h5py's attrs[name] = value deletes/recreates them; with hundreds of
    attributes this can be extremely slow and can enlarge the HDF5 file.
    attrs.modify() changes an existing attribute in place instead.

    New results and incompatible attribute types still use Lyse's normal
    save_result() API. All Lyse GUI updates are preserved for modified values.
    """
    group_name = shot.group
    if group_name is None:
        raise RuntimeError("Lyse Run has no default results group")

    group = shot.h5_file["results"][group_name]
    attrs = group.attrs

    # Lyse's save_result normally updates the live dataframe as well as HDF5.
    # Mirror that update for in-place modifications. If this Lyse version
    # lacks the internal update interface, fall back to the normal API.
    try:
        from lyse.utils import worker as lyse_worker
        from labscript_utils.properties import get_attribute
    except ImportError:
        lyse_worker = None

    if lyse_worker is None or not hasattr(lyse_worker, "_updated_data"):
        return shot.save_result

    if getattr(lyse_worker, "spinning_top", False):
        row_updates = lyse_worker._updated_data.setdefault(shot.h5_path, {})
    else:
        row_updates = None

    write_counts = {"modified": 0, "saved": 0}

    def save_result(name, value):
        if name in attrs:
            try:
                attrs.modify(name, value)
            except (TypeError, ValueError, KeyError, RuntimeError):
                # Handles result type changes safely, as Lyse normally does.
                shot.save_result(name, value)
                write_counts["saved"] += 1
            else:
                write_counts["modified"] += 1
                if row_updates is not None:
                    row_updates[(group_name, name)] = get_attribute(group, name)
        else:
            shot.save_result(name, value)
            write_counts["saved"] += 1

    save_result.write_counts = write_counts
    return save_result


# ============================================================
# ANALYSIS
# ============================================================

start = time.perf_counter()
# ============================================================
# TWEEZER ROI CENTERS
# ============================================================

centers = np.array(
    [
        (
            X0 + column * DX,
            Y0 + row * DY
        )
        for row in range(NROWS)
        for column in range(NCOLS)
    ],
    dtype=int,
)


# ============================================================
# BACKGROUND ROI CENTERS
# ============================================================

bg_centers = np.array(
    [
        (
            BG_X0 + column * BG_DX,
            BG_Y0 + row * BG_DY
        )
        for row in range(BG_NROWS)
        for column in range(BG_NCOLS)
    ],
    dtype=int,
)

print(f"Tweezer grid: {NROWS}x{NCOLS}")
print(f"Background grid: {BG_NROWS}x{BG_NCOLS}")

print(
    f"Background X: {bg_centers[:, 0].min()} "
    f"to {bg_centers[:, 0].max()}"
)

print(
    f"Background Y: {bg_centers[:, 1].min()} "
    f"to {bg_centers[:, 1].max()}"
)

# print(f"Background grid: {BG_NROWS}x{BG_NCOLS}")
# print(f"BG X range: {bg_centers[:, 0].min()} to {bg_centers[:, 0].max()}")
# Read shot metadata once.
metadata = data(path)
n_loop = int(metadata["n_loop"])
second_shot = bool(metadata["second_shot"])
third_shot = bool(metadata["third_shot"])
camera_roi = str(metadata["Orca_ROI"])

images = []
roi_sets = []
labels = []
centers_by_image = []
shapes_by_image = []

with Run(path).open("r+") as shot:
    # Save the ROI geometry used for this analysis.

    h5_open_time = time.perf_counter()
    save_result = make_fast_result_writer(shot)
    save_result("roi_nrows", NROWS)
    save_result("roi_ncols", NCOLS)
    save_result("roi_x0", X0)
    save_result("roi_y0", Y0)
    save_result("roi_dx", DX)
    save_result("roi_dy", DY)
    save_result("roi_tray", TRAY)

    first_image = load_image(shot, "TweezFluo", n_loop)

    first_mask = background_mask(
        first_image.shape,
        [BACKGROUND_CENTER],
        BACKGROUND_RADIUS,
    )

    first_background_pixels = first_image[first_mask]
    first_background = np.mean(first_background_pixels)

    if PLOT_RAW_IMAGE or PLOT_BACKGROUND_MASK:
            diagnostic_figure = plot_diagnostic_images(
        first_image,
        first_mask,
        centers,
        first_background,
    )


    # Save the actual background level separately.
    save_result("background_mean", first_background)

    # Preserve the original first-image full-frame crop.
    if camera_roi == "full":
        mot_x, mot_y = 23600, 841
        mot_radius = 50

        if (
            mot_x - mot_radius < 0
            or mot_y - mot_radius < 0
            or mot_x + mot_radius > first_image.shape[1]
            or mot_y + mot_radius > first_image.shape[0]
        ):
            raise ValueError("The configured full-frame MOT crop is invalid.")

        first_corrected = (
            first_image[
                mot_y - mot_radius:mot_y + mot_radius,
                mot_x - mot_radius:mot_x + mot_radius,
            ]
            - first_background
        )

        # Centers must be expressed relative to this cropped image.
        # The supplied centers do not fit a 100 x 100 crop, so
        # extract_rois() will report that instead of saving empty sums.

    elif camera_roi in ("mot", "tweez"):
        first_corrected = first_image - first_background

    else:
        raise ValueError(f"Unknown Orca_ROI setting: {camera_roi!r}")
    # Background ROI: same 5x5 integration as tweezers
    background_rois_first = extract_rois(first_corrected, bg_centers)

    background_integrals_first = background_rois_first.sum(
        axis=(1, 2), dtype=np.float64
    )

    for index, integral in enumerate(background_integrals_first, start=1):
        save_result(f"bg{index}_integral", float(integral))

    # Keep legacy result for compatibility
    save_result(
        "background_integral",
        float(np.mean(background_integrals_first))
    )
    first_rois = extract_rois(first_corrected, centers)
    first_integrals = first_rois.sum(axis=(1, 2))
    save_roi_integral_summary(save_result, first_integrals)
    # ------------------------------------------------------------
    # Binary occupation vector for image 1
    # 1 = atom present
    # 0 = empty
    # ------------------------------------------------------------

    first_occupancy = (
        first_integrals > ATOM_THRESHOLD_FIRST
    ).astype(np.uint8)


    # ============================================================
    # REARRANGEMENT VALIDITY CHECK
    # ============================================================

    n_atoms_first = int(np.sum(first_occupancy))

    # Read rearrangement setting from the HDF5 shot
    shot_globals = shot.get_globals()
    rearrangement_enabled = bool(
        shot_globals.get("rearrangement", False)
    )
    mj0_enabled = bool(shot_globals.get("MJ0_Spectroscopy", False))
    recapture_enabled = bool(shot_globals.get("release_recapture", False))
    # C++ skips sorting if the initial reservoir cannot fill the target.
    target_n = TARGET_ROWS * TARGET_COLS
    rearrangement_valid = (n_atoms_first >= target_n) if rearrangement_enabled else True
    use_target = rearrangement_enabled and rearrangement_valid
    # An insufficient reservoir leaves the initial hologram displayed.
    # Eligibility is inferred from IM1, NOT a confirmation from C++.
    if use_target:
        final_rows, final_cols = TARGET_ROWS, TARGET_COLS
        final_x0, final_y0 = TARGET_X0, TARGET_Y0
        final_dx, final_dy = TARGET_DX, TARGET_DY
    else:
        final_rows, final_cols = NROWS, NCOLS
        final_x0, final_y0 = X0, Y0
        final_dx, final_dy = DX, DY
    final_centers = np.array([(final_x0 + col * final_dx, final_y0 + row * final_dy)
                              for row in range(final_rows) for col in range(final_cols)], dtype=int)
    save_result("rearrangement_target_n", target_n if rearrangement_enabled else 0)
    save_result("rearrangement_target_geometry", int(use_target))

    # Save results for Multi_Analyser_36_tweez.py
    save_result("n_atoms_first", n_atoms_first)
    save_result("rearrangement_valid", int(rearrangement_valid))

    if rearrangement_enabled:
        print(
            f"Rearrangement valid: {rearrangement_valid} "
            f"({n_atoms_first}/{target_n} atoms)"
        )
        # Save individual first-image occupancy
    for index, occupied in enumerate(first_occupancy, start=1):
        save_result(
            f"tw{index}_occupied",
            int(occupied)
        )

    for index, integral in enumerate(first_integrals, start=1):
        save_result(f"tw{index}_integral", integral)

    images.append(first_corrected)
    roi_sets.append(first_rois)
    labels.append("First image")
    centers_by_image.append(centers)
    shapes_by_image.append((NROWS, NCOLS))

    def save_final_geometry(suffix):
        for name, value in (("nrows", final_rows), ("ncols", final_cols), ("x0", final_x0),
                            ("y0", final_y0), ("dx", final_dx), ("dy", final_dy), ("tray", TRAY)):
            save_result(f"roi_{name}{suffix}", value)

    if second_shot:
        second_image = load_image(shot, "second-shot", n_loop)
        save_final_geometry("_2nd")

        if camera_roi == "full":
            raise ValueError(
                "Second-shot analysis with Orca_ROI='full' needs "
                "explicit crop-relative tweezer coordinates."
            )

        if USE_SAME_BACKGROUND_MASK:
            if second_image.shape == first_image.shape:
                second_mask = first_mask
            else:
                second_mask = background_mask(
                    second_image.shape,
                    [BACKGROUND_CENTER],
                    BACKGROUND_RADIUS,
                )
        else:
            # Preserve the original second-shot exclusion regions.
            second_mask = background_mask(
                second_image.shape,
                final_centers,
                BACKGROUND_RADIUS,
            )

        if use_target:
            # Keep IM1 background calibration unchanged; exclude target PSFs from final BG.
            second_mask = second_mask & background_mask(second_image.shape, final_centers, TRAY + 2)
            if not np.any(second_mask):
                raise ValueError("No valid second-image background pixels")
        second_background = np.mean(second_image[second_mask])
        save_result("background_mean_2nd", second_background)

        # Corrected: use the SECOND image for this diagnostic.
        if second_image.shape[0] < 32 or second_image.shape[1] < 32:
            raise ValueError("Second image is too small for the test ROI.")


        second_corrected = second_image - second_background

        # Second shot
        background_rois_second = extract_rois(second_corrected, bg_centers)
        background_integrals_second = background_rois_second.sum(
            axis=(1, 2), dtype=np.float64
        )

        for index, integral in enumerate(background_integrals_second, start=1):
            save_result(f"bg{index}_integral_2nd", float(integral))

        save_result(
            "background_integral_2nd",
            float(np.mean(background_integrals_second))
        )
        second_rois = extract_rois(second_corrected, final_centers)
        second_integrals = second_rois.sum(axis=(1, 2))
        save_roi_integral_summary(save_result, second_integrals, "_2nd")
        # ------------------------------------------------------------
        # Binary occupation vector for image 2
        # ------------------------------------------------------------

        second_occupancy = (
            second_integrals > ATOM_THRESHOLD_SECOND
        ).astype(np.uint8)

        # Total occupied sites across all 36 analysis ROIs.
        save_result(
            "n_atoms_image2_total",
            int(np.sum(second_occupancy)),
        )

        # Final target count; -1 is an explicit not-attempted/non-target sentinel.
        n_target_occupied = int(second_occupancy.sum()) if use_target else -1
        save_result("n_atoms_image2_target", n_target_occupied)
        save_result("rearrangement_defect_free", int(use_target and n_target_occupied == target_n))
        if use_target:
            save_result("n_atoms_image2_4x4", -1)  # legacy metric not applicable
            print(f"Target filling: {n_target_occupied}/{target_n}")
        else:
            row_start = (NROWS - 4) // 2
            col_start = (NCOLS - 4) // 2
            old_target_indices = [row * NCOLS + col for row in range(row_start, row_start + 4)
                                  for col in range(col_start, col_start + 4)]
            save_result("n_atoms_image2_4x4", int(second_occupancy[old_target_indices].sum()))

        for index, occupied in enumerate(second_occupancy, start=1):
            save_result(
                f"tw{index}_occupied_2nd",
                int(occupied),
            )

        for index, integral in enumerate(second_integrals, start=1):
            save_result(f"tw{index}_integral_2nd", integral)
        print("Second-shot occupancy:")
        print(second_occupancy)


        # ------------------------------------------------------------
        # Conditional survival:
        #
        # P(atom in image 2 | atom in image 1)
        # ------------------------------------------------------------

        initially_loaded = first_occupancy == 1

        n_initial = np.count_nonzero(initially_loaded)

        # No same-index IM1->IM2 survival when rearrangement was requested.
        if not rearrangement_enabled and n_initial > 0:

            survived = (
                (first_occupancy == 1)
                & (second_occupancy == 1)
            )

            n_survived = np.count_nonzero(survived)

            conditional_survival = (
                n_survived / n_initial
            )

        else:

            n_survived = 0
            conditional_survival = np.nan


        if mj0_enabled and not rearrangement_enabled:
            print(
                f"MJ0 conditional survival: "
                f"{n_survived}/{n_initial} "
                f"= {conditional_survival:.4f}"
            )

        # Save results
        save_result("mj0_n_initial", int(n_initial))
        save_result("mj0_n_survived", int(n_survived))
        save_result(
            "mj0_conditional_survival",
            conditional_survival,
        )

        # Always include the second image
        images.append(second_corrected)
        roi_sets.append(second_rois)
        labels.append(f"Second image ({final_rows}x{final_cols})" + (" — insufficient reservoir" if rearrangement_enabled and not use_target else ""))
        centers_by_image.append(final_centers)
        shapes_by_image.append((final_rows, final_cols))


    if third_shot:
        third_image = load_image(shot, "third-shot", n_loop)
        save_final_geometry("_3rd")

        if camera_roi == "full":
            raise ValueError(
                "third-shot analysis with Orca_ROI='full' needs "
                "explicit crop-relative tweezer coordinates."
            )

        if USE_SAME_BACKGROUND_MASK:
            if third_image.shape == first_image.shape:
                third_mask = first_mask
            else:
                third_mask = background_mask(
                    third_image.shape,
                    [BACKGROUND_CENTER],
                    BACKGROUND_RADIUS,
                )
        else:
            # Preserve the original third-shot exclusion regions.
            third_mask = background_mask(
                third_image.shape,
                final_centers,
                BACKGROUND_RADIUS,
            )

        if use_target:
            third_mask = third_mask & background_mask(third_image.shape, final_centers, TRAY + 2)
            if not np.any(third_mask):
                raise ValueError("No valid third-image background pixels")
        third_background = np.mean(third_image[third_mask])
        save_result("background_mean_3rd", third_background)

        # Corrected: use the THIRD image for this diagnostic.
        if third_image.shape[0] < 32 or third_image.shape[1] < 32:
            raise ValueError("Third image is too small for the test ROI.")

        third_corrected = third_image - third_background

        # Third shot: same background grid as first and second shots
        background_rois_third = extract_rois(third_corrected, bg_centers)

        background_integrals_third = background_rois_third.sum(
            axis=(1, 2), dtype=np.float64
        )

        for index, integral in enumerate(background_integrals_third, start=1):
            save_result(f"bg{index}_integral_3rd", float(integral))

        # Keep legacy result for compatibility
        save_result(
            "background_integral_3rd",
            float(np.mean(background_integrals_third))
        )

        third_rois = extract_rois(third_corrected, final_centers)
        third_integrals = third_rois.sum(axis=(1, 2))
        save_roi_integral_summary(save_result, third_integrals, "_3rd")

        # ------------------------------------------------------------
        # Binary occupancy vector for Image 3
        # ------------------------------------------------------------
        third_occupancy = (
            third_integrals > ATOM_THRESHOLD_THIRD
        ).astype(np.uint8)

        save_result("n_atoms_image3_target", int(third_occupancy.sum()) if use_target else -1)
        print("Third-shot occupancy:")
        print(third_occupancy)

        for index, occupied in enumerate(third_occupancy, start=1):
            save_result(
                f"tw{index}_occupied_3rd",
                int(occupied),
            )

        for index, integral in enumerate(third_integrals, start=1):
            save_result(f"tw{index}_integral_3rd", integral)

        # ------------------------------------------------------------
        # Release-and-recapture: Image 2 -> Image 3
        # Same calculation as MJ0, shifted by one image.
        # ------------------------------------------------------------
        if second_shot:

            initially_loaded = second_occupancy == 1

            n_initial = np.count_nonzero(initially_loaded)

            if n_initial > 0:
                survived = (
                    (second_occupancy == 1)
                    & (third_occupancy == 1)
                )

                n_survived = np.count_nonzero(survived)
                conditional_survival = n_survived / n_initial

            else:
                n_survived = 0
                conditional_survival = np.nan

            if recapture_enabled:
                print(
                    f"Recapture conditional survival: "
                    f"{n_survived}/{n_initial} "
                    f"= {conditional_survival:.4f}"
                )

            save_result("recapture_n_initial", int(n_initial))
            save_result("recapture_n_survived", int(n_survived))
            save_result(
                "recapture_conditional_survival",
                conditional_survival,
            )

        images.append(third_corrected)
        roi_sets.append(third_rois)
        labels.append(f"Third image ({final_rows}x{final_cols})")
        centers_by_image.append(final_centers)
        shapes_by_image.append((final_rows, final_cols))
    if hasattr(save_result, "write_counts"):
        counts = save_result.write_counts
        print(
            f"HDF5 RESULTS: {counts['modified']} fast in-place updates, "
            f"{counts['saved']} normal saves",
            flush=True,
        )
    print(
        f"HDF5 OPEN DURATION: "
        f"{time.perf_counter() - h5_open_time:.2f} seconds",
        flush=True
    )
analysis_finished = time.perf_counter()

# Archive only once, after closing the analysis file handle.
if SAVE_SCRIPT:
    save_script_copy(path)

archive_finished = time.perf_counter()

figure = plot_results(images, roi_sets, labels, centers_by_image, shapes_by_image, bg_centers)

if SAVE_PLOT and figure is not None:
    timestamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    output_path = os.path.join(
        os.path.dirname(path),
        f"{timestamp}_tweezer_analysis.png",
    )
    figure.savefig(output_path, dpi=120)

finished = time.perf_counter()

print(
    f"Analysis + result saving: {analysis_finished - start:.3f} s | "
    f"Script archive: {archive_finished - analysis_finished:.3f} s | "
    f"Plot setup/save: {finished - archive_finished:.3f} s | "
    f"Total: {finished - start:.3f} s"
)

# Lyse handles displaying the figure.
# Its subsequent GUI rendering time is not included above.
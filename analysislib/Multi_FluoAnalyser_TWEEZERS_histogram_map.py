"""Lyse multishot routine for comparing three tweezer fluorescence images.

Add this script under Multishot Analysis and run FluoAnalyser_tweez first.
Set SCAN_PARAMS to your actual Runmanager global names in the desired order.
Lyse supplies the loaded shots and displays all parameter rows in one figure.
"""

from difflib import get_close_matches
from math import ceil, floor
from ntpath import basename
from pathlib import Path
import re
from textwrap import fill

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from matplotlib.colors import Normalize
from matplotlib.ticker import FixedLocator, FuncFormatter, Locator


# Its order controls which values appear on the left of the plot.
SCAN_PARAMS = [
    "ImagingTweez_Frq",  # Blue DDS frequency in the tweezer branch with beam_imaging="abs".
    "ImagingFluo_SetPoint",
    "SisyphusImg_Frq",
    "SisyphusImg_SetPoint",
]

# Ascending sort, starting with the first listed key. Use [] for Lyse order.
# Example: ["SisyphusImg_Frq", "ImagingTweez_Frq"] sorts blue frequency within each red frequency.
SORT_BY = ["SisyphusImg_SetPoint"]

N_BINS = 25  # Horizontal fluorescence bins. Each loaded shot gets a row.
PHOTONS_PER_COUNT = None  # Set a calibrated factor to convert ORCA counts to photons.
SAVE_OUTPUTS = False  # Save a PDF and row lookup CSV in a subfolder of the scan folder.


ANALYSER_GROUP = "FluoAnalyser_tweez"
IMAGE_RESULTS = (("", None), ("_2nd", "second_shot"), ("_3rd", "third_shot"))
FIGURE_NUMBER = 250  # Keep the same Lyse figure on every refresh.


def global_column(dataframe, name):
    """Read a scalar global from a Lyse dataframe with padded MultiIndex columns."""
    try:
        column = dataframe[name]
    except KeyError:
        names = dataframe.columns.get_level_values(0).unique().astype(str)
        matches = get_close_matches(name, names, n=5, cutoff=0.45)
        suggestions = f" Similar columns: {', '.join(matches)}." if matches else ""
        raise KeyError(
            f"Runmanager global {name!r} is missing from this scan. "
            f"Check SCAN_PARAMS against the names in Lyse.{suggestions}"
        ) from None
    if isinstance(column, pd.DataFrame):
        if column.shape[1] != 1:
            raise ValueError(f"Expected a scalar Lyse column for {name!r}.")
        column = column.iloc[:, 0]
    return column


def optional_image_enabled(value):
    if pd.isna(value):
        return False
    if isinstance(value, bytes):
        value = value.decode()
    if isinstance(value, str):
        value = value.strip().lower()
        if value in ("true", "1", "1.0"):
            return True
        if value in ("false", "0", "0.0", ""):
            return False
    elif value in (0, 1):
        return bool(value)
    raise ValueError(f"Unrecognized image-enable value: {value!r}.")


def image_integrals(dataframe):
    """Read the common ROI grid, allowing images or entire shots to be missing."""
    if ANALYSER_GROUP in dataframe:
        results = dataframe[ANALYSER_GROUP].copy()
        if isinstance(results.columns, pd.MultiIndex):
            results.columns = results.columns.get_level_values(0)
    else:
        results = pd.DataFrame(index=dataframe.index)

    indices = sorted({
        int(match.group(1))
        for name in results.columns
        if (match := re.fullmatch(r"tw(\d+)_integral(?:_2nd|_3rd)?", str(name)))
    })
    if not indices:
        print("No tweezer integrals yet. Run FluoAnalyser_tweez to fill the gray rows.")
    if indices != list(range(1, len(indices) + 1)):
        raise ValueError("Tweezer integral columns must be numbered consecutively from 1.")
    counts_by_image, enabled_by_image = [], []
    for suffix, flag in IMAGE_RESULTS:
        columns = [f"tw{i}_integral{suffix}" for i in indices]
        counts = (results.reindex(columns=columns)
                  .apply(pd.to_numeric, errors="coerce")
                  .to_numpy(dtype=float, na_value=np.nan, copy=True))
        enabled = np.ones(len(dataframe), dtype=bool)
        if flag is not None and flag in dataframe.columns:
            enabled = global_column(dataframe, flag).map(optional_image_enabled).to_numpy(dtype=bool)
        counts_by_image.append(counts)
        enabled_by_image.append(enabled)
    return counts_by_image, enabled_by_image


def histogram_data(dataframe, parameters):
    if dataframe.empty:
        raise ValueError("Load the shots from the scan into Lyse first.")
    if not parameters or len(set(parameters)) != len(parameters):
        raise ValueError("SCAN_PARAMS must list one or more distinct Runmanager globals.")
    if not isinstance(N_BINS, int) or N_BINS < 2:
        raise ValueError("N_BINS must be an integer of at least 2.")

    values = pd.DataFrame({
        name: pd.to_numeric(global_column(dataframe, name), errors="coerce")
        .to_numpy(dtype=float, na_value=np.nan)
        for name in parameters
    })
    unknown_sort_keys = [key for key in SORT_BY if key not in values.columns]
    if unknown_sort_keys:
        raise ValueError(f"Add the SORT_BY keys to SCAN_PARAMS: {unknown_sort_keys}.")

    # The same position array reorders metadata, file paths and all images.
    positions = np.arange(len(dataframe))
    for key in reversed(SORT_BY):
        positions = (values.iloc[positions].sort_values(key, kind="stable", na_position="last")
                     .index.to_numpy())
    print(f"Scan coverage: {len(positions)} loaded shots, one row per shot.")
    print("Row order: " + (" → ".join(SORT_BY) if SORT_BY else "Lyse shot order"))

    counts_by_image, enabled_by_image = image_integrals(dataframe)
    counts_by_image = [counts[positions] for counts in counts_by_image]
    valid_by_image = []
    for number, (counts, enabled) in enumerate(zip(counts_by_image, enabled_by_image), start=1):
        enabled = enabled[positions]
        complete = (counts.shape[1] > 0) & np.isfinite(counts).all(axis=1)
        missing = int(np.count_nonzero(enabled & ~complete))
        if missing:
            print(f"Image {number}: incomplete ROI results in {missing} of {int(enabled.sum())} "
                  "eligible shots. "
                  "Re-run FluoAnalyser_tweez if those images were acquired.")
        valid = enabled & complete
        valid_by_image.append(valid)
        print(f"Image {number}: using {int(valid.sum())}/{len(positions)} shots.")

    if PHOTONS_PER_COUNT is not None:
        if not np.isfinite(PHOTONS_PER_COUNT) or PHOTONS_PER_COUNT <= 0:
            raise ValueError("PHOTONS_PER_COUNT must be positive, or None.")
        counts_by_image = [counts * PHOTONS_PER_COUNT for counts in counts_by_image]

    usable = [counts[valid] for counts, valid in zip(counts_by_image, valid_by_image)
              if valid.any()]
    low = min((float(counts.min()) for counts in usable), default=0.0)
    high = max((float(counts.max()) for counts in usable), default=1.0)
    if low == high:
        padding = max(0.5, abs(low) * 1e-6)
        low, high = low - padding, high + padding
    edges = np.linspace(low, high, N_BINS + 1)
    rows = values.iloc[positions].reset_index(drop=True).copy()
    rows.insert(0, "row", np.arange(1, len(positions) + 1))
    rows.insert(1, "lyse_row", positions + 1)
    if "filepath" in dataframe:
        rows["filepath"] = global_column(dataframe, "filepath").iloc[positions].to_numpy()
        rows["source_file"] = rows["filepath"].map(
            lambda path: basename(str(path)) if pd.notna(path) else ""
        )
        rows[["source_date", "sequence_number"]] = rows["source_file"].str.extract(
            r"^(\d{4}-\d{2}-\d{2})_(\d+)(?:_|\.|$)"
        )
    fractions = np.full((len(IMAGE_RESULTS), len(positions), N_BINS), np.nan)
    for i, (counts, valid) in enumerate(zip(counts_by_image, valid_by_image)):
        suffix = "" if i == 0 else f"_image{i + 1}"
        rows[f"shots{suffix}"] = valid.astype(int)
        rows[f"roi_counts{suffix}"] = valid.astype(int) * counts.shape[1]
        for j in np.flatnonzero(valid):
            histogram, _ = np.histogram(counts[j], bins=edges)
            fractions[i, j] = histogram / counts.shape[1]

    with_data = int(np.count_nonzero(np.isfinite(fractions).any(axis=(0, 2))))
    print(f"Histogram map: {len(rows)} rows plotted, {with_data} with image data.")
    return rows, fractions, edges, positions


def row_labels(rows, parameters):
    return [
        f"{number}: " + ", ".join(f"{value:.12g}" if np.isfinite(value) else "—"
                                  for value in values)
        for number, values in enumerate(
            rows[list(parameters)].itertuples(index=False, name=None), start=1
        )
    ]


def source_summary(rows):
    if "source_date" not in rows:
        return "Source date and sequence unavailable"
    sources = rows[["source_date", "sequence_number"]].dropna().drop_duplicates()
    by_date = []
    for date, matching in sources.groupby("source_date", sort=True):
        sequences = sorted(matching["sequence_number"], key=int)
        label = "sequence" if len(sequences) == 1 else "sequences"
        by_date.append(f"{date} | {label} {', '.join(sequences)}")
    unknown = int(rows["source_date"].isna().sum())
    if unknown:
        by_date.append(f"Unparsed shot filenames ({unknown})")
    return fill("  •  ".join(by_date), width=112)


class ScanRowLocator(Locator):
    """Label integer rows within the current view without overlapping text."""

    def __init__(self, row_count):
        self.row_count = row_count

    def __call__(self):
        lower, upper = sorted(self.axis.get_view_interval())
        first = max(0, ceil(lower))
        last = min(self.row_count - 1, floor(upper))
        visible = last - first + 1
        if visible <= 0:
            return []
        label_capacity = max(2, int(self.axis.get_tick_space()))
        return np.rint(np.linspace(first, last, min(visible, label_capacity)))


def plot_histogram_map(rows, fractions, edges, parameters):
    labels = row_labels(rows, parameters)
    nrows = len(rows)
    finite_fractions = fractions[np.isfinite(fractions)]
    norm = Normalize(vmin=0.0, vmax=float(finite_fractions.max()) if finite_fractions.size else 1.0)
    cmap = plt.get_cmap("viridis").copy()
    cmap.set_bad("#e5e5e5")
    unit = "photons" if PHOTONS_PER_COUNT is not None else "camera counts"
    fig = plt.figure(FIGURE_NUMBER)
    fig.clear()
    # Fit the entire Y range in a normal window, even while the scan grows.
    fig.set_size_inches(16, min(8.0, max(3.2, 2.0 + 0.16 * nrows)))
    fig.set_constrained_layout(True)
    axes = fig.subplots(1, len(IMAGE_RESULTS), sharex=True, sharey=True)

    def cursor_position(x, y):
        fluorescence = f"{x:.5g} {unit}"
        if -0.5 <= y < nrows - 0.5:
            index = floor(y + 0.5)
            source = rows["source_file"].iat[index] if "source_file" in rows else ""
            return f"{fluorescence} | row {index + 1}/{nrows} ({labels[index]})" + (
                f" | {source}" if source else ""
            )
        return fluorescence

    for number, (ax, values) in enumerate(zip(axes, fractions), start=1):
        panel = np.ma.masked_invalid(values)
        image = ax.imshow(
            panel,
            aspect="auto", origin="upper", interpolation="nearest",
            extent=(edges[0], edges[-1], nrows - 0.5, -0.5),
            cmap=cmap, norm=norm,
        )
        ax.set_title(f"Image {number}")
        ax.format_coord = cursor_position
        if panel.count() == 0:
            ax.text(0.5, 0.5, "No complete image data", ha="center", va="center",
                    transform=ax.transAxes, color="0.25")
    left = axes[0]
    left.set_ylim(nrows - 0.5, -0.5)
    left.yaxis.set_major_locator(ScanRowLocator(nrows))
    left.yaxis.set_major_formatter(FuncFormatter(lambda row, _: labels[int(row)]))
    left.tick_params(axis="y", labelsize=8)
    left.set_ylabel("Parameter values (zoom for every label)")
    fig.supxlabel(f"Background-subtracted fluorescence per tweezer ({unit})")
    title = f"Tweezer fluorescence histogram map | {nrows} shots"
    sort_title = "Sorted by " + " → ".join(SORT_BY) if SORT_BY else "Lyse shot order"
    fig.suptitle("\n".join((title, source_summary(rows), sort_title, ", ".join(parameters))),
                 fontsize=11)
    fig.colorbar(image, ax=axes.tolist(), label="Fraction of tweezer samples per bin")
    return fig


def save_full_map(figure, path, row_count):
    """Export every label on one page, then restore the live view."""
    axis = figure.axes[0].yaxis
    locator = axis.get_major_locator()
    width, height = figure.get_size_inches()
    try:
        figure.set_size_inches(width, max(height, 2.0 + 0.13 * row_count), forward=False)
        axis.set_major_locator(FixedLocator(np.arange(row_count)))
        figure.savefig(path)
    finally:
        axis.set_major_locator(locator)
        figure.set_size_inches(width, height, forward=False)


def analyze_dataframe(dataframe):
    parameters = tuple(SCAN_PARAMS)
    rows, fractions, edges, _ = histogram_data(dataframe, parameters)
    figure = plot_histogram_map(rows, fractions, edges, parameters)
    if SAVE_OUTPUTS:
        last_path = str(global_column(dataframe, "filepath").iloc[-1])
        folder = Path(last_path).parent / "analysis"
        folder.mkdir(parents=True, exist_ok=True)
        stem = folder / "tweezer_histogram_map"
        rows.to_csv(stem.with_suffix(".csv"), index=False)
        save_full_map(figure, stem.with_suffix(".pdf"), len(rows))
        print(f"Saved {stem}.pdf and {stem}.csv")
    return [figure]


if __name__ == "__main__":
    from lyse import data

    analyze_dataframe(data())

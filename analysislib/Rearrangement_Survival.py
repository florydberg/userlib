import h5py
import numpy as np
import matplotlib.pyplot as plt
from pathlib import Path
import pandas as pd

# ============================================================
# SETTINGS
# ============================================================

TARGET_INDICES = np.array([7, 8, 9, 10, 13, 14, 15, 16,
                           19, 20, 21, 22, 25, 26, 27, 28], dtype=int)
RESULT_GROUP = "results/FluoAnalyser_tweez"
MIN_INITIAL_ATOMS = 16
SAVE_PLOTS = False

# Analyze ALL shots currently loaded in Lyse, across any folders.
from lyse import data

lyse_df = data()
if lyse_df.empty:
    raise RuntimeError("No shots are currently loaded in Lyse.")

if "filepath" in lyse_df.columns:
    paths = lyse_df["filepath"].tolist()
elif "filepath" in lyse_df.index.names:
    paths = lyse_df.index.get_level_values("filepath").tolist()
else:
    paths = lyse_df.index.tolist()

# A Lyse MultiIndex may contain (filepath, other_index_fields).
files = []
for entry in paths:
    candidate = entry[0] if isinstance(entry, tuple) else entry
    file = Path(str(candidate))
    if file.suffix.lower() == ".h5" and file.exists():
        files.append(file)

# Avoid counting the same HDF5 shot more than once.
lyse_rows = len(lyse_df)
paths_found = len(files)
files = list(dict.fromkeys(files))
print(f"Lyse rows: {lyse_rows} | HDF5 paths found: {paths_found} | Unique paths: {len(files)}")
if not files:
    raise RuntimeError("No accessible HDF5 files found in the current Lyse table.")

print(f"Analyzing {len(files)} HDF5 shots currently in Lyse (all folders).")
OUTPUT_DIR = files[-1].parent  # Save plots beside the last path in the table.
total_files = len(files)
analyzed_shots = 0
invalid_shots = 0
missing_shots = 0

shot_numbers = []
shot_labels = []
n_initial = []
n_second = []
second_sites = []

# Only shots with a complete Image 3 are added to these arrays.
third_shot_numbers = []
third_second_sites = []
third_sites = []

required = ["n_atoms_first", "rearrangement_valid"]
required += [f"tw{i+1}_occupied_2nd" for i in TARGET_INDICES]
third_keys = [f"tw{i+1}_occupied_3rd" for i in TARGET_INDICES]

for file in files:
    try:
        with h5py.File(file, "r") as f:
            if RESULT_GROUP not in f:
                missing_shots += 1
                continue

            attrs = f[RESULT_GROUP].attrs
            if any(key not in attrs for key in required):
                missing_shots += 1
                continue

            initial_atoms = int(attrs["n_atoms_first"])
            rearrangement_valid = int(attrs["rearrangement_valid"]) == 1

            second = np.array(
                [int(attrs[key]) for key in required[2:]], dtype=np.uint8
            )
            if not np.all(second <= 1):
                missing_shots += 1
                continue

            analyzed_shots += 1
            if initial_atoms < MIN_INITIAL_ATOMS or not rearrangement_valid:
                invalid_shots += 1
                continue

            try:
                shot_number = int(file.stem.split("_")[-1])
            except ValueError:
                shot_number = len(shot_numbers)

            shot_numbers.append(shot_number)
            shot_labels.append(str(file))
            n_initial.append(initial_atoms)
            n_second.append(int(second.sum()))
            second_sites.append(second)

            # Optional: only include a third image when all 16 results exist.
            if all(key in attrs for key in third_keys):
                third = np.array(
                    [int(attrs[key]) for key in third_keys], dtype=np.uint8
                )
                if np.all(third <= 1):
                    third_shot_numbers.append(shot_number)
                    third_second_sites.append(second)
                    third_sites.append(third)

    except (OSError, KeyError, ValueError, TypeError) as error:
        missing_shots += 1
        print(f"Skipping unreadable shot {file.name}: {error}")

print("\n===== REARRANGEMENT SHOT SUMMARY =====")
print(f"Files found: {total_files}")
print(f"Analyzed shots (Image 2 present): {analyzed_shots}")
print(f"Invalid (<16 atoms or invalid flag): {invalid_shots}")
print(f"Missing/incomplete Image 2 shots: {missing_shots}")
print(f"Valid shots with Image 3: {len(third_sites)}")

if not n_second:
    print("No valid rearrangement shots available yet.")
else:
    shot_numbers = np.asarray(shot_numbers)
    shot_labels = np.asarray(shot_labels)
    n_initial = np.asarray(n_initial)
    n_second = np.asarray(n_second)
    second_sites = np.asarray(second_sites)

    # Sort by the original Lyse file order; filenames from different folders
    # may reuse the same numeric shot number.
    order = np.arange(len(shot_numbers))
    shot_numbers = shot_numbers[order]
    shot_labels = shot_labels[order]
    n_initial = n_initial[order]
    n_second = n_second[order]
    second_sites = second_sites[order]

    n_valid = len(n_second)
    filling = n_second / 16.0
    defect_free = n_second == 16
    defect_free_probability = np.mean(defect_free)
    site_filling = np.mean(second_sites, axis=0).reshape(4, 4)

    csv_data = {
        "shot_number": shot_numbers,
        "filepath": shot_labels,
        "initial_atoms": n_initial,
        "final_atoms_4x4": n_second,
        "filling_percent": 100 * filling,
        "defect_free": defect_free,
    }

    # Include the occupancy of each target tweezer.
    for column, site_index in enumerate(TARGET_INDICES):
        csv_data[f"tw{site_index + 1}_occupied_2nd"] = second_sites[:, column]

    csv_path = OUTPUT_DIR / "rearrangement_per_shot.csv"
    pd.DataFrame(csv_data).to_csv(csv_path, index=False)

    print(f"Saved per-shot results: {csv_path}")
    print("\n===== REARRANGEMENT RESULTS =====")
    print(f"Valid shots: {n_valid}")
    print(f"Total Lyse rows: {lyse_rows}; unique accessible HDF5 files: {total_files}")
    print(f"Excluded from fidelity plot: {total_files - n_valid} "
          f"(invalid: {invalid_shots}, missing: {missing_shots})")
    print(f"Mean initial atoms: {np.mean(n_initial):.2f}/36")
    print(f"Mean final atoms: {np.mean(n_second):.2f}/16")
    print(f"Mean 4x4 filling: {100*np.mean(filling):.2f}%")
    print(f"Defect-free shots: {np.sum(defect_free)}/{n_valid}")
    print(f"Defect-free probability: {100*defect_free_probability:.2f}%")

    site_survival = None
    if third_sites:
        third_shot_numbers = np.asarray(third_shot_numbers)
        third_second_sites = np.asarray(third_second_sites)
        third_sites = np.asarray(third_sites)
        third_order = np.argsort(third_shot_numbers)
        third_second_sites = third_second_sites[third_order]
        third_sites = third_sites[third_order]

        survived_sites = (third_second_sites == 1) & (third_sites == 1)
        total_occupied_image2 = int(third_second_sites.sum())
        total_survived = int(survived_sites.sum())
        retention = (
            total_survived / total_occupied_image2
            if total_occupied_image2 > 0 else np.nan
        )
        site_initial = third_second_sites.sum(axis=0)
        site_survived = survived_sites.sum(axis=0)
        site_survival = np.divide(
            site_survived, site_initial,
            out=np.full(16, np.nan),
            where=site_initial > 0,
        ).reshape(4, 4)
        print(f"Image 2 -> 3 survival ({len(third_sites)} shots): "
              f"{total_survived}/{total_occupied_image2} = "
              f"{100*retention:.2f}%")
    else:
        print("Image 3 not available: skipping Image 2 -> 3 survival.")

    # ============================================================
    # PLOTS
    # ============================================================

    fig1, ax1 = plt.subplots(figsize=(8, 5))
    ax1.hist(n_second, bins=np.arange(-0.5, 17.5, 1), edgecolor="black")
    ax1.set_xlabel("Number of atoms in final 4x4")
    ax1.set_ylabel("Number of shots")
    ax1.set_title(f"Rearrangement atom distribution (N={n_valid})")
    ax1.set_xticks(range(17))
    ax1.grid(alpha=0.3)
    fig1.tight_layout()

    fig2, ax2 = plt.subplots(figsize=(8, 5))
    cumulative = np.cumsum(defect_free) / np.arange(1, n_valid + 1)
    ax2.plot(np.arange(1, n_valid + 1), cumulative * 100, linewidth=2)
    ax2.axhline(
        100 * defect_free_probability, linestyle="--", color="red",
        label=f"Final: {100*defect_free_probability:.2f}%"
    )
    ax2.set_xlabel("Valid rearrangement shot ")
    ax2.set_ylabel("Cumulative defect-free probability (%)")
    ax2.set_title("4x4 defect-free rearrangement probability")
    ax2.set_ylim(0, 105)
    ax2.legend()
    ax2.grid(alpha=0.3)
    fig2.tight_layout()

    fig3, ax3 = plt.subplots(figsize=(10, 5))
    ax3.plot(np.arange(1, n_valid + 1), filling * 100, ".-", markersize=4, linewidth=0.8)
    ax3.axhline(
        100 * np.mean(filling), color="red", linestyle="--",
        label=f"Mean filling: {100*np.mean(filling):.2f}%"
    )
    ax3.set_xlabel("Valid rearrangement shot")
    ax3.set_ylabel("4x4 filling (%)")
    ax3.set_title("Rearrangement filling versus shot")
    ax3.set_ylim(0, 105)
    ax3.legend()
    ax3.grid(alpha=0.3)
    fig3.tight_layout()

    # Show one heatmap with two images, two heatmaps when Image 3 exists.
    maps = [(site_filling, "Image 2: 4x4 filling")]
    if site_survival is not None:
        maps.append((site_survival, "Image 2 -> 3 site survival"))

    fig4, axes = plt.subplots(1, len(maps), figsize=(6 * len(maps), 5),
                             squeeze=False)
    for ax, (values, title) in zip(axes[0], maps):
        im = ax.imshow(values, vmin=0, vmax=1, cmap="viridis")
        ax.set_title(title)
        for row in range(4):
            for col in range(4):
                value = values[row, col]
                label = f"{100*value:.1f}%" if np.isfinite(value) else "N/A"
                ax.text(col, row, label, ha="center", va="center",
                        color="white" if not np.isfinite(value) or value < 0.5
                        else "black")
        ax.set_xticks(range(4))
        ax.set_yticks(range(4))
        ax.set_xlabel("Column")
        ax.set_ylabel("Row")
        fig4.colorbar(im, ax=ax, label="Probability")
    fig4.tight_layout()
        # Identify the experimental datasets used in these plots.
    plot_paths = pd.Series(shot_labels, dtype=str)

    dataset_numbers = (
        plot_paths.str.extract(r"_(\d{4})_")[0]
        .dropna()
        .astype(int)
    )

    dataset_ids = sorted(dataset_numbers.unique())

    if not dataset_ids:
        dataset_label = "loaded dataset"
    elif len(dataset_ids) == 1:
        dataset_label = f"dataset {dataset_ids[0]:04d}"
    else:
        dataset_label = "datasets " + ", ".join(
            f"{number:04d}" for number in dataset_ids
        )

    dates = sorted({
        Path(p).name[:10]
        for p in shot_labels
    })

    plot_label = f"{', '.join(dates)} | {dataset_label}"

    for fig in (fig1, fig2, fig3, fig4):
        fig.suptitle(plot_label, fontsize=11)
        fig.tight_layout(rect=(0, 0, 1, 0.94))
    if SAVE_PLOTS:
        for fig, filename in [
            (fig1, "rearrangement_atom_distribution.png"),
            (fig2, "rearrangement_defect_free.png"),
            (fig3, "rearrangement_filling_vs_shot.png"),
            (fig4, "rearrangement_site_filling_survival.png"),
        ]:
            output_path = OUTPUT_DIR / filename
            fig.savefig(output_path, dpi=200, bbox_inches="tight")
            print(f"Saved: {output_path}")

    plt.show()

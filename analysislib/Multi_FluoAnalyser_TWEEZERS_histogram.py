from lyse import *
from pylab import *
import csv
import runmanager
from runmanager.remote import *
import numpy as np
import math
from scipy.optimize import curve_fit, least_squares
from scipy.stats import poisson
import numpy as np
import matplotlib.pyplot as plt
import datetime, time
# import seaborn as sns
import pandas as pd
from scipy.special import erf
import re
from ntpath import basename
from textwrap import fill

ts=time.time()
dt=datetime.datetime.now().date()
dtf = datetime.datetime.now()
show_tweezer_histograms = False

duo=0
saturation_conversion=False
saving_plots=True
saving_location=True
saving_data=True
# None: detect from shot settings and saved results. False: hide this image.
# True: require this image (raises an explanatory error if results are missing).
second_shot = None
third_shot = None
MEAN_IMAGE = False

# ---------------- Settings ----------------
nbin = 150

# ORCA calibration at 461 nm (background-corrected camera ADU).
# 0.11 photoelectrons / ADU, 0.85 photoelectrons / incident photon.
CAMERA_ELECTRONS_PER_ADU = 0.11
CAMERA_QE_461 = 0.85
PHOTONS_PER_ADU = CAMERA_ELECTRONS_PER_ADU / CAMERA_QE_461
PHOTON_AXIS_LABEL = "Background-corrected photons at camera sensor"


def adu_to_photons(values):
    """Estimate incident sensor photons from background-subtracted ADU.

    This is not the number of photons emitted by the atom. The optical
    collection and transmission efficiencies are deliberately not included.
    Negative background fluctuations are retained, not clipped or rounded.
    """
    return np.asarray(values, dtype=float) * PHOTONS_PER_ADU


# Occupancy thresholds below remain in ADU, matching FluoAnalyser_tweez.

threshold_first = 200# Match FluoAnalyser_tweez.ATOM_THRESHOLD_FIRST
upper_threshold_first = 2000  # Legacy window bound; not used for occupied fraction

threshold_second = threshold_first  # Match FluoAnalyser_tweez.ATOM_THRESHOLD_SECOND
upper_threshold_second = 2000  # Legacy window bound; not used for occupied fraction

threshold_third = threshold_first  # Match FluoAnalyser_tweez.ATOM_THRESHOLD_THIRD
upper_threshold_third = 2000  # Legacy window bound; not used for occupied fraction
# ------------------------------------------


def optional_image_results(analyser, shot_table, tweezer_indices,
                           background_indices, suffix, setting, requested=None):
    """Select only shots where this image was enabled and fully analyzed.

    Disabled rows are masked, preventing stale HDF5 attributes from entering
    histograms or paired survival. Missing results for an enabled image require
    re-running the single-shot analyzer; they are never replaced with zeros.
    """
    if requested is False:
        print(f"{setting}: disabled in histogram settings")
        return None

    columns = ([f"tw{i}_integral{suffix}" for i in tweezer_indices]
               + [f"bg{i}_integral{suffix}" for i in background_indices])
    present = [name for name in columns if name in analyser.columns]
    try:
        flags = shot_table[setting]
    except KeyError:
        # Older tables may omit globals: fall back to saved result availability.
        enabled = pd.Series(True, index=analyser.index)
        has_settings = False
    else:
        has_settings = True
        if isinstance(flags, pd.DataFrame):
            if flags.shape[1] != 1:
                raise ValueError(f"Ambiguous {setting} columns in Lyse data.")
            flags = flags.iloc[:, 0]

        def as_bool(value):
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
                raise ValueError(f"Unrecognized {setting} value: {value!r}")
            if value not in (True, False, 0, 1):
                raise ValueError(f"Unrecognized {setting} value: {value!r}")
            return bool(value)

        enabled = flags.map(as_bool).reindex(analyser.index, fill_value=False)

    if not enabled.any() or (not has_settings and not present):
        if requested is True:
            raise ValueError(f"{setting} was required, but no analyzed image is available.")
        print(f"{setting}: no enabled/analyzed image; skipping its histogram and survival")
        return None

    missing = [name for name in columns if name not in analyser.columns]
    if missing:
        raise ValueError(
            f"{setting}: missing {len(missing)} result columns "
            f"(for example {missing[0]}). This image is enabled in the shot "
            "settings but its results are unavailable. Re-run FluoAnalyser_tweez "
            "on the affected shots before running this histogram analyzer."
        )

    values = analyser.loc[:, columns].astype(float)
    complete = pd.Series(np.isfinite(values.to_numpy()).all(axis=1),
                         index=values.index)
    incomplete = enabled & ~complete
    if incomplete.any():
        raise ValueError(
            f"{setting}: {int(incomplete.sum())} enabled shots have incomplete "
            "ROI results. Re-run FluoAnalyser_tweez on these shots."
        )
    selected = enabled & complete
    if not selected.any():
        if requested is True or has_settings:
            raise ValueError(f"{setting}: no complete analyzed shots are available.")
        print(f"{setting}: no finite results; skipping")
        return None
    print(f"{setting}: using {int(selected.sum())}/{len(selected)} shots")
    return values.where(selected, axis=0)


def saturation(dBm):
        Imag_beam_Power=140e-6/28*dBm #W   #TODO: update this value with the measure we have to take

        waist_0=6.667e-3 #m
        I=2*Imag_beam_Power/(np.pi*waist_0**2)
        lambda_laser = 461*1e-9
        delta=0
        Gam=32e6

        h=6.626e-34 #JHz^-1
        c=2.99e8 # m/s

        I_sat = (np.pi* h*c*Gam)/(3*lambda_laser**3) # previous calculation was 67.6
        sat=I*100000//I_sat/100000
        # sat=I/I_sat
        return sat

def data_mean(para, values):
    data1 = {}
    std1 = {}
    stdN = {}
    for ii in set(para):
        indices = [idx for idx, val in enumerate(para) if val == ii]
        aa = [values[idx] for idx in indices]
        data1[ii] = np.mean(aa)
        std1[ii] = np.std(aa)
        stdN[ii] = np.std(aa)/sqrt(len(aa))
    x = sorted(data1.keys())
    y = [data1[key] for key in x]
    e = [std1[key] for key in x]
    eN= [stdN[key] for key in x]
    return x, y, e, eN

def duo_mean(param1, param2, values):
    """
    Computes the mean, standard deviation, and standard error for each combination of param1 and param2 values.

    Args:
        param1: List or array of first parameter values.
        param2: List or array of second parameter values.
        values: List or array of values corresponding to the param1, param2 pairs.

    Returns:
        A dictionary containing:
        - mean_values: Dictionary with (param1, param2) pairs as keys and their mean values as values.
        - std_values: Dictionary with (param1, param2) pairs as keys and their standard deviations as values.
        - error_values: Dictionary with (param1, param2) pairs as keys and their standard errors as values.
    """
    mean_values = {}
    std_values = {}
    error_values = {}
    
    # Ensure that param1, param2, and values are all of the same length
    if len(param1) != len(param2) or len(param1) != len(values):
        raise ValueError("The length of param1, param2, and values must be the same.")

    # Create unique pairs of (param1, param2)
    unique_pairs = set(zip(param1, param2))
    
    for pair in unique_pairs:
        # Step 1: Generate indices where param1 and param2 match the pair
        indices = [idx for idx, val in enumerate(zip(param1, param2)) if val == pair]

        if not indices:
            continue  # Skip if there are no indices for this pair
        
        # Step 2: Extract corresponding values using indices
        try:
            aa = [values[idx] for idx in indices]
        except IndexError as e:
            print(f"IndexError: {e}. Check the length of the values list and the indices.")
            continue
        
        # Step 3: Compute mean, std, and error on mean
        mean_values[pair] = np.mean(aa)
        std_values[pair] = np.std(aa)
        error_values[pair] = np.std(aa) / sqrt(len(aa))
    
    return mean_values, std_values, error_values

def plot_heatmap(mean_values):
    """
    Plots a heatmap from the mean values of (param1, param2) pairs.

    Args:
        mean_values: Dictionary with (param1, param2) pairs as keys and their mean values as values.
    """
    # Step 1: Convert the mean_values dictionary to a DataFrame
    df = pd.DataFrame(list(mean_values.items()), columns=['Params', 'Mean Value'])
    
    # Split the Params tuple into two separate columns: 'param1' and 'param2'
    df['param1'] = df['Params'].apply(lambda x: x[0])
    df['param2'] = df['Params'].apply(lambda x: x[1])
    
    # Step 2: Pivot the DataFrame to create a matrix format
    df_pivot = df.pivot(index='param1', columns='param2', values='Mean Value')

    # Step 3: Plot the heatmap
    plt.figure(figsize=(8, 6))
    sns.heatmap(df_pivot, annot=False, fmt='.0f', cmap="viridis", linewidths=.5, vmin=0, vmax=+2500)
    
    # Add labels and a title
    plt.title("Heatmap of Mean Values across param1 and param2")
    plt.xlabel("param2")
    plt.ylabel("param1")
    
    plt.show()

def save_imag(plt, name):
    picname = name
    tm = datetime.datetime.now()        
    if duo:
        img_name=str(dt) + '_' + tm.strftime("%H") + tm.strftime("%M") + tm.strftime("%S") + '_' +tm.strftime("%f")  + '_' + para1_name + '_' + para2_name
    else:
        img_name=str(dt)  + '_' + tm.strftime("%H") + tm.strftime("%M") + tm.strftime("%S") + '_' +tm.strftime("%f")  + '_' + para1_name
    plt.savefig(two_levels_up+ '/' + img_name +  '_' + picname + ".png")
    print(picname + ' saved')

def Tweezers_scan(value, title):
    plt.figure()  ##################################################################### 
    for jj in range(n_tweezer):
        means_ii=tuple(value.get(str(jj+1)))
        x,y,error,errorN=data_mean(para1_name, means_ii)
        # Subtract offset from x-axis values
        x_adjusted = [2*(xi) for xi in x]
        # plt.errorbar(x, y, yerr=errorN, fmt='--o', ecolor='gray',capsize=5)
        plt.errorbar(x, y, yerr=errorN, fmt='--o', ecolor='black',capsize=5)  #
    plt.rcParams.update({'font.size': 20})
    plt.legend([f'ROI{i}' for i in range(1, n_tweezer + 1)])
    xlabel=str(para1_name)+' ('+str(para1_unit)+')'
    if saving_location:
        xlabel+='\n'+ str(one_level_up)
    # plt.xlabel(xlabel)
    plt.xlabel('Detuning from free space resonance (MHz)')
    #plt.xlabel('time(ms) holdTime_fluoImg')
    plt.title(str(one_level_up))
    plt.ylabel('Camera counts (ADU)')
    # plt.yscale('log')
    plt.grid(False)
    # plt.xscale('log')
    # plt.ylim(0,1)
    if saving_plots: save_imag(plt, title)  #####################################################################

def plot_individual_tweezer_histograms(
    analyser,
    bins,
):
    """Plot first- and second-shot histograms for each detected tweezer."""

    ncols = min(10, math.ceil(math.sqrt(n_tweezer)))
    nrows = math.ceil(n_tweezer / ncols)

    fig, axes = plt.subplots(
        nrows,
        ncols,
        figsize=(2.5 * ncols, 2.2 * nrows),
        sharex=True,
        sharey=True,
        constrained_layout=True,
        squeeze=False,
    )

    for ax in axes.flat[n_tweezer:]:
        ax.set_visible(False)

    for tweezer, ax in zip(range(1, n_tweezer + 1), axes.flat):

        first_values = adu_to_photons(finite_values(
            analyser[f"tw{tweezer}_integral"]
        ))

        second_values = adu_to_photons(finite_values(
            analyser[f"tw{tweezer}_integral_2nd"]
        ))

        # Same filled-bar design as the summed histogram.
        ax.hist(
            [first_values, second_values],
            bins=bins,
            color=["b", "r"],
            histtype="bar",
            fill=True,
            stacked=False,
            alpha=1.0,
            label=["First Shot", "Second Shot"],
        )

        ax.set_title(
            f"Tweezer {tweezer}",
            fontsize=9,
        )

        ax.tick_params(
            axis="both",
            labelsize=7,
        )

    handles, labels = axes.flat[0].get_legend_handles_labels()

    fig.legend(
        handles,
        labels,
        loc="upper right",
    )

    fig.suptitle(
        f"First and Second Shot - {n_tweezer} Individual Tweezers",
        fontsize=14,
    )

    fig.supxlabel(PHOTON_AXIS_LABEL)
    fig.supylabel("occurrences")

    return fig

def Tweezers_scan_tot(value, title):
    plt.figure()  ##################################################################### 
    all_y = []
    all_errorN = []    
    
    for jj in range(n_tweezer):
        means_ii=tuple(value.get(str(jj+1)))
        x,y,error,errorN=data_mean(para1_name, means_ii)      
        all_y.append(y)
        all_errorN.append(errorN)

    all_y = np.array(all_y)  
    all_errorN = np.array(all_errorN)
    y_mean = np.mean(all_y, axis=0)  
    errorN_mean = np.sqrt(np.sum(all_errorN**2, axis=0)) / n_tweezer

    # Subtract offset from x-axis values
    x_adjusted = [2*(xi) for xi in x]
    print(x, y, errorN_mean)
    # plt.errorbar(x, y, yerr=errorN, fmt='--o', ecolor='gray',capsize=5)
    plt.errorbar(x, y_mean, yerr=errorN_mean, fmt='-o',mfc='none', mec='black', lw=1, ecolor='black', color='black', capsize=5)  #
    plt.rcParams.update({'font.size': 20})
    # plt.legend(['mean of the 9 ROI'])
    # xlabel=str(para1_name)+' ('+str(para1_unit)+')'
    # if saving_location:
        # xlabel+='\n'+ str(one_level_up)
    # plt.xlabel(xlabel)
    plt.xlabel('Detuning from free space resonance (MHz)')
    #plt.xlabel('time(ms) holdTime_fluoImg')
    plt.title(str(one_level_up))
    plt.ylabel('Camera counts (ADU)')
    # plt.yscale('log')
    plt.grid(False)
    # plt.xscale('log')
    # plt.ylim(0,1)
    # if saving_plots: save_imag(plt, title)  #####################################################################


def Tweezers_scan_duo(values, title):
    values=tuple(values)
    mean_values, std_values, error_values = duo_mean(parameter2, parameter1, values)
    plot_heatmap(mean_values)

    plt.ylabel(str(para2_name)+ ' ('+str(para2_unit)+')')
    xlabel=str(para1_name)+' ('+str(para1_unit)+')'
    if saving_location:
        xlabel+='\n' + str(one_level_up)
    plt.xlabel(xlabel)
    plt.title(title)

    print("Heatmap data saved to heatmap_data.csv")

    if saving_plots: save_imag(plt, title)  #####################################################################

def calculate_mean_images(paths):
    """
    Calculate two separate mean raw images over all shots
    currently present in the Lyse dataframe.

    First mean:
        TweezFluo

    Second mean:
        second-shot
    """

    first_sum = None
    second_sum = None

    first_count = 0
    second_count = 0

    for file_path in paths:

        try:
            with Run(file_path).open("r") as shot:

                # ==================================================
                # FIRST SHOT
                # ==================================================

                try:
                    image = shot.get_image(
                        "Orca_Camera",
                        "TweezFluo",
                        "frame",
                    )

                    image = np.asarray(image, dtype=np.float64)

                    # If there are multiple frames, average them
                    if image.ndim == 3:
                        image = np.mean(image, axis=0)

                    if image.ndim != 2:
                        raise ValueError(
                            f"Unexpected FIRST image shape: {image.shape}"
                        )

                    if first_sum is None:
                        first_sum = np.zeros_like(
                            image,
                            dtype=np.float64,
                        )

                    if image.shape == first_sum.shape:
                        first_sum += image
                        first_count += 1

                except Exception as exc:
                    print(
                        f"FIRST image not available in {file_path}: {exc}"
                    )

                # ==================================================
                # SECOND SHOT
                # ==================================================

                try:
                    image = shot.get_image(
                        "Orca_Camera",
                        "second-shot",
                        "frame",
                    )

                    image = np.asarray(image, dtype=np.float64)

                    # If there are multiple frames, average them
                    if image.ndim == 3:
                        image = np.mean(image, axis=0)

                    if image.ndim != 2:
                        raise ValueError(
                            f"Unexpected SECOND image shape: {image.shape}"
                        )

                    if second_sum is None:
                        second_sum = np.zeros_like(
                            image,
                            dtype=np.float64,
                        )

                    if image.shape == second_sum.shape:
                        second_sum += image
                        second_count += 1

                except Exception as exc:
                    print(
                        f"SECOND image not available in {file_path}: {exc}"
                    )

        except Exception as exc:
            print(
                f"Could not open {file_path}: {exc}"
            )

    # ==============================================================
    # Calculate the two independent means
    # ==============================================================

    mean_first = None
    mean_second = None

    if first_count > 0:
        mean_first = (
            first_sum / first_count
        )

    if second_count > 0:
        mean_second = (
            second_sum / second_count
        )

    print()
    print(
        f"Mean FIRST image: {first_count} shots"
    )
    print(
        f"Mean SECOND image: {second_count} shots"
    )

    return (
        mean_first,
        mean_second,
        first_count,
        second_count,
    )


def plot_mean_images(
    mean_first,
    mean_second,
    first_count,
    second_count,
):
    """
    Plot FIRST and SECOND mean images in a separate figure.
    """

    available = []

    if mean_first is not None:
        available.append(
            (
                mean_first,
                f"Mean FIRST shot\n({first_count} shots)",
            )
        )

    if mean_second is not None:
        available.append(
            (
                mean_second,
                f"Mean SECOND shot\n({second_count} shots)",
            )
        )

    if not available:
        print("No images available for mean image.")
        return None

    fig, axes = plt.subplots(
        1,
        len(available),
        figsize=(8 * len(available), 7),
        squeeze=False,
    )

    axes = axes.ravel()

    for ax, (image, title) in zip(
        axes,
        available,
    ):

        im = ax.imshow(
            image,
            cmap="plasma",
            origin="upper",
            interpolation="nearest",
        )

        ax.set_title(title)
        ax.set_xlabel("x pixel")
        ax.set_ylabel("y pixel")

        fig.colorbar(
        im,
        ax=ax,
        label="Raw camera counts",
    )

    fig.suptitle(
        "Mean raw images"
    )

    # Do not use tight_layout() here:
    # it is incompatible with the colorbar
    # in this Matplotlib layout engine.
    fig.subplots_adjust(
        top=0.88,
        bottom=0.10,
        left=0.07,
        right=0.92,
        wspace=0.25,
    )

    return fig






para1_name='ImagingFluo_SetPoint' #'n_shot'
para1_unit='ms'    #'s' 
if duo:
    para2_name='FluoImgPulse_Dt'
    para2_unit='ms'
################################### 
###################################
try:
    import os

    df = data()
    if df.empty:
        raise ValueError("No shots available in lyse.")

    paths = df["filepath"]
    FluoAnalyser = df["FluoAnalyser_tweez"].copy()

    # Remove extra MultiIndex levels added by Lyse
    if isinstance(FluoAnalyser.columns, pd.MultiIndex):
        FluoAnalyser.columns = FluoAnalyser.columns.get_level_values(0)

    print("FluoAnalyser columns:", list(FluoAnalyser.columns[:10]))


    # Automatically detect number of tweezers from FluoAnalyser results
    tweezer_indices = sorted(
        int(match.group(1))
        for col in FluoAnalyser.columns
        if (match := re.fullmatch(r"tw(\d+)_integral", str(col)))
    )

    if not tweezer_indices:
        raise ValueError("No tweezer integrals found in FluoAnalyser results.")

    n_tweezer = len(tweezer_indices)

    if tweezer_indices != list(range(1, n_tweezer + 1)):
        raise ValueError("Tweezer indices are missing or non-consecutive.")

    # Ensure all selected shots have data for the detected array
    first_columns = [f"tw{i}_integral" for i in tweezer_indices]

    if FluoAnalyser[first_columns].isna().any().any():
        raise ValueError(
            "Some shots have missing tweezer integrals. "
            "Check whether 6x6 and 10x10 data are mixed."
        )

    # Background ROI count is independent of the tweezer ROI count.
    # Match only first-image background integral columns (not the _2nd/_3rd ones).
    background_indices = sorted(
        int(match.group(1))
        for col in FluoAnalyser.columns
        if (match := re.fullmatch(r"bg(\d+)_integral", str(col)))
    )
    if not background_indices:
        raise ValueError("No background ROI integrals found in FluoAnalyser results.")
    if background_indices != list(range(1, len(background_indices) + 1)):
        raise ValueError("Background ROI indices are missing or non-consecutive.")

    n_background = len(background_indices)
    print(f"Automatically detected {n_tweezer} tweezers")
    print(f"Automatically detected {n_background} background ROIs")
    one_level_up = os.path.dirname(str(paths.iloc[-1]))
    two_levels_up = os.path.dirname(one_level_up)

    # Read the acquisition prefix from each filename, independently of its folder.
    source = paths.map(lambda path: basename(str(path))).str.extract(
        r"^(?P<date>\d{4}-\d{2}-\d{2})_(?P<sequence>\d{4,})(?=_|\.|$)"
    )
    parsed = source.dropna()
    if parsed.empty:
        raise ValueError("No acquisition dates and sequence numbers found in HDF5 filenames.")
    date = parsed["date"].iloc[0]
    shot_numbers = sorted(parsed["sequence"].astype(int).unique())
    title_lines = []
    for acquisition_date, group in parsed.groupby("date", sort=True):
        sequence_ids = sorted(group["sequence"].unique(), key=int)
        label = "Sequence" if len(sequence_ids) == 1 else "Sequences"
        title_lines.append(fill(f"{acquisition_date} | {label} {', '.join(sequence_ids)}",
                                width=110))
    if len(parsed) != len(paths):
        title_lines.append(f"Unparsed shot filenames ({len(paths) - len(parsed)})")
    source_title = "\n".join(title_lines)

    if len(shot_numbers) == 1:
        shot_label = f"shot_{shot_numbers[0]:04d}"
    else:
        shot_label = "shots_" + "_".join(
            f"{number:04d}" for number in shot_numbers
        )



    def finite_values(values):
        values = np.asarray(values, dtype=float).ravel()
        return values[np.isfinite(values)]

    # Determine image availability before accessing optional result columns.
    second_results = optional_image_results(
        FluoAnalyser, df, tweezer_indices, background_indices,
        "_2nd", "second_shot", second_shot,
    )
    third_results = optional_image_results(
        FluoAnalyser, df, tweezer_indices, background_indices,
        "_3rd", "third_shot", third_shot,
    )
    second_shot = second_results is not None
    third_shot = third_results is not None
    for optional_results in (second_results, third_results):
        if optional_results is not None:
            FluoAnalyser.loc[:, optional_results.columns] = optional_results

    # Extract all tweezers together.
    # Separate arrays prevent the second image overwriting the first.
    first_columns = [
        f"tw{i}_integral"
        for i in range(1, n_tweezer + 1)
    ]

    first_photons = finite_values(
        FluoAnalyser[first_columns].to_numpy()
    )
    first_background = finite_values(
        FluoAnalyser[
            [f"bg{i}_integral" for i in background_indices]
        ].to_numpy()
    )
    images = [
        (
            "First Shot",
            first_photons,
            first_background,
            threshold_first,
            upper_threshold_first,
        )
    ]

    if second_shot:
        second_columns = [
            f"tw{i}_integral_2nd"
            for i in range(1, n_tweezer + 1)
        ]

        second_photons = finite_values(
            FluoAnalyser[second_columns].to_numpy()
        )
        second_background = finite_values(
            FluoAnalyser[
                [f"bg{i}_integral_2nd" for i in background_indices]
            ].to_numpy()
        )
        # ============================================================
        # SURVIVAL PROBABILITY
        # ============================================================

        total_atoms_first = 0
        total_survived = 0

        for ii in range(1, n_tweezer + 1):

            first = np.asarray(
                FluoAnalyser[f"tw{ii}_integral"],
                dtype=float
            )

            second = np.asarray(
                FluoAnalyser[f"tw{ii}_integral_2nd"],
                dtype=float
            )

            # Consider only shots where both measurements exist
            valid = np.isfinite(first) & np.isfinite(second)

            first = first[valid]
            second = second[valid]

            # Atom present if counts > threshold
            atom_first = first > threshold_first
            atom_second = second > threshold_second

            total_atoms_first += np.sum(atom_first)
            total_survived += np.sum(atom_first & atom_second)

        if total_atoms_first > 0:
            survival_probability12 = total_survived / total_atoms_first
        else:
            survival_probability12 = np.nan

        print(f"Survival probability 1-2= {survival_probability12:.4f}")

        images.append(
            (
                "Second Shot",
                second_photons,
                second_background,
                threshold_second,
                upper_threshold_second,
            )
        )

    if third_shot:
        third_columns = [
            f"tw{i}_integral_3rd"
            for i in range(1, n_tweezer + 1)
        ]

        third_photons = finite_values(
            FluoAnalyser[third_columns].to_numpy()
        )
        third_background = finite_values(
            FluoAnalyser[
                [f"bg{i}_integral_3rd" for i in background_indices]
            ].to_numpy()
        )
        # ============================================================
        # SURVIVAL PROBABILITY
        # ============================================================

        survival_probability23 = np.nan
        if second_shot:
            total_atoms_second = 0
            total_survived = 0
            for ii in tweezer_indices:
                second = np.asarray(FluoAnalyser[f"tw{ii}_integral_2nd"], dtype=float)
                third = np.asarray(FluoAnalyser[f"tw{ii}_integral_3rd"], dtype=float)
                valid = np.isfinite(second) & np.isfinite(third)
                atom_second = second[valid] > threshold_second
                atom_third = third[valid] > threshold_third
                total_atoms_second += np.sum(atom_second)
                total_survived += np.sum(atom_second & atom_third)
            if total_atoms_second > 0:
                survival_probability23 = total_survived / total_atoms_second
            print(f"Survival probability 2-3= {survival_probability23:.4f}")
        else:
            print("Survival probability 2-3 unavailable: no second-image results.")

        images.append(
            (
                "Third Shot",
                third_photons,
                third_background,
                threshold_third,
                upper_threshold_third,
            )
        )

    # Convert only the plotting/export arrays and their thresholds.
    # The saved Lyse integrals and paired survival calculations above stay in ADU.
    images = [
        (label, adu_to_photons(values), adu_to_photons(background),
         threshold * PHOTONS_PER_ADU, upper * PHOTONS_PER_ADU)
        for label, values, background, threshold, upper in images
    ]
    print(f"ORCA calibration: {CAMERA_ELECTRONS_PER_ADU:g} e-/ADU, QE={CAMERA_QE_461:.2%}")
    print(f"Conversion: {PHOTONS_PER_ADU:.8f} incident photons/ADU")
    print(f"IM1 threshold: {threshold_first:g} ADU = {threshold_first * PHOTONS_PER_ADU:.2f} photons at sensor")

    # Shared bins make first and second images directly comparable.
    arrays = [
        values
        for _, photons, background, _, _ in images
        for values in (photons, background)
        if values.size
    ]

    if not arrays:
        raise ValueError("No finite histogram values available.")

    lower_edge = min(values.min() for values in arrays)
    upper_edge = max(values.max() for values in arrays)

    if lower_edge == upper_edge:
        lower_edge -= 0.5
        upper_edge += 0.5

    bins = np.linspace(lower_edge, upper_edge, nbin + 1)
    bin_centers = (bins[:-1] + bins[1:]) / 2

    # ONE figure only; no individual ROI figures.
    fig = plt.figure(1, figsize=(16, 7))
    fig.clear()

    axes = fig.subplots( 1, len(images), sharex=True, squeeze=False, )[0]

    csv_rows = []

    for ax, (        label,        photons,        background,        threshold,        upper_threshold,   ) in zip(axes, images):
        atoms_zero = photons[photons <= threshold]
        print(f"\n========== {label} ==========")

        # print("BACKGROUND:")
        # print("Number of values:", len(background))
        # print("Unique values:", len(np.unique(background)))
        # print("Min:", np.min(background))
        # print("Max:", np.max(background))
        # print("Mean:", np.mean(background))
        # print("Std:", np.std(background))
        # print("First 20 values:", background[:20])

        # print("\nATOMS 0:")
        # print("Number of values:", len(atoms_zero))
        # print("Unique values:", len(np.unique(atoms_zero)))
        # print("Min:", np.min(atoms_zero))
        # print("Max:", np.max(atoms_zero))
        # print("Mean:", np.mean(atoms_zero))
        # print("Std:", np.std(atoms_zero))
        # print(f"\n{label}")
        # print(f"BG:      N={len(background)}, mean={background.mean():.2f}, std={background.std():.2f}")
        # print(f"Atoms 0: N={len(atoms_zero)}, mean={atoms_zero.mean():.2f}, std={atoms_zero.std():.2f}")

        # # Diagnostic comparison in a separate figure
        # fig_compare, ax_compare = plt.subplots(figsize=(8, 5))

        # if background.size and atoms_zero.size:
        #     comparison_bins = np.linspace(
        #         min(background.min(), atoms_zero.min()),
        #         max(background.max(), atoms_zero.max()),
        #         60
        #     )

        #     ax_compare.hist(
        #         [background, atoms_zero],
        #         bins=comparison_bins,
        #         density=True,
        #         histtype="step",
        #         linewidth=2,
        #         color=["b", "r"],
        #         label=["BG", "Atoms 0"],
        #     )

        # ax_compare.set_title(f"{label}: BG vs Atoms 0")
        # ax_compare.set_xlabel("photons")
        # ax_compare.set_ylabel("probability density")
        # ax_compare.legend()
        # Your original histogram style: solid blue and red bars.
        counts, _, _ = ax.hist(
            [background, photons],
            bins=bins,
            color=["b", "r"],
            histtype="bar",
            fill=True,
            stacked=False,
            alpha=1.0,
            label=["BG", "All tweezer ROIs"],
        )

        ax.set_title(
            f"{label.lower()} - all {n_tweezer} tweezers",
            fontsize=14,
        )
        ax.set_xlabel(PHOTON_AXIS_LABEL)
        ax.set_ylabel("occurrences")
        ax.axvline(threshold, color="black", linestyle="--", linewidth=1.4,
                   label=f"Occupancy threshold = {threshold:.2f} photons")
        ax.legend()

        # Occupancy uses the same strict > threshold criterion as FluoAnalyser.
        # Do not exclude bright ROIs above upper_threshold here.
        selected = photons[photons > threshold]
        below = photons[photons <= threshold]

        fraction = ( selected.size / photons.size if photons.size else np.nan)

        mean_above = selected.mean() if selected.size else np.nan
        std_above = selected.std() if selected.size else np.nan
        mean_below = below.mean() if below.size else np.nan
        std_below = below.std() if below.size else np.nan

        # Retain your framed statistics boxes.
        annotations = [
            (
                0.75,
                f"Above Threshold: {fraction:.2%}\n"
                f"({selected.size}/{photons.size} ROIs)",
            ),
            (
                0.65,
                f"Mean Above: {mean_above:.2f} photons\n"
                f"Std Above: {std_above:.2f} photons",
            ),
            (
                0.36,
                f"Mean Below: {mean_below:.2f} photons\n"
                f"Std Below: {std_below:.2f} photons",
            ),
        ]
        if label.lower()=='second shot':
            annotations.append( ( 0.20, f"Survival: {survival_probability12:.2%}", ),)
        elif label.lower()=='third shot':
            annotations.append( ( 0.20, f"Survival: {survival_probability23:.2%}", ),)

        for y, text in annotations:
            ax.text(
                0.95,
                y,
                text,
                transform=ax.transAxes,
                fontsize=8,
                ha="right",
                va="top",
                bbox=dict(
                    boxstyle="round,pad=0.3",
                    edgecolor="black",
                    facecolor="white",
                ),
            )

        if saving_data:
            for source, source_counts in zip(
                ["BG", "All tweezer ROIs"], counts
            ):
                csv_rows.extend(
                    [
                        f"Full Array - {label}",
                        center,
                        int(count),
                        source,
                    ]
                    for center, count in zip(
                        bin_centers, source_counts
                    )
                )

    fig.suptitle(source_title, fontsize=12)
    fig.tight_layout()

    # Save using acquisition date and shot numbers.

    list_name = f"{date}_{shot_label}_{para1_name}"

    if duo:
        list_name += "_" + para2_name

    if saving_data:
        histogram_data_csv = os.path.join(
            one_level_up,
            list_name + "_histogram_data_photons.csv",
        )

        with open(
            histogram_data_csv, "w", newline=""
        ) as csvfile:
            writer = csv.writer(csvfile)
            writer.writerow(
                ["Histogram Type", "Bin Center (photons at sensor)", "Counts", "Source"]
            )
            writer.writerows(csv_rows)

        with open(
            os.path.join(two_levels_up, list_name + "_shots.csv"),
            "w",
            newline="",
        ) as csvfile:
            csv.writer(csvfile).writerows([path] for path in paths)

        print("Histogram data saved to:", histogram_data_csv)

    if saving_plots:
        fig.savefig(
            os.path.join(
                two_levels_up,
                list_name + "_total_histograms_photons.png",
            )
        )

    if show_tweezer_histograms and second_shot:
        
        tweezer_histogram_figure = (
            plot_individual_tweezer_histograms(
                analyser=FluoAnalyser,
                bins=bins,
            )
        )

        if saving_plots:
            tweezer_histogram_figure.savefig(
                os.path.join(
                    two_levels_up,
                    list_name + f"_{n_tweezer}_tweezer_histograms_photons.png",
                ),
                dpi=200,
            )

    plt.show()


    if MEAN_IMAGE:
    
        (
            mean_first,
            mean_second,
            first_count,
            second_count,
        ) = calculate_mean_images(paths)

        mean_image_figure = plot_mean_images(
            mean_first,
            mean_second,
            first_count,
            second_count,
        )

        if mean_image_figure is not None:

            if saving_plots:
                mean_image_figure.savefig(
                    os.path.join(
                        two_levels_up,
                        list_name + "_mean_images.png",
                    ),
                    dpi=200,
                    bbox_inches="tight",
                )

            mean_image_figure.show()

    plt.show()

    

except Exception as e:
    import traceback
    print("ERROR:", e)
    traceback.print_exc()
# Tweezer Analysis

A desktop companion for Lyse that uses the existing multishot tweezer analysis. The folder contains both the window and its analysis backend.

## Start the window

1. Extract the ZIP and keep the two Python files together.
2. Open Lyse, load your shots, and run `FluoAnalyser_tweez` so the occupancy and fluorescence measurements are available.
3. In an Anaconda Prompt on the same computer, activate the environment that runs Lyse and start the window from the extracted folder.

```bat
conda activate labscript
python tweezer_analysis_gui.py
```

The Python environment needs Lyse, NumPy, pandas, SciPy, Matplotlib 3.5 or later, and a Qt binding supported by Matplotlib. Use the Qt binding in your Labscript environment.

## Add a plot

Check the sequences to analyze. The latest sequence is checked when the app first opens. Each row gives the date, sequence number, and number of shots. The form starts from the saved `Analysis_*` settings on the latest selected shot. **Use saved settings** restores those values.

- In **Scan**, choose 1D or 2D, axes, units, and any fixed values. Axis menus show the scalar numeric globals that vary across the selected shots and retain a saved axis if it is constant. **Fixed values** use raw global units, for example `ImagingTweez_Frq=112;SisyphusImg_SetPoint=1.5`.
- In **Plots**, choose survival, fluorescence, occupancy, average array occupancy or average ORCA image. Select the image pair for survival and the images for fluorescence, occupancy and maps. Individual tweezer traces are available in 1D.
- For individual traces, tick **Per-tweezer traces (1D)** in **Plots**, then click the sites to draw under **Tweezers**. Use **Sites included in aggregate** in the grid menu to change the sites used in the aggregate curves.
- In **Tweezers**, enter a count and click **Select random** to pick that many distinct sites. Enter single numbers or ranges such as `1,3-5` in **Rows** or **Columns**, then click **Select**. Filling both fields selects their union. In individual trace mode, the picker uses the sites included in the aggregate.
- Click **Update plots**. Use the **Results** menu to switch plots in the same window. After Lyse analyzes new shots, use **Refresh from Lyse** to load them.

The occupancy map covers the whole array. The average ORCA image uses pixels associated with occupied tweezers, matching the existing analyzer. ORCA averaging reads the original camera frames, so the shot files must be accessible from the computer running the window.

## Use the same plot settings in Lyse

After **Update plots**, click **Lyse overrides** and **Copy to clipboard**. Replace the existing `LYSE_OVERRIDES = {...}` block in your multishot analysis script and rerun it in Lyse. The copy contains the settings for the displayed result, including any fixed values used by the analysis. Keep the same sequences loaded to compare results. The Lyse script's own shot filters still apply.

## Export

**Export PNG + CSV** creates a new subfolder in the location you choose. It contains the plots, numerical tables, the settings used for the displayed analysis, `lyse_overrides.py`, and `source_shots.csv` with the shot paths after the analysis filters. Sequences with different saved plot settings can enter the same analysis when checked together. Shots need single-shot analysis results, and the analyzer applies its rearrangement validity and fixed-value filters.

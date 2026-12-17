"""Existing Lyse multishot entry point, using the same backend as Tweezer GUI.

Keep this script and tweezer_analysis_backend.py in the same folder.
Edit LYSE_OVERRIDES as usual, or paste overrides from the GUI.
For rearrangementcooling_scan=True the shared backend automatically picks
the final-array IM2->IM3 cooling scan, not the legacy IM1->IM2 settings.
"""
from pathlib import Path
import sys
import traceback

# Lyse can execute this file in a worker whose cwd differs from analysislib.
folder = str(Path(__file__).resolve().parent)
if folder not in sys.path:
    sys.path.insert(0, folder)
import tweezer_analysis_backend as analysis


LYSE_OVERRIDES = {
    'Analysis_Enable': True,
    'Analysis_Scan_Mode': '1D',
    'Analysis_X_Param': 'Parametric_Mod_Freq',
    'Analysis_Y_Param': 'SisyphusMJ1_SetPoint',
    'Analysis_Series_Param': '',
    'Analysis_Extra_Scan_Params': '',
    'Analysis_Fixed_Values': '',
    'Analysis_X_Scale': '1.0',
    'Analysis_Y_Scale': '1.0',
    'Analysis_Series_Scale': '1.0',
    'Analysis_X_Unit': 'kHz',
    'Analysis_Y_Unit': 'V',
    'Analysis_Series_Unit': '',
    'Analysis_Metric': 'survival',
    'Analysis_Survival_Pair': '1->2',
    'Analysis_Images': '1,2',
    'Analysis_ROI_Set': 'all',
    'Analysis_ROIs': '',
    'Analysis_Per_Tweezer': False,
    'Analysis_Tweezers_To_Plot': '',
    'Analysis_Fit': 'none',
    'Analysis_Fit_X_Min': '',
    'Analysis_Fit_X_Max': '',
    'Analysis_Plot_Name': 'Scan analysis',
    'Analysis_Save_Plots': False,
    'Analysis_Save_CSV': False,
    'Analysis_Average_Array': False,
    'Analysis_Average_Orca_Image': False,
}


def analyze_dataframe(dataframe, display=True):
    return analysis.analyze_dataframe(dataframe, display=display, overrides=LYSE_OVERRIDES)


def main():
    import lyse
    analyze_dataframe(lyse.data(), display=False)


if __name__ == "__main__":
    try:
        main()
    except Exception:
        traceback.print_exc()
        raise

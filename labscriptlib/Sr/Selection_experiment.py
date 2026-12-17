# originates from Absorption_BlueRed_MOT.py
#___________________________________________________________________________________#
from labscript import start, stop #                                                 |
from labscript_utils import import_or_reload #                                      |
import_or_reload('labscriptlib.Sr.SUB_ROUTINES') #                                  |
from labscriptlib.Sr.SUB_ROUTINES import GLOBALS #                                  |
from labscriptlib.Sr.SUB_ROUTINES import * #                                        |
#\______________________________ GENERAL LIBRARIES ________________________________/#
import math

if True: ## Selects ##
    shieldSingle = GLOBALS['ShieldSingle']
    shieldMulti = GLOBALS['ShieldMulti']

    sel_mot_blue = GLOBALS['mot_blue']
    sel_mot_red = GLOBALS['mot_red']
    sel_mot_red_sf = GLOBALS['mot_red_sf']
    sel_tweezer = GLOBALS['tweezers']
    sel_tweezer_always_on = GLOBALS['tweezers_always_on']
    sel_fluo_image = GLOBALS['imaging_fluo']
    sel_abs_image = GLOBALS['imaging_abs']

    sel_imaging_beam = GLOBALS['beam_imaging'] #'abs', 'tweez', '3Dmot'

    sel_camera_fluo = GLOBALS['camera_fluo'] #'andor', 'orca', 'basler_abs', 'basler_fluo'
    sel_camera_abs = GLOBALS['camera_abs'] #'basler_abs', 'andor', 'basler_fluo'

    # orca_trigger_delay=7.2*usec*(4+1) + 4*usec # (4+1)*7us is in the manual as the longest delay + jitter pg. 49/82; we add 4us as an additonal buffer (total 40us)
    orca_trigger_delay=GLOBALS['orca_trigger_delay']
    Orca_Camera_fluo_readout=(2304/2)*7.2*usec + (1/17.6)*sec # For USB, rolling shutter timing + inverse max frame rate (fps) at 4096x2304 pixels the readout time is 1/17.6 (for the whole image to be readout) pg. 60/82 of manual
    Orca_Labscript_delay= 9*msec

    if co:
        Orca_extra_exposure = 1*ms

        Orca_Camera.camera_attributes['EXPOSURE TIME'] = (
            GLOBALS['FluoImaging_duration'] + Orca_extra_exposure
        ) / sec

        Orca_Camera.camera_attributes['SUBARRAY MODE'] = 1

        if GLOBALS['Orca_ROI'] == 'full':
            Orca_Camera.camera_attributes['SUBARRAY HPOS'] = 0
            Orca_Camera.camera_attributes['SUBARRAY VPOS'] = 0
            Orca_Camera.camera_attributes['SUBARRAY HSIZE'] = 4096
            Orca_Camera.camera_attributes['SUBARRAY VSIZE'] = 2304

            Orca_Camera.camera_attributes['SUBARRAY MODE'] = 1

        elif GLOBALS['Orca_ROI'] == 'tweez':
            # Orca_preparation_time=0.5*ms
            Orca_Camera.camera_attributes['SUBARRAY HSIZE'] = 50*2
            Orca_Camera.camera_attributes['SUBARRAY VSIZE'] = 50*2
            Orca_Camera.camera_attributes['SUBARRAY HPOS'] = 2096
            Orca_Camera.camera_attributes['SUBARRAY VPOS'] = 940

            Orca_Camera.camera_attributes['SUBARRAY MODE'] = 2 ##add +=1ms to ORCA delay

        elif GLOBALS['Orca_ROI'] == 'mot':
            Orca_Camera.camera_attributes['SUBARRAY HSIZE'] = 252
            Orca_Camera.camera_attributes['SUBARRAY VSIZE'] = 252
            Orca_Camera.camera_attributes['SUBARRAY HPOS'] = 2596
            Orca_Camera.camera_attributes['SUBARRAY VPOS'] = 900
            Orca_Camera.camera_attributes['SUBARRAY MODE'] = 2

        elif GLOBALS['Orca_ROI'] == 'test':
            ##add +=1ms to ORCA delay
            Orca_Camera.camera_attributes['SUBARRAY HSIZE'] = 240*2
            Orca_Camera.camera_attributes['SUBARRAY VSIZE'] = 240*2
            Orca_Camera.camera_attributes['SUBARRAY HPOS'] = 640 * 4 - 120
            Orca_Camera.camera_attributes['SUBARRAY VPOS'] = 230*4 - 120

            Orca_Camera.camera_attributes['SUBARRAY MODE'] = 2

##################### 
# These lines below are for safety, to avoid setting the Sisyphus, Imaging, or Tweezer setpoints to invalid values.
def safe_setpoint(value, name, max_voltage=1.0):
    try:
        voltage = float(value)
    except (ValueError, TypeError):
        voltage = float("nan")

    if not math.isfinite(voltage) or not 0.0 <= voltage <= max_voltage:
        print(
            f"WARNING: {name} setpoint {value} V is invalid. "
            "Setting to 0 V."
        )
        return 0.0

    return voltage
def sisyphus_off_and_zero(off_time):
    Setpoint_Sisyphus.constant(off_time + dt, 0.0)

    TABLE_MODE_OFF("Sisyphus", off_time)
# Fixed Sisyphus QRF RF power — never controlled by Runmanager.
SISYPHUS_QRF_POWER_DBM = 7.0

# Default / fallback Sisyphus PID setpoint.
#SISYPHUS_SETPOINT_V = safe_setpoint(GLOBALS["Sisyphus_SetPoint"], "Sisyphus", 0.85)

# Stage-specific Sisyphus PID setpoints (0–0.85 V).
SISYPHUS_LAC_SETPOINT_V = safe_setpoint(GLOBALS["LAC_SetPoint"], "Sisyphus LAC",5.3)
SISYPHUS_PRECOOL_SETPOINT_V = safe_setpoint(GLOBALS["SisyphusPrecool_SetPoint"], "Sisyphus Precool",5.3)
SISYPHUS_IMG_SETPOINT_V = safe_setpoint(GLOBALS["SisyphusImg_SetPoint"], "Sisyphus imaging", 5.3)
SISYPHUS_IMG_2_SETPOINT_V = safe_setpoint(GLOBALS["SisyphusImg_SetPoint_2"], "Sisyphus imaging 2", 5.3)
SISYPHUS_MJ0_SETPOINT_V = safe_setpoint(GLOBALS["SisyphusMJ0_SetPoint"], "Sisyphus MJ0", 5.3)
SISYPHUS_MJ1_SETPOINT_V = safe_setpoint(GLOBALS["SisyphusMJ1_SetPoint"], "Sisyphus MJ1", 5.3)
SISYPHUS_REARR_COOL_SETPOINT_V = safe_setpoint(GLOBALS["RearrangementCooling_SetPoint"], "Sisyphus rearrangement cooling", 5.3)

# Imaging PID: allowed range 0–1 V
IMAGING_SETPOINT_V = safe_setpoint(GLOBALS["ImagingFluo_SetPoint"],"Imaging")

# Tweezer PID: allowed range 0–1 V
TWEEZER_SETPOINT_V = safe_setpoint(GLOBALS["Tweezer_setpoint"],"Tweezer")

# These lines above are for safety, to avoid setting the Sisyphus, Imaging, or Tweezer setpoints to invalid values.
#####################

pid_settle_time = 1.2*ms
pid_hold_before_aom_off = 100*usec
shutter_time_open = 10*ms
shutter_time_close = 10*ms
pid_relock_duration = 5*ms
delta_imaging = 0

aom_dark_before_shutter = 2*usec

# Optional single RR probe after the existing parametric excitation (IM1 -> IM2).
# Optional precooling immediately before the IM2 -> IM3 dark lifetime.
# The dark hold is measured from the zero-power QRF entry to the next cooling entry.
# Independent cooling spectroscopy on the final rearranged array (IM2 -> IM3).
# False preserves the original experimental sequence.
rearrangement_cooling_scan = bool(GLOBALS.get("rearrangementcooling_scan", False))
if rearrangement_cooling_scan:
    if not (GLOBALS["rearrangement"] and GLOBALS["second_shot"] and GLOBALS["third_shot"] and sel_tweezer and sel_fluo_image and sel_imaging_beam == "abs" and not sel_abs_image and co and "orca" in sel_camera_fluo and "orca_extra" not in sel_camera_fluo):
        raise ValueError("rearrangementcooling_scan requires rearrangement and three-image ORCA tweezer fluorescence.")
    if GLOBALS["n_loop"] != 1:
        raise ValueError("Use n_loop=1 for rearrangementcooling_scan.")
    if GLOBALS["FluoCoolingPulsing"]:
        raise ValueError("Use FluoCoolingPulsing=False for rearrangementcooling_scan.")
    # Do not let the scanned values affect cooling before the reference image.
    conflicts = ("rearrangementcooling", "MJ0_Spectroscopy", "MJ1_Spectroscopy", "MJ0_after_rearrangement", "Parametric_heating", "Parametric_RR", "RR_oscillation", "release_recapture", "vacuum_lifetime", "vacuum_dark_lifetime")
    active = [name for name in conflicts if GLOBALS.get(name, False)]
    if active:
        raise ValueError("Disable these modes for rearrangementcooling_scan: " + ", ".join(active))
    rearr_scan_duration = float(GLOBALS["RearrangementCooling_duration"])
    rearr_scan_freq = float(GLOBALS["RearrangementCooling_Frq"])
    rearr_scan_setpoint = float(GLOBALS["RearrangementCooling_SetPoint"])
    if not math.isfinite(rearr_scan_duration) or rearr_scan_duration < 15*dt:
        raise ValueError("RearrangementCooling_duration must be at least 15*dt.")
    if not math.isclose(rearr_scan_duration, round(rearr_scan_duration/dt)*dt, rel_tol=0, abs_tol=1e-6*dt):
        raise ValueError("RearrangementCooling_duration must be an integer multiple of dt.")
    if not math.isfinite(rearr_scan_freq):
        raise ValueError("RearrangementCooling_Frq must be finite.")
    if not math.isfinite(rearr_scan_setpoint) or not 0 <= rearr_scan_setpoint <= 5.3:
        raise ValueError("RearrangementCooling_SetPoint must be in the existing 0–5.3 V range.")

dark_lifetime = bool(GLOBALS.get("vacuum_dark_lifetime", False))
if dark_lifetime:
    if not (GLOBALS["second_shot"] and GLOBALS["third_shot"] and sel_tweezer and sel_fluo_image and sel_imaging_beam == "abs" and not sel_abs_image and co and "orca" in sel_camera_fluo and "orca_extra" not in sel_camera_fluo):
        raise ValueError("vacuum_dark_lifetime requires three-image ORCA tweezer fluorescence.")
    if GLOBALS["release_recapture"] or GLOBALS["MJ0_after_rearrangement"]:
        raise ValueError("Disable release_recapture and MJ0_after_rearrangement for vacuum_dark_lifetime.")
    dark_precool_duration = float(GLOBALS.get("SisyphusPreDark_duration", 0.0))
    dark_hold_requested = float(GLOBALS["holdTime_between_images_2_3"])
    if not math.isfinite(dark_precool_duration) or (dark_precool_duration != 0 and dark_precool_duration < 15*dt):
        raise ValueError("SisyphusPreDark_duration must be zero or at least 15*dt.")
    if not math.isfinite(dark_hold_requested) or dark_hold_requested < 0:
        raise ValueError("holdTime_between_images_2_3 must be finite and nonnegative.")
    for name, duration in (("SisyphusPreDark_duration", dark_precool_duration), ("holdTime_between_images_2_3", dark_hold_requested)):
        if not math.isclose(duration, round(duration/dt)*dt, rel_tol=0, abs_tol=1e-6*dt):
            raise ValueError(f"{name} must be an integer multiple of dt.")
    # TABLE_MODE_OFF holds its trigger high for 5*dt; leave a distinct low interval.
    if 0 < dark_hold_requested < 10*dt:
        raise ValueError("Dark hold must be zero (control) or at least 10*dt.")
    dark_hold = max(dark_hold_requested, 10*dt)
    if dark_hold_requested == 0:
        print(f"Dark lifetime zero-hold control: using the minimum {dark_hold/us:.3f} us QRF interval.")

rr_oscillation = bool(GLOBALS.get("RR_oscillation", False))
parametric_rr = bool(GLOBALS.get("Parametric_RR", False))
parametric_rr_slm = bool(GLOBALS.get("Parametric_RR_SLM", False))
rr_oscillation_slm = bool(GLOBALS.get("RR_oscillation_SLM", False))
# Conventional PH retains its existing two triggers by default.
ph_slm = parametric_rr_slm if parametric_rr else bool(GLOBALS.get("Parametric_heating_SLM", True))
if parametric_rr:
    if not (GLOBALS["Parametric_heating"] and GLOBALS["second_shot"] and not GLOBALS["third_shot"] and sel_tweezer and sel_fluo_image and sel_imaging_beam == "abs" and not sel_abs_image and co and "orca" in sel_camera_fluo):
        raise ValueError("Parametric_RR requires Parametric_heating, two-image tweezer fluorescence and ORCA-only detection.")
    for mode in ("RR_oscillation", "MJ0_Spectroscopy", "MJ1_Spectroscopy", "MJ0_after_rearrangement", "release_recapture", "rearrangement", "vacuum_lifetime", "vacuum_dark_lifetime"):
        value = GLOBALS.get(mode, False)
        print(f"{mode} = {value!r} ({type(value).__name__})")
        if value:
            raise ValueError(f"Conflicting mode: {mode} = {value!r}")
    if GLOBALS["n_loop"] != 1:
        raise ValueError("Use n_loop=1 for Parametric_RR.")
    parametric_rr_release = float(GLOBALS["release_time"])
    parametric_rr_precool = float(GLOBALS["SisyphusPreRelease_duration"])
    parametric_rr_extra_hold = float(GLOBALS["holdTime_between_images_1_2"])
    if not math.isfinite(parametric_rr_release) or (parametric_rr_release != 0 and parametric_rr_release < 2*dt):
        raise ValueError("release_time must be zero (control) or at least 2*dt.")
    if not math.isclose(parametric_rr_release, round(parametric_rr_release/dt)*dt, rel_tol=0, abs_tol=1e-6*dt):
        raise ValueError("release_time must be an integer multiple of dt.")
    if not math.isfinite(parametric_rr_precool) or (parametric_rr_precool != 0 and parametric_rr_precool < 15*dt):
        raise ValueError("SisyphusPreRelease_duration must be zero or at least 15*dt.")
    if not math.isfinite(parametric_rr_extra_hold) or parametric_rr_extra_hold < 0:
        raise ValueError("holdTime_between_images_1_2 must be finite and nonnegative.")

# Optional continuous Sisyphus cooling during either PH mode.
# Default False preserves the existing PH and PH+RR sequences.
parametric_cooling = bool(GLOBALS["Parametric_heating"] and GLOBALS["second_shot"] and GLOBALS.get("Parametric_heating_cooling", False))
if parametric_cooling:
    if not (sel_tweezer and sel_fluo_image and sel_imaging_beam == "abs" and not sel_abs_image and co and "orca" in sel_camera_fluo and "orca_extra" not in sel_camera_fluo and not GLOBALS["third_shot"]):
        raise ValueError("Parametric_heating_cooling requires two-image ORCA tweezer fluorescence.")
    if GLOBALS["n_loop"] != 1:
        raise ValueError("Use n_loop=1 for Parametric_heating_cooling.")
    active_modes = [mode for mode in ("RR_oscillation", "MJ0_Spectroscopy", "MJ1_Spectroscopy", "MJ0_after_rearrangement", "release_recapture", "rearrangement", "vacuum_lifetime", "vacuum_dark_lifetime") if GLOBALS.get(mode, False)]
    if active_modes:
        raise ValueError("Parametric_heating_cooling conflicts with: " + ", ".join(active_modes))
    ph_cooling_precool = float(GLOBALS.get("SisyphusPreRelease_duration", 0.0))
    if not math.isfinite(ph_cooling_precool) or (ph_cooling_precool != 0 and ph_cooling_precool < 15*dt):
        raise ValueError("SisyphusPreRelease_duration must be zero or at least 15*dt.")
    if not math.isclose(ph_cooling_precool, round(ph_cooling_precool/dt)*dt, rel_tol=0, abs_tol=1e-6*dt):
        raise ValueError("SisyphusPreRelease_duration must be an integer multiple of dt.")

# RR uses the standard two-image ORCA sequence, as does Parametric_RR.
if rr_oscillation:
    if not (GLOBALS["second_shot"] and sel_tweezer and sel_fluo_image and sel_imaging_beam == "abs" and not sel_abs_image and co and "orca" in sel_camera_fluo and "orca_extra" not in sel_camera_fluo):
        raise ValueError("RR_oscillation requires the standard two-image ORCA tweezer fluorescence sequence.")
    conflicting_modes = ["Parametric_heating", "Parametric_RR", "MJ0_Spectroscopy", "MJ1_Spectroscopy", "MJ0_after_rearrangement", "release_recapture", "rearrangement", "third_shot", "vacuum_lifetime", "vacuum_dark_lifetime"]
    active_modes = [f"{mode} = {GLOBALS[mode]!r} ({type(GLOBALS[mode]).__name__})" for mode in conflicting_modes if GLOBALS.get(mode, False)]
    if active_modes:
        raise ValueError("RR_oscillation conflicts with: " + ", ".join(active_modes))
    if GLOBALS["n_loop"] != 1:
        raise ValueError("Use n_loop=1 for RR_oscillation.")

# Shared two-trigger SLM protocol. The separate Blink program displays A
# before the shot, then queues B and A. No extra startup rising edge.
slm_switching = bool(GLOBALS["second_shot"] and ((rr_oscillation and rr_oscillation_slm) or (GLOBALS["Parametric_heating"] and ph_slm)))
slm_update_times = []
slm_trigger_width = 100*us
slm_settle_time = 10*ms
if slm_switching:
    slm_settle_time = float(GLOBALS.get("SLM_settle_time", 10*ms))
    if not math.isfinite(slm_settle_time) or slm_settle_time < 10*ms:
        raise ValueError("SLM_settle_time must be finite and at least 10 ms.")
    if not math.isclose(slm_settle_time, round(slm_settle_time/dt)*dt, rel_tol=0, abs_tol=1e-6*dt):
        raise ValueError("SLM_settle_time must be an integer multiple of dt.")

def slm_update(when, label):
    SLM_trigger.go_high(when)
    SLM_trigger.go_low(when + slm_trigger_width)
    slm_update_times.append(when)
    ready = when + slm_trigger_width + slm_settle_time
    print(f"SLM trigger {len(slm_update_times)}: {label} at {when/ms:.6f} ms; settled by {ready/ms:.6f} ms (programmed)")
    return ready

start()
t+=dt

# Close the blue imaging shutter before preparing the MOT beams.
Shutter_ImagingBlue.go_high(t)

# Existing closing time is 10 ms; allow another 2 ms margin.
t += shutter_time_close + 2*dt

awg_trigger.go_low(t)
if slm_switching:
    SLM_trigger.go_low(t)
# Always provide the VVA bias, including when heating is disabled.
vva_segment(
    t,
    frequency=0,
    amplitude=0,
    offset=GLOBALS["Parametric_Carrier_Amp"],
)
# Keep QRF selected throughout shot startup.
RF_switch_QRF_gate.go_high(t)
RF_switch_AWG_gate.go_low(t)

t += dt
PID_Tweez_HOLD_TTL(t, False)  # Normal feedback before loading/imaging.
t += GLOBALS['stop_buffering_time']
t+=dt
TABLE_MODE_ON('RedMOT', t)
t += dt
TABLE_MODE_ON('Sisyphus', t)
#Setpoint_Sisyphus.constant(t,SISYPHUS_SETPOINT_V)
t += dt
set_MOGLABS_ready(t)
t+=dt
t=set_CompCoils(t, "ON")
MOT_Blue3D_Shutter_TTL(t, True)   
# t+=dt +500*ms #+ Orca_preparation_time

# Additional ORCA preparation time for Blue MOT-only experiments.
if sel_mot_blue and not sel_mot_red and not sel_mot_red_sf and not sel_tweezer:
    t += dt + 50*ms
else:
    t += dt

# WAIT() sets data bit 30: select that bit as the stop trigger.
# For this test, start immediately when BLACS starts the shot.
# Reserve in_0 for restarting after WAIT.
# main_board.set_start_trigger('None', 'low level')

# # Pause when the programmed WAIT bit is reached.
# main_board.set_stop_trigger('data bits 28-31','offset bit 0')

# # Restart using the physical in_0 connector.
# main_board.set_restart_trigger('input 0','rising edge')

# # Monitor WAIT on the physical out_0 connector.
# main_board.set_ctrl_out({'output 0': ('fixed', 'high level')})

t+= GLOBALS["start_buffering_time"]
if sel_tweezer:
    # Keep the shutter closed during the existing PID preparation.
    t+=dt
    BlueImaging_AOM_TTL(t + dt, True)
    PID_blue_HOLD_TTL(t + 2*dt, False)

    if GLOBALS["LAC"]:
        initial_blue_setpoint = GLOBALS["Blue_LACPower_SetPoint"]
    else:
        initial_blue_setpoint = GLOBALS["ImagingFluo_SetPoint"]

    Setpoint_imaging.constant(t + 3*dt, initial_blue_setpoint)

else:
    # Prepare the imaging power behind the closed shutter.
    t+=dt

    BlueImaging_AOM_TTL(t + dt, True)
    PID_blue_HOLD_TTL(t + 2*dt, False)

    Setpoint_imaging.constant(
        t + 3*dt,
        GLOBALS["ImagingFluo_SetPoint"],
    )

    # Allow the PID to settle, then store its output.
    PID_blue_HOLD_TTL(
        t + 4*dt + pid_settle_time,
        True,
    )

    # Wait 100 us after engaging HOLD before removing the light.
    BlueImaging_AOM_TTL(
        t + 3*dt + pid_settle_time + pid_hold_before_aom_off,
        False,
    )

    # Begin opening the shutter after the AOM is dark.
    Shutter_ImagingBlue.go_low(
        t + 3*dt
        + pid_settle_time
        + pid_hold_before_aom_off
        + aom_dark_before_shutter
    )

for i in range(0,GLOBALS['n_loop']):

    t+=5*dt
    COILScomp_SwitchON_TTL(t, True)
    print(f"CompCoils Z update: {(t+10*us+2*dt)/ms:.6f} ms")
    set_CompCoils(t+5*us, "ON")
    # MOT_Red3D_Switch_TTL(t, True)      #Global rf switch. obsolete
    t+=dt
    Tweezers_AOM_TTL(t, True) #TODO: fix awg trigger
    t+=dt
    if sel_tweezer_always_on:
        Twizzi_Switch_TTL(t, False)
    else:
        Twizzi_Switch_TTL(t, True)
    t+=dt
    Re707_AOM_TTL(t, True)
    t+=dt
    Re679_AOM_TTL(t, True)
    t+=dt

    if shieldSingle:
        NEW_TABLE_LINE('RedMOT', t, GLOBALS['Red_MOT_Frq_fin']/1e6, GLOBALS['Red_MOT_Pow_fin'])

        t+=5*dt

        MOT_Red3D_multiFrq_TTL(t, False) 
        MOT_Red3D_singleFrq_TTL(t, True) 
        MOT_Red3D_singleFrq_TTL(t+GLOBALS['loadTime_BlueMOT'], False)

    if shieldMulti:
        # MOT_Red3D_AOM_TTL(t, False)     
        t+=dt
        # MOT_Red3D_AOM_TTL(t, True, mode='multiFrq')
        # MOT_Red3D_AOM_TTL(t+GLOBALS['loadTime_BlueMOT'], False)
        MOT_Red3D_multiFrq_TTL(t, True)
        MOT_Red3D_singleFrq_TTL(t, False)        
        MOT_Red3D_multiFrq_TTL(t+GLOBALS['loadTime_BlueMOT'], False) 

    ##### BLUE MOT #################
    if sel_mot_blue:
        print("Blue MOT")
    
        t=BlueMot_load(t, GLOBALS['loadTime_BlueMOT'])

        MOT_Blue2D_AOM_TTL(t-GLOBALS['TwoD_DELAY']+dt, False)
        MOT_Blue3D_AOM_TTL(t, False)
        t+=dt
        MOT_Blue3D_Shutter_TTL(t-1*msec, True)

        t+=dt
        COILSmain_Voltage(t, 0)
        t+=dt
        COILSmain_Current(t,0)
        t+=1*usec # the switch needs a 1 usec delay from the power supply switch-off
        COILSmain_SwitchON_TTL(t, False)
        t+=3*dt
        MOT_Blue3D_AOM_TTL(t+1.6*msec, True)

        if not GLOBALS['repumpers_always_on']:
            t+=dt
            Re707_AOM_TTL(t, False)
            t+=dt
            Re679_AOM_TTL(t, False)
            t+=dt
        
        fluo_delay=10*msec

    if sel_mot_red:
        ##### MULTI RED MOT #################
        MOT_Red3D_AOM_TTL(t, False)        #Luca moved this part here to turn on the comb even during the switching off
        t+=dt
        MOT_Red3D_singleFrq_TTL(t, False) 
        t+=dt
        MOT_Red3D_multiFrq_TTL(t, True)

        ##########
        t+=300*usec 
        COILSmain_SwitchON_TTL(t, True)
        t+=dt
        COILSmain_Voltage(t, GLOBALS['coils_voltage_ctrl_red'])          #Turn on the COILSmain at 10 A, roughly 5 G/cm
        t+=dt 
        COILSmain_Current(t, GLOBALS['coils_current_ctrl_red'])          #Turn on the COILSmain at 10 A, roughly 5 G/cm
        ###########

        t+=GLOBALS['MOT_RED_BB_duration']
        MOT_Red3D_multiFrq_TTL(t, False)
        t+=dt

        if sel_mot_red_sf:
            ##### SINGLE RED MOT #################    
            n_steps=GLOBALS['Red_MOT_SF_nSteps']
            frq_i=GLOBALS['Red_MOT_Frq_ini'] #72.5e6#center of BroadBand Red MOT comb (MHz)
            frq_f=GLOBALS['Red_MOT_Frq_fin']
            pow_i=GLOBALS['Red_MOT_Pow_ini']
            pow_f=GLOBALS['Red_MOT_Pow_fin']
            red_duration=GLOBALS['MOT_RED_SF_duration']
            if n_steps==1:
                NEW_TABLE_LINE('RedMOT', t-10*usec, frq_f/1e6, pow_f)
                MOT_Red3D_singleFrq_TTL(t, True)
                t+=GLOBALS['MOT_RED_SF_duration']
            else:
                MOT_Red3D_singleFrq_TTL(t, True)
                for i in range(int(n_steps)):
                    NEW_TABLE_LINE('RedMOT', t-6*usec, (frq_i + (frq_f-frq_i)*i/n_steps)/1e6, pow_i + (pow_f-pow_i)*i/n_steps) #GLOBALS['Red_MOT_Pow_fin']+(n_steps-i)/n_steps*GLOBALS['Red_MOT_Pow_fin']*0.15
                    t+=red_duration/n_steps
            t+=dt    

            if True: #cooling by ramping down RED beam power
                NEW_TABLE_LINE('RedMOT', t, frq_f/1e6, pow_f*9/10)
                t+=red_duration/10
                NEW_TABLE_LINE('RedMOT', t, frq_f/1e6, pow_f*8.5/10)
                t+=red_duration/10
                NEW_TABLE_LINE('RedMOT', t, frq_f/1e6, pow_f*8/10)
                t+=red_duration/10
                # NEW_TABLE_LINE('RedMOT', t, frq_f/1e6, pow_f*7/10)
                t+=red_duration/8
                
    
            # MOT_Red3D_Switch_TTL(t, False)   #Global rf switch. obsolete     

            if GLOBALS['MOT_Spectroscopy']:
                    NEW_TABLE_LINE('RedMOT', t,(GLOBALS['Red_MOT_Frq_fin']+0.5*GLOBALS['MOT_RED_spectroscopy_frq'])/1e6, GLOBALS['MOT_RED_spectroscopy_pow'])
            else:
                MOT_Red3D_singleFrq_TTL(t, False)

            t += dt

            # MOT_Red3D_singleFrq_TTL(t, False)
            # t+=dt

            fluo_delay=GLOBALS['fluo_delay']

        #### RED MOT Turn Off
        COILSmain_Current(t, 0)
        t+=dt 
        COILSmain_SwitchON_TTL(t, False)
        # if GLOBALS['blow_atoms']:
        #     set_CompCoils_QuantizationAxis(t+dt+dt, "ON", GLOBALS['QuantizAxis_ramp_duration'], v_step_size=0.01)

        if GLOBALS['QuantAxis']:
            t += 10*dt
            t += set_CompCoils_QuantizationAxis(t+dt, "ON", GLOBALS['QuantizAxis_ramp_duration'])
            if sel_tweezer:
                t+=15*msec

        if sel_tweezer:
            # Setpoint_Tweezer.constant(t,GLOBALS['Tweezer_setpoint']) #controll the tweezer setpoint for the PID

            fluo_delay=10*msec
            ##### Tweezers loading #################
            t-=GLOBALS['TweezerLoading_duration']

            Twizzi_Switch_TTL(t, False)
            t+=dt
            # t-=500*ms
            # awg_trigger.go_high(t) # Trigger the AWG to start the sequence
            # awg_trigger.go_low(t + 2*usec) # Trigger the AWG to start the sequence
            Tweezers_AOM_TTL(t+dt, True)

            t+=GLOBALS['TweezerLoading_duration']
            #set_CompCoils(t+5*us, "OFF")    

            start_tweezer_time=t
            # Tweezers_AOM_TTL(t+dt, False)

            t+=4*dt 

            # Bfiled_test(t+dt, "ON")
       
            t+=4*dt 


            if GLOBALS["LAC"]:
                
                delta_cooling = 1*ms
                delta_imaging = 1.2*ms

                # Keep the original red LAC start time.
                t += dt
                t += 5*dt

                lac_start = t
                lac_end = lac_start + GLOBALS["LAC_duration"]
                lac_cycle_time = delta_cooling + delta_imaging

                number_of_lac_cycles = int(
                    round(GLOBALS["LAC_duration"] / lac_cycle_time)
                )

                actual_lac_duration = number_of_lac_cycles * lac_cycle_time
                lac_end = lac_start + actual_lac_duration

                # ---------------------------------------------------------
                # Prepare the blue imaging PID before red and blue LAC start -- same as for imaging code
                # ---------------------------------------------------------
                first_blue_lac_pulse = lac_start + delta_cooling

                setpoint_time = (
                    first_blue_lac_pulse
                    - shutter_time_open
                    - aom_dark_before_shutter
                    - pid_hold_before_aom_off
                    - pid_settle_time
                    - 2*dt
                )

                Setpoint_imaging.constant( setpoint_time, GLOBALS["Blue_LACPower_SetPoint"], )

                PID_blue_HOLD_TTL( setpoint_time + 2*dt + pid_settle_time, True )

                BlueImaging_AOM_TTL( setpoint_time + 2*dt + pid_settle_time + pid_hold_before_aom_off,  False, )

                Shutter_ImagingBlue_TTL( first_blue_lac_pulse - shutter_time_open, False,)

                # ----------------------------------
                # Start the continuous red LAC table
                # ----------------------------------

                Setpoint_Sisyphus.constant(lac_start, SISYPHUS_LAC_SETPOINT_V)
                red_lac_duration = NEW_TABLE_LINE("Sisyphus", lac_start + 2*dt, ( GLOBALS["Red_MOT_Frq_fin"]+ 0.5*GLOBALS["LAC_Frq"] ) / 1e6, SISYPHUS_QRF_POWER_DBM, actual_lac_duration)


                # --------------------------------------
                # Pulse blue while red LAC remains active
                # --------------------------------------

                tt = lac_start
                while tt + delta_cooling + delta_imaging <= lac_end:
    
                    # Blue remains off and HOLD stays engaged during cooling.
                    tt += delta_cooling

                    # Turn on the blue light using the held PID output.
                    BlueImaging_AOM_TTL(tt, True)

                    # # Release HOLD after the light has appeared.
                    PID_blue_HOLD_TTL(tt + dt, False)

                    # Freeze the corrected output 100 us before AOM-off.
                    PID_blue_HOLD_TTL(
                        tt + delta_imaging - pid_hold_before_aom_off,
                        True,
                    )

                    # End the blue pulse with HOLD already engaged.
                    tt += delta_imaging
                    BlueImaging_AOM_TTL(tt, False)

                # NEW_TABLE_LINE returned the actual red duration.
                t += red_lac_duration
                # NEW_TABLE_LINE lowers Sisyphus_gate at lac_end.
                # Wait one dt, then trigger the zero-power table entry.
                t += dt
                sisyphus_off_and_zero(t)


                # Keep the original post-red timing.
                t += 2*dt


                # ----------------
                # End blue LAC
                # ----------------a

                Shutter_ImagingBlue_TTL(t, True)
                t += shutter_time_close

                # Relock the PID behind the closed shutter.
                BlueImaging_AOM_TTL(t, True)
                PID_blue_HOLD_TTL(t + dt, False)
                Setpoint_imaging.constant(
                    t + 2*dt,
                    GLOBALS["ImagingFluo_SetPoint"],
                )
                #Setpoint_Sisyphus.constant(t + 3*dt, SISYPHUS_IMG_SETPOINT_V)
                t += 2*dt + pid_settle_time
                                # Store the settled imaging output.
                PID_blue_HOLD_TTL(t, True)
                t += pid_hold_before_aom_off

                # Turn off the AOM before opening the shutter.
                BlueImaging_AOM_TTL(t, False)
                t += aom_dark_before_shutter

                # Open the shutter and wait until it is fully open.
                Shutter_ImagingBlue_TTL(t, False)
                t += shutter_time_open

                # Precooling before imaging.
                Setpoint_Sisyphus.constant(t, SISYPHUS_PRECOOL_SETPOINT_V)
                t += NEW_TABLE_LINE('Sisyphus', t + 2*dt, ( GLOBALS['Red_MOT_Frq_fin'] + 0.5 * GLOBALS['SisyphusPrecool_Frq'] ) / 1e6, SISYPHUS_QRF_POWER_DBM, 20 * ms)

                t += 5 * dt
                sisyphus_off_and_zero(t)


                t += 2 * dt

                # Prevent the later imaging-time rewind from entering precooling.
                imaging_ready_time = t


                # ---------------------------------------------------------
                # Change from the LAC setpoint to the imaging setpoint.
                # The shutter is closed and the AOM is already on.
                # ---------------------------------------------------------

                # imaging_pid_feedback_start = t + dt
            # else:
                
            #     # ---------------------------------------------------------
            #     # No LAC: prepare the imaging PID directly.
            #     # The imaging shutter must already be closed.
            #     # ---------------------------------------------------------
            #     # The shutter must already be closed.
            #     # Establish AOM-on and active-feedback states.
            #     # Shutter must already be closed.

            #     # Turn the AOM on behind the closed shutter.
            #     BlueImaging_AOM_TTL(t + dt, True)

            #     # Ensure feedback is active.
            #     PID_blue_HOLD_TTL(t + 2*dt, False)

            #     # Change the setpoint while feedback is active.
            #     Setpoint_imaging.constant(
            #         t + 3*dt,
            #         GLOBALS["ImagingFluo_SetPoint"],
            #     )

            #     imaging_pid_feedback_start = t + 3*dt
                
            t+=4*dt 

            
            t+=GLOBALS['holdTime_fluoImg'] #to not see mot fluo # wait for the fluo imaging to evaluate the trap lifetime
            t+=10*dt
            


    ##### ALL OFF #################  IMAGING SECTION STARTS HERE
    if not sel_tweezer:
        t += GLOBALS['TOF']  # wait for time of flight

        if GLOBALS['blow_atoms']:
            Setpoint_Sisyphus.constant(t, SISYPHUS_PRECOOL_SETPOINT_V)
            t+=NEW_TABLE_LINE('Sisyphus', t + 2*dt, (GLOBALS['Red_MOT_Frq_fin']+0.5*GLOBALS['SisyphusPrecool_Frq'])/1e6, SISYPHUS_QRF_POWER_DBM, 2*ms)
            TABLE_MODE_OFF('Sisyphus', t+5*dt)

        
    if sel_fluo_image:
        if not sel_abs_image and not sel_tweezer: # if no absorption imaging, we can use the same beam for fluorescence, otherwise we can change the frequency and power for fluorescence 
            ImagingBeam.DDS.setfreq(t, GLOBALS['ImagingFluo_Frq']/1e6*1e3)
            ImagingBeam.DDS.setamp(t, GLOBALS['ImagingFluo_Pow']*1e2)
            # ImagingTweezBeam.DDS.setfreq(t,GLOBALS['ImagingFluo_Frq']/1e6*1e3)
            # ImagingTweezBeam.DDS.setamp(t, GLOBALS['ImagingFluo_Pow']*1e2)

        t+=GLOBALS['FluoImaging_duration'] # tweezer or MOT stays on during fluo imaging

        #t_ahead_fluoimag = GLOBALS['QuantizAxis_ramp_duration'] + GLOBALS['FluoImaging_duration'] + 10*dt # matches RedMot single freq duration comprehensive of delay introduced by the coils switch-off
        quant_axis_rewind = (
            GLOBALS['QuantizAxis_ramp_duration']
            if sel_mot_red and GLOBALS['QuantAxis']
            else 0
        )

        t_ahead_fluoimag = quant_axis_rewind + GLOBALS['FluoImaging_duration'] + 10*dt
        #  GLOBALS['QuantizAxis_ramp_duration'] removed this because thisshouldnt be here as it is already set BEFORE with QuantAxis being set to TRUE, but either way, having it here only works if we are doing no lac -- Shawn
        t-=t_ahead_fluoimag ########### TIME MACHINE  ############################ for Fluorescence

        # Ramp selected compensation coils to value that sets Quantization axis for imaging
        # LAC preparation established the earliest valid imaging time.
        if GLOBALS["LAC"]:
            t = max(t, imaging_ready_time)

        if sel_imaging_beam=="abs":
            if sel_tweezer:
                if not GLOBALS['repumpers_always_on']:
                    t+=dt
                    # Re707_AOM_TTL(t, True)
                    # t+=dt
                    # Re679_AOM_TTL(t, True)
                    t+=dt
                ImagingBeam.DDS.setfreq(t,GLOBALS['ImagingTweez_Frq']/1e6*1e3)
                ImagingBeam.DDS.setamp(t, GLOBALS['ImagingTweez_Pow']*1e2)
                print(GLOBALS['ImagingTweez_Frq'])

                delta_imaging=GLOBALS['FluoImgPulse_Dt']
                delta_cooling=GLOBALS['FluoImgCooling_Dt']
                tt=t

                print(f"Start imaging Sisyphus: {t} us")

                Setpoint_Sisyphus.constant(t, SISYPHUS_IMG_SETPOINT_V)
                #NEW_TABLE_LINE('Sisyphus', t + 2*dt, (GLOBALS['Red_MOT_Frq_fin']+0.5*GLOBALS['SisyphusImg_Frq'])/1e6, SISYPHUS_QRF_POWER_DBM, GLOBALS['FluoImaging_duration'])
                imaging_red_freq = (GLOBALS["Red_MOT_Frq_fin"] + 0.5 * GLOBALS["SisyphusImg_Frq"]) / 1e6

                if not (GLOBALS["MJ1_Spectroscopy"] or GLOBALS.get("RR_oscillation", False) or parametric_rr or (parametric_cooling and GLOBALS["FluoCoolingPulsing"])):
                    NEW_TABLE_LINE("Sisyphus", t + 2*dt, imaging_red_freq, SISYPHUS_QRF_POWER_DBM, GLOBALS["FluoImaging_duration"])
                elif not GLOBALS["FluoCoolingPulsing"]:
                    NEW_TABLE_LINE("Sisyphus", t + 2*dt, imaging_red_freq, SISYPHUS_QRF_POWER_DBM)

                if not GLOBALS["LAC"]:
                    first_imaging_start = t

                    PID_blue_HOLD_TTL(first_imaging_start - shutter_time_open - aom_dark_before_shutter - pid_hold_before_aom_off, True)

                    BlueImaging_AOM_TTL(first_imaging_start - shutter_time_open - aom_dark_before_shutter, False)

                    Shutter_ImagingBlue_TTL(first_imaging_start - shutter_time_open + dt, False)

                while tt-t < GLOBALS['FluoImaging_duration'] - dt/2: #dt/2 added for floating point tolerance

                    if GLOBALS['FluoCoolingPulsing']:  #alternating cooling during fluorescence
                        NEW_TABLE_LINE('Sisyphus', tt+dt, (GLOBALS['Red_MOT_Frq_fin']+0.5*GLOBALS['SisyphusImg_Frq'])/1e6, SISYPHUS_QRF_POWER_DBM)
                        tt+=delta_cooling
                        TABLE_MODE_OFF('Sisyphus', tt) 
                    else:
                        tt+=delta_cooling # First imaging starts at t + delta_cooling
 
                    # Start the blue imaging pulse.
                    BlueImaging_AOM_TTL(tt, True)

                    # Release HOLD one dt after the light turns on
                    PID_blue_HOLD_TTL(tt + dt, False)

                    # Hold the PID value 100 us before pulse end.
                    PID_blue_HOLD_TTL(tt + delta_imaging - pid_hold_before_aom_off, True) # pid_hold_before_aom_off=100us
                    # End the imaging pulse.
                    BlueImaging_AOM_TTL(tt + delta_imaging, False)
                    tt += delta_imaging

               # TABLE_MODE_OFF('Sisyphus', tt)  #solution that turns off Sisyphus beam
                # End 6x6 cooling immediately after Image 1
                if GLOBALS["rearrangement"] or ((GLOBALS["MJ1_Spectroscopy"] or GLOBALS.get("RR_oscillation", False) or parametric_rr) and not GLOBALS["FluoCoolingPulsing"]):
                    first_sisyphus_off = tt + dt
                    TABLE_MODE_OFF("Sisyphus", first_sisyphus_off)
                if rr_oscillation or parametric_rr:
                    Setpoint_Sisyphus.constant(tt + 2*dt, 0.0)

                tt += 2*dt
                # ---------------------------------------------------------
                # PID relock after image 1
                # ---------------------------------------------------------

                # Close shutter while blue AOM is off
                Shutter_ImagingBlue_TTL(tt + 2*dt, True)
                tt += 2*dt + shutter_time_close

                pid_relock_start = tt

                # Turn AOM on behind the closed shutter
                BlueImaging_AOM_TTL(pid_relock_start, True)

                # Release sample/hold so PID can correct
                PID_blue_HOLD_TTL(
                    pid_relock_start + dt,
                    False,
                )

                # Freeze PID shortly before switching AOM off
                PID_blue_HOLD_TTL(
                    pid_relock_start
                    + pid_relock_duration
                    - pid_hold_before_aom_off,
                    True,
                )

                # Explicitly end the 5 ms relock pulse
                BlueImaging_AOM_TTL(
                    pid_relock_start + pid_relock_duration,
                    False,
                )

                tt = pid_relock_start + pid_relock_duration
                tt += 2*dt

                first_image_pid_ready_time = tt
                first_image_sequence_end = tt

                if not GLOBALS['repumpers_always_on']:
                    tt+=dt
                    # Re707_AOM_TTL(tt, False)
                    # tt+=dt
                    # Re679_AOM_TTL(tt, False)
                    tt+=dt

                # print(f"End Sisyphus: {tt} us")
                print(f"FluoImaging_duration: {GLOBALS['FluoImaging_duration']} us")
            else:
                if not sel_abs_image:
                    BlueImaging_AOM_TTL(t,True)
                    BlueImaging_AOM_TTL(t+GLOBALS['FluoImaging_duration'], False)
        elif sel_imaging_beam=='tweez':
            BlueImagingTweez_AOM_TTL(t, True)
            BlueImagingTweez_AOM_TTL(t+GLOBALS['FluoImaging_duration']+dt, False)

        elif sel_imaging_beam=='3Dmot':
            MOT_Blue3D_AOM_TTL(t, True)
            MOT_Blue3D_AOM_TTL(t+GLOBALS['FluoImaging_duration']+dt, False)
        
        if 'andor' in sel_camera_fluo: 
            # Andor camera needs 20 ms to clean sensor from previously collected light
            # Andor camera is controlled by Andor Solis
            andor_trigger_delay=20*us # it was originally at 100us but below under 'sel_abs_image' it is 20us so we (Vlad and Shawn) set it here to 20us
            Andor_Camera_fluo_readout=(1024*1024/1e6*sec+1024*2.2*usec)+100*msec # Horizontal readout + vertical shift times + buffer
            Orca_Camera_trigger.go_high(t-andor_trigger_delay)
            Orca_Camera_trigger.go_low(t-andor_trigger_delay+100*usec)
            camera_readout = Andor_Camera_fluo_readout


        if 'orca' in sel_camera_fluo:
            if co:
                Basler_Camera_extra_trigger.go_high(t-fluo_delay-1*msec)
                Basler_Camera_extra_trigger.go_low(t-fluo_delay+dt)

                # ===== ORCA TIMING DIAGNOSTICS START =====
                orca_trigger_time = t + 4*ms - orca_trigger_delay - Orca_Labscript_delay+0*20*ms  ###10 ms delay to avoid scattered light from atoms that are not in the tweezers to be recorded by the camera

                print("\n===== ORCA TIMING =====")
                print(f"Blue MOT: {sel_mot_blue}")
                print(f"BB Red MOT: {sel_mot_red}")
                print(f"SF Red MOT: {sel_mot_red_sf}")
                print(f"QuantAxis: {GLOBALS['QuantAxis']}")
                print(f"QuantAxis ramp: {GLOBALS['QuantizAxis_ramp_duration']/ms:.3f} ms")
                print(f"Fluo start: {t/ms:.3f} ms")
                print(f"ORCA trigger: {orca_trigger_time/ms:.3f} ms")
                print(f"Time rewind: {t_ahead_fluoimag/ms:.3f} ms")
                print(f"Exposure: {GLOBALS['FluoImaging_duration']/ms:.3f} ms")
                print(f"TOF: {GLOBALS['TOF']/ms:.3f} ms")
                print("=======================\n")
                # ===== ORCA TIMING DIAGNOSTICS END =====

                exposure_duration = Orca_Camera.expose(orca_trigger_time, 'TweezFluo', trigger_duration=10, saving=True)+orca_trigger_delay+Orca_Labscript_delay

            else:
                exposure_duration = 100*usec
                Orca_Camera_trigger.go_high(t-orca_trigger_delay)
                Orca_Camera_trigger.go_low(t-orca_trigger_delay+exposure_duration)
                Basler_Camera_extra_trigger.go_high(t-500*usec)
                Basler_Camera_extra_trigger.go_low(t+1*msec)

            camera_readout = Orca_Camera_fluo_readout + exposure_duration

            # else:
            #     exposure_duration = 100*usec
            #     Orca_Camera_trigger.go_high(t-orca_trigger_delay) 
            #     Orca_Camera_trigger.go_low(t-orca_trigger_delay + exposure_duration) 
            #     Basler_Camera_extra_trigger.go_high(t-500*usec)
            #     Basler_Camera_extra_trigger.go_low(t+1*msec)
            # camera_readout=Orca_Camera_fluo_readout + exposure_duration

        if 'basler_abs' in sel_camera_fluo:
            Basler_Camera_abs.expose(t-100*usec+5*usec,'Fluo', frametype='tiff')
            camera_readout = 0

        if 'basler_fluo' in sel_camera_fluo:
            if cb_fluo:
                Basler_Camera_fluo.expose(t-100*usec+5*usec,'Fluo', frametype='tiff')
            else:
                Basler_Camera_fluo_trigger.go_high(t-100*usec-5*usec)
                Basler_Camera_fluo_trigger.go_low(t+1*msec)
            camera_readout = 0

        if 'basler_extra' in sel_camera_fluo:
            if cb_extra:
                Basler_Camera_extra.expose(t+500*usec+5*usec,'Fluo', frametype='tiff')
            else:
                Basler_Camera_extra_trigger.go_high(t-100*usec-5*usec)
                Basler_Camera_extra_trigger.go_low(t+1*msec-dt)
            camera_readout = 0

        elif "orca_extra" in sel_camera_fluo:
            Basler_Camera_extra.expose(t+500*usec+5*usec,'Fluo', frametype='tiff')
            t+=Orca_Camera.expose(t-orca_trigger_delay-Orca_Labscript_delay,'TweezFluo', trigger_duration=10, saving=True)+orca_trigger_delay+Orca_Labscript_delay #+5 for sync with fluo

        t += GLOBALS['FluoImaging_duration'] + camera_readout
        t += t_ahead_fluoimag ############### TIME MACHINE  ############################

        # Continue after all first-image events have finished.
        # Continue after all first-image events have finished.
        if sel_tweezer and sel_imaging_beam == "abs":
            t = max(t, tt)

        # ============================================================
        # REARRANGEMENT AFTER IMAGE 1
        # ============================================================

        if GLOBALS["rearrangement"]:
    
            post_im1_cooling_enabled = bool(GLOBALS["rearr_PostIm1Cooling"])
            post_im1_cooling_duration = GLOBALS["rearr_PostIm1Cooling_duration"]
            post_im1_cooling_frq = GLOBALS["rearr_PostIm1Cooling_Frq"]
            post_im1_cooling_setpoint = safe_setpoint(GLOBALS["rearr_PostIm1Cooling_SetPoint"], "PostIm1 Sisyphus", 0.85)

            if post_im1_cooling_duration <= 0:
                raise ValueError("PostIm1Cooling_duration must be positive")

            if post_im1_cooling_enabled and GLOBALS["MJ0_Spectroscopy"]:
                raise ValueError("Disable MJ0_Spectroscopy when using PostIm1Cooling.")

            # Start after Image 1.
            post_im1_cooling_start = first_sisyphus_off + 10*dt
            post_im1_cooling_end = post_im1_cooling_start + (post_im1_cooling_duration if post_im1_cooling_enabled else 0)

            if post_im1_cooling_enabled:
                Setpoint_Sisyphus.constant(post_im1_cooling_start, post_im1_cooling_setpoint)
                actual_duration = NEW_TABLE_LINE("Sisyphus", post_im1_cooling_start + 5*dt, (GLOBALS["Red_MOT_Frq_fin"] + 0.5*post_im1_cooling_frq)/1e6, SISYPHUS_QRF_POWER_DBM, post_im1_cooling_duration)

                post_im1_cooling_end = post_im1_cooling_start + 5*dt + actual_duration

                if actual_duration > post_im1_cooling_duration + dt:
                    raise ValueError("Post-Im1 cooling exceeded its reserved interval")

                TABLE_MODE_OFF("Sisyphus", post_im1_cooling_end + 2*dt)

            # Reserve the same cooling interval when disabled.
            rearrangement_start = post_im1_cooling_end + 12*dt

            rearrangement_duration =70*ms
            # if post_im1_cooling_enabled:
            #     rearrangement_duration += 20*ms

            rearrangement_end = rearrangement_start + rearrangement_duration

            t = max(t, rearrangement_end)
        # mJ = 0 LOSS SPECTROSCOPY
        #
        # Sequence:
        # first image
        # -> red Sisyphus-only spectroscopy pulse
        # -> second image
        #
        # Scan MJ0_Spectroscopy_Frq.
        # Blue imaging light remains blocked during this pulse.
        # ============================================================
    if GLOBALS["MJ0_Spectroscopy"]:
        
        if not GLOBALS["second_shot"]:
            raise ValueError(
                "MJ0 spectroscopy requires second_shot = True."
            )

        print("mJ=0 loss spectroscopy")

        # Start MJ0 after the first-image PID relock.
        # Until this point the Sisyphus beam simply remains at
        # SisyphusImg_Frq / SisyphusImg_Pow.
        mj0_start = first_image_sequence_end

        mj0_duration = GLOBALS["MJ0_Spectroscopy_duration"]

        # ---------------------------------------------------------
        # Switch Sisyphus beam from normal cooling -> MJ0 parameters
        # ---------------------------------------------------------
        Setpoint_Sisyphus.constant(mj0_start, SISYPHUS_MJ0_SETPOINT_V)
        NEW_TABLE_LINE("Sisyphus", mj0_start + 2*dt, ( GLOBALS["Red_MOT_Frq_fin"] + 0.5 * GLOBALS["SisyphusMJ0_Freq"] ) / 1e6, SISYPHUS_QRF_POWER_DBM, mj0_duration)

        mj0_end = mj0_start + mj0_duration

        # The previous table trigger goes low at mj0_end.
        # Give it a tiny low time so the next rising edge is distinct.
        restore_time = mj0_end + 2*dt

        # ---------------------------------------------------------
        # Restore normal Sisyphus imaging/cooling parameters
        # ---------------------------------------------------------
        Setpoint_Sisyphus.constant(restore_time, SISYPHUS_IMG_SETPOINT_V)
        NEW_TABLE_LINE("Sisyphus", restore_time + 2*dt, ( GLOBALS["Red_MOT_Frq_fin"] + 0.5 * GLOBALS["SisyphusImg_Frq"] ) / 1e6, SISYPHUS_QRF_POWER_DBM)

        mj0_end = restore_time + 2*dt

        # Do not move t backwards.
        t = max(t, mj0_end)
    # ============================================================
    # mJ = Â±1 COOLING SPECTROSCOPY
    # Image 1 -> 461 heating -> scanned 689 cooling
    # -> release/recapture -> restore imaging cooling -> Image 2
    # ============================================================

    # ============================================================
    # mJ = ±1 COOLING SPECTROSCOPY
    #
    # Image 1
    # -> 461 nm heating
    # -> scanned 689 nm cooling
    # -> tweezer PID sample-and-hold
    # -> release and recapture
    # -> restore normal Sisyphus cooling
    # -> Image 2
    # ============================================================

    # ========================================================
    # MJ1 SPECTROSCOPY BETWEEN IMAGE 2 AND IMAGE 3
    # ========================================================

    if GLOBALS["MJ1_Spectroscopy"]:

        heating_duration = GLOBALS["MJ1_461Heating_duration"]
        cooling_duration = GLOBALS["MJ1_Spectroscopy_duration"]
        release_duration = GLOBALS["MJ1_Recap_Release_duration"] if GLOBALS["release_recapture"] else 0.0

        if not (
            sel_fluo_image
            and sel_tweezer
            and sel_imaging_beam == "abs"
        ):
            raise ValueError(
                "MJ1 spectroscopy requires tweezer fluorescence imaging."
            )

        if GLOBALS["MJ0_Spectroscopy"]:
            raise ValueError(
                "MJ0_Spectroscopy and MJ1_Spectroscopy "
                "cannot both be True."
            )

        if heating_duration <= 0:
            raise ValueError("MJ1 heating duration must be positive.")

        if cooling_duration <= 0:
            raise ValueError("MJ1 cooling duration must be positive.")

        if GLOBALS["release_recapture"] and release_duration <= 0:
            raise ValueError("MJ1 release duration must be positive.")

        # ----------------------------------------------------
        # Start after Image 2 and its blue PID relock.
        #
        # tt is the end of Image 2's relock sequence.
        # ----------------------------------------------------

        mj1_cursor = first_image_sequence_end + 10*dt
        # # ====================================================
        # # 1. FIXED 461 nm HEATING
        # # ====================================================

        # # Open blue imaging shutter.
        # Shutter_ImagingBlue_TTL(mj1_cursor, False)

        # mj1_heating_start = mj1_cursor + shutter_time_open

        # # Apply heating pulse.
        # BlueImaging_AOM_TTL(mj1_heating_start, False)

        # mj1_heating_end = mj1_heating_start + heating_duration

        # # End heating pulse.
        # BlueImaging_AOM_TTL(mj1_heating_end, False)

        # # Close blue imaging shutter.
        # mj1_cursor = mj1_heating_end + aom_dark_before_shutter

        # Shutter_ImagingBlue_TTL(mj1_cursor, False)

        # mj1_cursor += shutter_time_close + 2*dt

        # ====================================================
        # 2. SCANNED 689 nm MJ1 COOLING
        # ====================================================

        mj1_cooling_start = mj1_cursor

        Setpoint_Sisyphus.constant(mj1_cooling_start, SISYPHUS_MJ1_SETPOINT_V)
        actual_mj1_cooling_duration = NEW_TABLE_LINE("Sisyphus", mj1_cooling_start + 2*dt, ( GLOBALS["Red_MOT_Frq_fin"] + 0.5 * GLOBALS["SisyphusMJ1_Freq"] ) / 1e6, SISYPHUS_QRF_POWER_DBM, cooling_duration)

        mj1_cooling_end = mj1_cooling_start + 2*dt + actual_mj1_cooling_duration

        mj1_cursor = mj1_cooling_end + dt

        # Turn off MJ1 cooling.
        TABLE_MODE_OFF("Sisyphus", mj1_cursor)

        mj1_cursor += 2*dt

        # ====================================================
        # 3. TWEEZER RELEASE AND RECAPTURE
        #    WITH PID SAMPLE-AND-HOLD
        # ====================================================
        if GLOBALS["release_recapture"]:
            tweez_hold_margin = max(100*usec, 2*dt)
            mj1_release_start = mj1_cursor
            PID_Tweez_HOLD_TTL(mj1_release_start, True)

            mj1_tweezer_off = mj1_release_start + tweez_hold_margin
            Tweezers_AOM_TTL(mj1_tweezer_off, False)

            mj1_recapture_time = mj1_tweezer_off + release_duration
            Tweezers_AOM_TTL(mj1_recapture_time, True)

            mj1_feedback_resume = mj1_recapture_time + tweez_hold_margin
            PID_Tweez_HOLD_TTL(mj1_feedback_resume, False)
            mj1_cursor = mj1_feedback_resume + 2*dt

        # ====================================================
        # 4. RESTORE NORMAL SISYPHUS COOLING
        # ====================================================

        # Setpoint_Sisyphus.constant(mj1_cursor, SISYPHUS_IMG_SETPOINT_V)
        # NEW_TABLE_LINE("Sisyphus", mj1_cursor + 2*dt, ( GLOBALS["Red_MOT_Frq_fin"] + 0.5 * GLOBALS["SisyphusImg_Frq"] ) / 1e6, SISYPHUS_QRF_POWER_DBM)

        mj1_end = mj1_cursor + 2*dt

        t = max(t, mj1_end)

        print(
            f"MJ1 spectroscopy between Images 2 and 3 completed. "
            f"Release: {release_duration/usec:.3f} us"
        )

    if GLOBALS['second_shot']:
    
        t += dt

        # ========================================================
        # DOUBLE RELEASE AND RECAPTURE - TRAP FREQUENCY
        #
        # Image 1
        # -> Sisyphus precooling
        # -> Sisyphus OFF
        # -> Tweezer PID HOLD
        # -> First release
        # -> Trapped evolution (scanned)
        # -> Second release
        # -> Recapture
        # -> Resume PID feedback
        # -> Restore Sisyphus imaging cooling
        # -> Image 2
        # ========================================================

        if rr_oscillation:

            # ====================================================
            # DOUBLE RELEASE AND RECAPTURE (IM1 -> IM2)
            # ====================================================
            tau1 = float(GLOBALS["RR_oscillation_release_1"])
            tau2 = float(GLOBALS["RR_oscillation_release_2"])
            hold = float(GLOBALS["RR_oscillation_hold"])
            precool_duration = float(GLOBALS["SisyphusPreRelease_duration"])
            extra_hold = float(GLOBALS["holdTime_between_images_1_2"])

            if not all(math.isfinite(x) and x >= 2*dt for x in (tau1, tau2, hold)):
                raise ValueError("RR durations must be finite and at least 2*dt.")
            if not math.isfinite(precool_duration) or (precool_duration != 0 and precool_duration < 15*dt):
                raise ValueError("SisyphusPreRelease_duration must be zero or at least 15*dt.")
            if not math.isfinite(extra_hold) or extra_hold < 0:
                raise ValueError("holdTime_between_images_1_2 must be finite and nonnegative.")

            # Do not silently round the scanned RR durations. Warn if the
            # requested timing is not representable on the FPGA time grid.
            for name, duration in (("release_1", tau1), ("hold", hold), ("release_2", tau2)):
                if not math.isclose(duration, round(duration/dt)*dt, rel_tol=0, abs_tol=1e-6*dt):
                    print(f"WARNING: RR {name} = {duration/us:.6f} us is off the dt grid ({dt*1e6:.6f} us). Check compiled TTL edges.")

            tweez_hold_margin = max(100*usec, 2*dt)
            rr_relock_time = 1*ms
            second_image_base_t = t

            # Same exposure/readout accounting as the working Parametric_RR.
            # IM1 has an additional +10 ms camera offset.
            rr_camera1_exposure_end = orca_trigger_time + orca_trigger_delay + Orca_Labscript_delay + GLOBALS["FluoImaging_duration"] + Orca_extra_exposure
            rr_camera1_ready = rr_camera1_exposure_end + Orca_Camera_fluo_readout + 2*ms
            cursor = max(first_image_sequence_end, rr_camera1_exposure_end) + 10*dt

            # Sisyphus is already OFF and the setpoint is zero after IM1.
            # Only add a new table entry if precooling is requested.
            if precool_duration > 0:
                precool_start = cursor
                Setpoint_Sisyphus.constant(precool_start, SISYPHUS_PRECOOL_SETPOINT_V)
                actual_precool_duration = NEW_TABLE_LINE("Sisyphus", precool_start + 2*dt, (GLOBALS["Red_MOT_Frq_fin"] + 0.5*GLOBALS["SisyphusPrecool_Frq"])/1e6, SISYPHUS_QRF_POWER_DBM, precool_duration)
                precool_off = precool_start + 2*dt + actual_precool_duration + dt
                sisyphus_off_and_zero(precool_off)
                cursor = precool_off + 10*dt  # OFF trigger lasts 5*dt.

            # Freeze the tweezer PID for BOTH releases and the evolution.
            pid_hold_start = cursor
            PID_Tweez_HOLD_TTL(pid_hold_start, True)

            off1 = pid_hold_start + tweez_hold_margin
            # Precooling was on reference A. Switch to B in the dark with
            # the tweezer PID held, then allow the SLM to settle before RR.
            if rr_oscillation_slm:
                off1 = slm_update(off1, "candidate B before RR")
            on1 = off1 + tau1
            off2 = on1 + hold
            on2 = off2 + tau2

            Tweezers_AOM_TTL(off1, False)
            Tweezers_AOM_TTL(on1, True)
            Tweezers_AOM_TTL(off2, False)
            Tweezers_AOM_TTL(on2, True)

            feedback_resume = on2 + tweez_hold_margin
            # Restore A only after the second recapture, still in HOLD.
            if rr_oscillation_slm:
                feedback_resume = slm_update(feedback_resume, "reference A after RR")
            PID_Tweez_HOLD_TTL(feedback_resume, False)
            rr_oscillation_end = feedback_resume + 2*dt
            rr_ready = feedback_resume + rr_relock_time
            t = max(t, rr_ready)

            # Schedule IM2 from absolute times, not just the old rewind.
            preparation_lead = max(shutter_time_open + aom_dark_before_shutter + pid_hold_before_aom_off, orca_trigger_delay + Orca_Labscript_delay - 4*ms)
            rr_earliest_image2 = max(rr_ready + preparation_lead + 10*dt, rr_camera1_ready + orca_trigger_delay + Orca_Labscript_delay - 4*ms + 10*dt)

            # Retain the previous nominal IM2 timing as a lower bound to
            # avoid shortening the existing dark interval unnecessarily.
            rr_nominal_image2 = second_image_base_t - Orca_Camera_fluo_readout - GLOBALS["FluoImaging_duration"] - orca_trigger_delay - Orca_Labscript_delay + 100*ms
            tt = max(rr_nominal_image2, rr_earliest_image2) + extra_hold

            # Restore red cooling exactly as in Parametric_RR.
            # In pulsed mode the imaging loop supplies the QRF table entries.
            Setpoint_Sisyphus.constant(tt - 10*dt, SISYPHUS_IMG_SETPOINT_V)
            if not GLOBALS["FluoCoolingPulsing"]:
                NEW_TABLE_LINE("Sisyphus", tt - 8*dt, imaging_red_freq, SISYPHUS_QRF_POWER_DBM)

            print("\n===== RR OSCILLATION TIMING =====")
            print(f"IM1 exposure end: {rr_camera1_exposure_end/ms:.6f} ms")
            print(f"IM1 camera ready (estimate): {rr_camera1_ready/ms:.6f} ms")
            print(f"Precooling requested: {precool_duration/ms:.3f} ms")
            print(f"Release 1: {tau1/us:.3f} us")
            print(f"Trapped evolution: {hold/us:.3f} us")
            print(f"Release 2: {tau2/us:.3f} us")
            print(f"First tweezer OFF: {off1/ms:.6f} ms")
            print(f"First tweezer ON: {on1/ms:.6f} ms")
            print(f"Second tweezer OFF: {off2/ms:.6f} ms")
            print(f"Second tweezer ON: {on2/ms:.6f} ms")
            print(f"PID HOLD duration: {(feedback_resume-pid_hold_start)/us:.3f} us")
            print(f"Tweezer PID feedback resumes: {feedback_resume/ms:.6f} ms")
            print(f"Image 2 start: {tt/ms:.6f} ms")
            print(f"Recapture to IM2: {(tt-on2)/ms:.6f} ms")
            print("=================================\n")

        elif GLOBALS["Parametric_heating"]:

            # True: both LUT corrections, calibrated for 5–200 kHz.
            # False: direct frequency and amplitude from Runmanager.
            USE_VVA_LUT = True

            frequency = float(GLOBALS["Parametric_Mod_Freq"])  # Already Hz
            carrier = float(GLOBALS["Parametric_Carrier_Amp"])  # DC offset
            requested_amp = float(GLOBALS["Parametric_Mod_Amp"])
            heating_duration = float(GLOBALS["Parametric_Mod_Duration"])

            if not all(np.isfinite(x) for x in (
                frequency, carrier, requested_amp, heating_duration
            )):
                raise ValueError("VVA settings must be finite.")

            if frequency <= 0:
                raise ValueError("Modulation frequency must be positive.")

            if not 0 <= carrier <= 1:
                raise ValueError("VVA DC offset must be between 0 and 1.")

            if requested_amp < 0:
                raise ValueError("Modulation amplitude must be nonnegative.")
            if USE_VVA_LUT:
        
                if not np.isclose(carrier, 0.9, rtol=0, atol=1e-9):
                    raise ValueError("This LUT requires DC offset 0.9.")

                # requested_amp is now the reference amplitude at 300 kHz.
                if not 0 <= requested_amp <= 0.1:
                    raise ValueError(
                        "LUT reference amplitude must be between 0 and 0.1."
                    )

                if not 5e3 <= frequency <= 300e3:
                    raise ValueError(
                        "VVA LUT covers 5–300 kHz. "
                        "Set USE_VVA_LUT = False for direct operation."
                    )

                lut_frequency_hz = 1000 * np.array(
                    list(range(5, 201, 5)) + [300],
                    dtype=float,
                )

                # Estimated sine amplitudes targeting -38.75 dBm
                # at requested_amp = 0.1 and DC offset = 0.9.
                #
                # 5–200 kHz: previous two-pass LUT scaled by 0.45185594.
                # 300 kHz: measured reference, amplitude = 0.1.
                # Between 200 and 300 kHz: interpolation estimate.
                #
                # Retains -33.52 dBm at 20 kHz from your current code.
                lut_amplitude = np.array([
                    2*0.01445440,  #   5 kHz
                    2*0.01022508,  #  10
                    2*0.00887837,  #  15
                    2*0.00831764,  #  20
                    2*0.00821297,  #  25
                    2*0.00822243,  #  30
                    2*0.00833201,  #  35
                    2*0.00859014,  #  40
                    2*0.00884606,  #  45
                    2*0.00917276,  #  50
                    0.00951882,  #  55
                    0.01001536,  #  60
                    0.01039322,  #  65
                    0.01101117,  #  70
                    0.01159890,  #  75
                    0.01209205,  #  80
                    2*0.01279013,  #  85
                    2*0.01357532,  #  90
                    2*0.01434250,  #  95
                    2*0.01508343,  # 100
                    2*0.01590834,  # 105
                    2*0.01701179,  # 110
                   2*0.01785973,  # 115
                    2*0.01894524,  # 120
                    2*0.02000246,  # 125
                    2*0.02109438,  # 130
                    2*0.02219474,  # 135
                    2*0.02354146,  # 140
                    2*0.02482657,  # 145
                    2*0.02621199,  # 150
                    2*0.02754229,  # 155
                    2*0.02914070,  # 160
                    2*0.03097419,  # 165
                    2*0.03269640,  # 170
                    2*0.03479365,  # 175
                    2*0.03741106,  # 180
                    2*0.03889332,  # 185
                   0.04085545,  # 190
                    0.04346353,  # 195
                    0.04518559,  # 200
                    0.10000000,  # 300
                ], dtype=float)

                # Interpolate amplitude logarithmically.
                amplitude_at_reference = 10 ** np.interp(
                    frequency,
                    lut_frequency_hz,
                    np.log10(lut_amplitude),
                )

                depth = amplitude_at_reference * (requested_amp / 0.1)

                if 200e3 < frequency < 300e3:
                    print(
                        "VVA: using estimated interpolation between "
                        "200 and 300 kHz; remeasure to refine calibration."
                    )

            else:
                depth = requested_amp

            # Applies in both modes.
            if carrier - depth < -1e-12 or carrier + depth > 1 + 1e-12:
                raise ValueError(
                    f"VVA waveform exceeds AWG headroom: "
                    f"offset={carrier:g}, amplitude={depth:g}. "
                    "Require offset - amplitude >= 0 and "
                    "offset + amplitude <= 1."
                )

            mode = "LUT" if USE_VVA_LUT else "DIRECT"
            print(
                f"VVA {mode}: {frequency / 1000:g} kHz, "
                f"DC offset={carrier:.3f}, "
                f"requested amplitude={requested_amp:.6f}, "
                f"actual sine amplitude={depth:.6f}"
            )

            relock_time = 1 * ms

            if not (
                sel_tweezer
                and sel_fluo_image
                and sel_imaging_beam == "abs"
            ):
                raise ValueError(
                    "Parametric heating requires "
                    "tweezer fluorescence imaging."
                )

            if (
                GLOBALS["rearrangement"]
                or GLOBALS["MJ0_Spectroscopy"]
            ):
                raise ValueError(
                    "Disable rearrangement and "
                    "MJ0_Spectroscopy for this scan."
                )

            # Start after image 1 and its preparation finish.
            cursor = first_image_sequence_end + 10*dt
            if parametric_cooling:
                if heating_duration < 50*us + 2*dt:
                    raise ValueError("Parametric_Mod_Duration must exceed the 50 us AWG trigger by at least 2*dt.")

                # Account for the actual IM1 trigger, including its camera offset.
                camera1_exposure_end = orca_trigger_time + orca_trigger_delay + Orca_Labscript_delay + GLOBALS["FluoImaging_duration"] + Orca_extra_exposure
                camera1_ready = camera1_exposure_end + Orca_Camera_fluo_readout + 2*ms
                cursor = max(first_image_sequence_end, camera1_exposure_end) + 10*dt
                cursor = math.ceil(cursor/dt - 1e-6)*dt

                # The QRF uses edge-triggered table entries: the selected RF
                # settings persist after the trigger falls, until the next entry.
                # Start the same precool as usual, but do NOT switch it off yet.
                precool_start = cursor
                Setpoint_Sisyphus.constant(precool_start, SISYPHUS_PRECOOL_SETPOINT_V)
                actual_precool_duration = NEW_TABLE_LINE("Sisyphus", precool_start + 2*dt, (GLOBALS["Red_MOT_Frq_fin"] + 0.5*GLOBALS["SisyphusPrecool_Frq"])/1e6, SISYPHUS_QRF_POWER_DBM, max(ph_cooling_precool, 15*dt))
                cursor = precool_start + 2*dt + actual_precool_duration + 11*dt
                print(f"PH precool requested: {ph_cooling_precool/ms:.3f} ms; cooling during PH: True")
                print(f"PH cooling ON (QRF): {(precool_start+2*dt)/ms:.6f} ms")
            elif parametric_rr:
                if heating_duration < 50*us + 2*dt:
                    raise ValueError("Parametric_Mod_Duration must exceed the 50 us AWG trigger by at least 2*dt.")

                # Account for the +10 ms offset of the first ORCA trigger.
                # Exposure and readout are separate; readout may overlap the dark sequence.
                camera1_exposure_end = orca_trigger_time + orca_trigger_delay + Orca_Labscript_delay + GLOBALS["FluoImaging_duration"] + Orca_extra_exposure
                camera1_ready = camera1_exposure_end + Orca_Camera_fluo_readout + 2*ms
                cursor = max(first_image_sequence_end, camera1_exposure_end) + 10*dt

                # IM1 cooling is already OFF. Only add a new table entry if precooling.
                if parametric_rr_precool > 0:
                    precool_start = cursor
                    Setpoint_Sisyphus.constant(precool_start, SISYPHUS_PRECOOL_SETPOINT_V)
                    actual_precool_duration = NEW_TABLE_LINE("Sisyphus", precool_start + 2*dt, (GLOBALS["Red_MOT_Frq_fin"] + 0.5*GLOBALS["SisyphusPrecool_Frq"])/1e6, SISYPHUS_QRF_POWER_DBM, parametric_rr_precool)
                    precool_off = precool_start + 2*dt + actual_precool_duration + dt
                    sisyphus_off_and_zero(precool_off)
                    cursor = precool_off + 10*dt  # OFF trigger lasts 5*dt.
            else:
             # Optional precooling before conventional PH.
                precool_duration = float(GLOBALS.get("SisyphusPreRelease_duration", 0.0))

                if not math.isfinite(precool_duration) or (precool_duration != 0 and precool_duration < 15*dt):
                    raise ValueError("SisyphusPreRelease_duration must be zero or at least 15*dt.")

                if precool_duration > 0:
                    if co and "orca" in sel_camera_fluo and "orca_extra" not in sel_camera_fluo:
                        camera1_exposure_end = orca_trigger_time + orca_trigger_delay + Orca_Labscript_delay + GLOBALS["FluoImaging_duration"] + Orca_extra_exposure
                        cursor = max(cursor, camera1_exposure_end + 10*dt)

                    precool_start = cursor

                    Setpoint_Sisyphus.constant(precool_start, SISYPHUS_PRECOOL_SETPOINT_V)

                    actual_precool_duration = NEW_TABLE_LINE(
                        "Sisyphus",
                        precool_start + 2*dt,
                        (GLOBALS["Red_MOT_Frq_fin"] + 0.5*GLOBALS["SisyphusPrecool_Frq"]) / 1e6,
                        SISYPHUS_QRF_POWER_DBM,
                        precool_duration
                    )

                    precool_off = precool_start + 2*dt + actual_precool_duration + dt
                    sisyphus_off_and_zero(precool_off)
                    cursor = precool_off + 10*dt

                    print(f"PH precooling: {actual_precool_duration/ms:.3f} ms")

                else:
                    TABLE_MODE_OFF("Sisyphus", cursor)
                    cursor += 10*dt

            # Freeze the settled PID output before modulation.
            # QRF and AWG DC bias remain on.
            PID_Tweez_HOLD_TTL(cursor, True)

            # Allow HOLD to engage before starting modulation.
            cursor += 100*us

            # Same two-trigger protocol as RR; conventional PH defaults ON.
            if ph_slm:
                cursor = slm_update(cursor, "candidate B before PH")

            actual_heating_duration = vva_segment(
                cursor,
                frequency=frequency,
                amplitude=depth,
                offset=carrier,
                heating_duration=heating_duration / sec,
            )

            # Explicit rising-edge trigger starts heating.
            awg_trigger.go_high(cursor)
            awg_trigger.go_low(cursor + 50 * us)

            heating_end = cursor + actual_heating_duration * sec
            if (parametric_rr or parametric_cooling) and (not math.isfinite(actual_heating_duration) or actual_heating_duration*sec < 50*us + dt):
                raise ValueError("Actual AWG heating duration is too short for the trigger.")

            # Automatically return to the SAME DC bias.
            # No trigger and no AWG stop at heating_end.
            vva_segment(
                heating_end,
                frequency=0,
                amplitude=0,
                offset=carrier,
            )

            # Keep Sisyphus on for the full actual AWG waveform, then turn it
            # OFF before release/recapture or the return to reference SLM A.
            post_heating_start = heating_end
            if parametric_cooling:
                ph_cooling_off = math.ceil(heating_end/dt - 1e-6)*dt
                sisyphus_off_and_zero(ph_cooling_off)
                post_heating_start = ph_cooling_off
                print(f"PH modulation start: {cursor/ms:.6f} ms")
                print(f"PH modulation end: {heating_end/ms:.6f} ms")
                print(f"PH cooling OFF (QRF): {ph_cooling_off/ms:.6f} ms")
                print(f"PH cooling interval (QRF): {(ph_cooling_off-precool_start-2*dt)/ms:.6f} ms")

            # Keep the tweezer PID in HOLD throughout modulation and release.
            if parametric_rr:
                tweez_hold_margin = max(100*us, 2*dt)
                release_start = post_heating_start + tweez_hold_margin
                recapture_time = release_start + parametric_rr_release
                if parametric_rr_release > 0:
                    Tweezers_AOM_TTL(release_start, False)
                    Tweezers_AOM_TTL(recapture_time, True)

                # Restore optical power before enabling feedback or changing the SLM.
                restore_time = recapture_time + tweez_hold_margin
                feedback_resume = restore_time
            else:
                restore_time = post_heating_start + 100*us
                feedback_resume = restore_time

            if ph_slm:
                feedback_resume = slm_update(restore_time, "reference A after PH/RR")

            PID_Tweez_HOLD_TTL(feedback_resume, False)

            ready = feedback_resume + relock_time
            t = max(t, ready)

            # --------------------------------------------
            # Schedule image 2 after PID recovery
            # --------------------------------------------
            preparation_lead = max(
                shutter_time_open
                + aom_dark_before_shutter
                + pid_hold_before_aom_off,

                orca_trigger_delay
                + Orca_Labscript_delay
                - 4*ms,
            )

            tt = ready + preparation_lead + 10*dt
            if parametric_rr or parametric_cooling:
                # IM2 trigger must not precede the end of IM1 readout.
                # The shared IM2 code triggers at tt + 4 ms - both delays.
                tt = max(tt, camera1_ready + orca_trigger_delay + Orca_Labscript_delay - 4*ms + 10*dt)
            if parametric_rr:
                tt += parametric_rr_extra_hold
            if parametric_cooling:
                tt = math.ceil(tt/dt - 1e-6)*dt
            if parametric_rr:

                print("\n===== PARAMETRIC RR TIMING =====")
                print(f"IM1 exposure end: {camera1_exposure_end/ms:.6f} ms")
                print(f"IM1 camera ready (estimate): {camera1_ready/ms:.6f} ms")
                print(f"Precool duration requested: {parametric_rr_precool/ms:.3f} ms")
                print(f"Modulation start: {cursor/ms:.6f} ms")
                print(f"Modulation end: {heating_end/ms:.6f} ms")
                print(f"Actual modulation duration: {actual_heating_duration*sec/ms:.6f} ms")
                print(f"Release start: {release_start/ms:.6f} ms")
                print(f"Recapture: {recapture_time/ms:.6f} ms")
                print(f"Release duration: {parametric_rr_release/us:.3f} us")
                print(f"Tweezer PID feedback resumes: {feedback_resume/ms:.6f} ms")
                print(f"IM2 start: {tt/ms:.6f} ms")
                print(f"Recapture to IM2: {(tt-recapture_time)/ms:.6f} ms")
                print("=================================\n")

            # Restore red light for image 2; pulsed mode restores it inside the imaging loop.
            Setpoint_Sisyphus.constant(tt - 10*dt, SISYPHUS_IMG_SETPOINT_V)
            if not (parametric_rr or parametric_cooling) or not GLOBALS["FluoCoolingPulsing"]:
                NEW_TABLE_LINE("Sisyphus", tt - 10*dt + 2*dt, ( GLOBALS["Red_MOT_Frq_fin"] + 0.5 * GLOBALS["SisyphusImg_Frq"] ) / 1e6, SISYPHUS_QRF_POWER_DBM)

        elif GLOBALS["rearrangement"]:

            # Image 2 follows the reserved 200 ms rearrangement window.
            preparation_lead = max(
                shutter_time_open
                + aom_dark_before_shutter
                + pid_hold_before_aom_off,
                orca_trigger_delay
                + Orca_Labscript_delay
                - 4*ms,
            )

            post_rearr_cooling_duration = GLOBALS["RearrangementCooling_duration"] if GLOBALS["rearrangementcooling"] else 0

            tt = rearrangement_end + max(preparation_lead, post_rearr_cooling_duration + 4*dt) + 2*dt

            # Only add this if you deliberately want extra holding time.
            # tt += GLOBALS['holdTime_between_images_1_2']

        else:
            # Original timing: completely unchanged
            tt = (
                t
                - Orca_Camera_fluo_readout
                - GLOBALS['FluoImaging_duration']
                - orca_trigger_delay
                - Orca_Labscript_delay
                + 100*ms
            )

            tt += GLOBALS['holdTime_between_images_1_2']

            if GLOBALS["MJ0_Spectroscopy"]:
                tt = max(
                    tt,
                    mj0_end
                    + shutter_time_open
                    + aom_dark_before_shutter
                    + pid_hold_before_aom_off
                    + 2*dt
                )
        if GLOBALS["MJ1_Spectroscopy"]:
            preparation_lead = max(
            shutter_time_open + aom_dark_before_shutter + pid_hold_before_aom_off,
            orca_trigger_delay + Orca_Labscript_delay - 4*ms,
            )
            tt = max(tt, mj1_end + preparation_lead + 2*dt)
        t0 = tt


        if co:
            # t+=Orca_Camera.expose(tt+5*msec,'second-shot', trigger_duration=10, saving=True)+orca_trigger_delay+Orca_Labscript_delay #+5 for sync with fluo
            t += (
                Orca_Camera.expose(
                    tt + 4*msec - orca_trigger_delay - Orca_Labscript_delay,
                    "second-shot",
                    trigger_duration=10,
                    saving=True,
                )
                + orca_trigger_delay
                + Orca_Labscript_delay
            )



        # Measured and conservative timing values
        pid_settle_time = 1.2*ms # Total time from samplehold_OFF until the PID and PD are settled: approximately 1 ms measured + 200 us margin
        pid_hold_before_aom_off = 100*usec # Conservative time between engaging HOLD and turning off the AOM

        second_imaging_start = tt
        if GLOBALS["MJ1_Spectroscopy"]:
            Setpoint_Sisyphus.constant(
            second_imaging_start, SISYPHUS_IMG_SETPOINT_V
            )
            if not GLOBALS["FluoCoolingPulsing"]:
                NEW_TABLE_LINE(
                    "Sisyphus",
                    second_imaging_start + 2*dt,
                    (GLOBALS["Red_MOT_Frq_fin"] + 0.5*GLOBALS["SisyphusImg_Frq"]) / 1e6,
                    SISYPHUS_QRF_POWER_DBM,
                )
        if GLOBALS["rearrangement"]:
            print("\n===== REARRANGEMENT TIMING =====")

            print(
                f"Image 1 cooling OFF: "
                f"{first_sisyphus_off/ms:.3f} ms"
            )

            print(
                f"Rearrangement start: "
                f"{rearrangement_start/ms:.3f} ms"
            )

            print(
                f"Rearrangement end: "
                f"{rearrangement_end/ms:.3f} ms"
            )

            print(
                f"Image 2 start: "
                f"{second_imaging_start/ms:.3f} ms"
            )

            print(
                f"Image 1 cooling OFF to Image 2: "
                f"{(second_imaging_start-first_sisyphus_off)/ms:.3f} ms"
            )

            print(
                f"Rearrangement end to Image 2: "
                f"{(second_imaging_start-rearrangement_end)/ms:.3f} ms"
            )
        if GLOBALS["rearrangement"]:
    
            # Dedicated cooling after rearrangement.
            if GLOBALS["rearrangementcooling"]:

                cooling_start = second_imaging_start - post_rearr_cooling_duration - 2*dt

                Setpoint_Sisyphus.constant(cooling_start, SISYPHUS_REARR_COOL_SETPOINT_V)

                NEW_TABLE_LINE("Sisyphus", cooling_start + 2*dt, (GLOBALS["Red_MOT_Frq_fin"] + 0.5*GLOBALS["RearrangementCooling_Frq"])/1e6, SISYPHUS_QRF_POWER_DBM)

            # Switch to independent IM2 imaging cooling parameters.
            Setpoint_Sisyphus.constant(second_imaging_start - 2*dt, SISYPHUS_IMG_2_SETPOINT_V)
            NEW_TABLE_LINE("Sisyphus", second_imaging_start, (GLOBALS["Red_MOT_Frq_fin"] + 0.5*GLOBALS["SisyphusImg_Frq_2"])/1e6, SISYPHUS_QRF_POWER_DBM)
        # Hold the settled output before turning off the AOM.
        PID_blue_HOLD_TTL(
            second_imaging_start
            - shutter_time_open
            - aom_dark_before_shutter
            - pid_hold_before_aom_off,
            True,
        )

        # Make the beam dark before opening the shutter.
        BlueImaging_AOM_TTL(
            second_imaging_start
            - shutter_time_open
            - aom_dark_before_shutter,
            False,
        )

        Shutter_ImagingBlue_TTL(
            second_imaging_start - shutter_time_open,
            False,
        )


        while tt-t0 < GLOBALS['FluoImaging_duration'] - (dt/2 if rr_oscillation else 0):
            if GLOBALS['FluoCoolingPulsing']:  #alternating cooling during fluorescence
                NEW_TABLE_LINE('Sisyphus', tt+dt, (GLOBALS['Red_MOT_Frq_fin']+0.5*(GLOBALS['SisyphusImg_Frq_2'] if GLOBALS['rearrangement'] else GLOBALS['SisyphusImg_Frq']))/1e6, SISYPHUS_QRF_POWER_DBM)
                tt+=delta_cooling
                TABLE_MODE_OFF('Sisyphus', tt) 
            else:
                tt+=delta_cooling
            # Start the blue imaging pulse.
            BlueImaging_AOM_TTL(tt, True)

            # Release HOLD one dt after the light turns on
            PID_blue_HOLD_TTL(tt + dt, False)

            # Hold the PID value 100 us before pulse end.
            PID_blue_HOLD_TTL(tt + delta_imaging - pid_hold_before_aom_off, True) # pid_hold_before_aom_off=100us
            # End the imaging pulse.
            BlueImaging_AOM_TTL(tt + delta_imaging, False)

            tt += delta_imaging

        if rearrangement_cooling_scan:
            rearr_scan_im2_off = tt + dt
            TABLE_MODE_OFF("Sisyphus", rearr_scan_im2_off)
            Setpoint_Sisyphus.constant(tt + 3*dt, 0.0)
        elif dark_lifetime:
            # Keep red cooling on until the optional precool and dark interval.
            # In pulsed imaging, the last cooling pulse has already ended.
            # Restore continuous imaging cooling during camera/PID preparation.
            if GLOBALS["FluoCoolingPulsing"]:
                dark_img_setpoint = SISYPHUS_IMG_2_SETPOINT_V if GLOBALS["rearrangement"] else SISYPHUS_IMG_SETPOINT_V
                dark_img_freq = GLOBALS["SisyphusImg_Frq_2"] if GLOBALS["rearrangement"] else GLOBALS["SisyphusImg_Frq"]
                Setpoint_Sisyphus.constant(tt + 8*dt, dark_img_setpoint)
                NEW_TABLE_LINE("Sisyphus", tt + 10*dt, (GLOBALS["Red_MOT_Frq_fin"] + 0.5*dark_img_freq)/1e6, SISYPHUS_QRF_POWER_DBM)
        elif (GLOBALS["MJ1_Spectroscopy"] or GLOBALS.get("RR_oscillation", False) or parametric_rr) and not GLOBALS["FluoCoolingPulsing"]:
            TABLE_MODE_OFF("Sisyphus", tt + dt)
        if rr_oscillation or parametric_rr:
            Setpoint_Sisyphus.constant(tt + 10*dt, 0.0)
        t = max(t, tt)
        # ---------------------------------------------------------
        # PID relock after image 2
        # ---------------------------------------------------------

        Shutter_ImagingBlue_TTL(tt + 2*dt, True)
        tt += 2*dt + shutter_time_close

        pid_relock_start = tt

        BlueImaging_AOM_TTL(pid_relock_start, True)

        PID_blue_HOLD_TTL(
            pid_relock_start + dt,
            False,
        )

        PID_blue_HOLD_TTL(
            pid_relock_start
            + pid_relock_duration
            - pid_hold_before_aom_off,
            True,
        )

        BlueImaging_AOM_TTL(
            pid_relock_start + pid_relock_duration,
            False,
        )

        tt = pid_relock_start + pid_relock_duration
        tt += 2*dt

        if rearrangement_cooling_scan:
            # IM2 is the reference image of the final geometry.
            # Do not change its cooling while the blue light or camera is active.
            rearr_scan_im2_relock_end = tt
            rearr_scan_camera2_exposure_end = second_imaging_start + 4*ms + GLOBALS["FluoImaging_duration"] + Orca_extra_exposure
            rearr_scan_camera2_ready = rearr_scan_camera2_exposure_end + Orca_Camera_fluo_readout + 2*ms
        if dark_lifetime:
            dark_im2_relock_end = tt
            dark_camera2_exposure_end = second_imaging_start + 4*ms + GLOBALS["FluoImaging_duration"] + Orca_extra_exposure
            dark_camera2_ready = dark_camera2_exposure_end + Orca_Camera_fluo_readout + 2*ms
        if rr_oscillation or parametric_rr or parametric_cooling:
            t = max(t, tt)
        if rr_oscillation:
            rr_trigger2 = t0 + 4*ms - orca_trigger_delay - Orca_Labscript_delay
            rr_camera2_exposure_end = rr_trigger2 + orca_trigger_delay + Orca_Labscript_delay + GLOBALS["FluoImaging_duration"] + Orca_extra_exposure
            rr_camera2_ready = rr_camera2_exposure_end + Orca_Camera_fluo_readout + 2*ms
            t = max(t, rr_camera2_exposure_end)
        if parametric_rr or parametric_cooling:
            parametric_rr_trigger2 = t0 + 4*ms - orca_trigger_delay - Orca_Labscript_delay
            camera2_exposure_end = parametric_rr_trigger2 + orca_trigger_delay + Orca_Labscript_delay + GLOBALS["FluoImaging_duration"] + Orca_extra_exposure
            camera2_ready = camera2_exposure_end + Orca_Camera_fluo_readout + 2*ms
            t = max(t, camera2_exposure_end)



    if GLOBALS['second_shot'] and GLOBALS['third_shot']:
        
        # Preserve original Image 3 timing reference
        third_image_base_t = t

        # ========================================================
        # MJ0 SPECTROSCOPY AFTER REARRANGEMENT
        # Image 2 (4x4) -> MJ0 pulse -> Image 3 (4x4)
        # ========================================================

        if GLOBALS["MJ0_after_rearrangement"]:

            # Start after image 2 and its PID relock
            mj0_4x4_off = max(t, tt) + 2*dt

            TABLE_MODE_OFF("Sisyphus", mj0_4x4_off)

            # Allow the OFF trigger to finish before starting MJ0
            mj0_4x4_start = mj0_4x4_off + 10*dt

            Setpoint_Sisyphus.constant(mj0_4x4_start, SISYPHUS_MJ0_SETPOINT_V)
            actual_mj0_duration = NEW_TABLE_LINE("Sisyphus", mj0_4x4_start + 2*dt, ( GLOBALS["Red_MOT_Frq_fin"] + 0.5 * GLOBALS["SisyphusMJ0_Freq"] ) / 1e6, SISYPHUS_QRF_POWER_DBM, GLOBALS["MJ0_Spectroscopy_duration"])

            mj0_4x4_pulse_end = (
                mj0_4x4_start + actual_mj0_duration
            )

            # Turn OFF Sisyphus after MJ0 spectroscopy
            mj0_4x4_off_end = mj0_4x4_pulse_end + 2*dt

            TABLE_MODE_OFF("Sisyphus", mj0_4x4_off_end)

            # Allow the OFF trigger to finish
            mj0_4x4_end = mj0_4x4_off_end + 10*dt

            t = max(t, mj0_4x4_end)

        # Keep the original MJ1/release check
        if GLOBALS["MJ1_Spectroscopy"] and GLOBALS["release_recapture"]:
            raise ValueError(
                "MJ1 spectroscopy already includes release-and-recapture. "
                "Set release_recapture=False."
            )



        # ========================================================
        # INDEPENDENT RELEASE AND RECAPTURE
        #
        # Used when MJ1 spectroscopy is disabled.
        # ========================================================

        # if GLOBALS['release_recapture']:

        #     release_duration = GLOBALS['release_time']

        #     if release_duration <= 0:
        #         raise ValueError("release_time must be positive.")

        #     release_start = max(t, tt) + 2*dt

        #     tweez_hold_margin = max(100*usec, 2*dt)

        #     PID_Tweez_HOLD_TTL(release_start, True)

        #     tweezer_off = release_start + tweez_hold_margin
        #     Tweezers_AOM_TTL(tweezer_off, False)

        #     tweezer_on = tweezer_off + release_duration
        #     Tweezers_AOM_TTL(tweezer_on, True)

        #     feedback_resume = tweezer_on + tweez_hold_margin
        #     PID_Tweez_HOLD_TTL(feedback_resume, False)

        #     release_recapture_end = feedback_resume + 2*dt

        #     t = max(t, release_recapture_end)

        if GLOBALS['release_recapture']:
    
            release_duration = GLOBALS['release_time']
            precool_duration = GLOBALS['SisyphusPreRelease_duration']

            if release_duration <= 0:
                raise ValueError("release_time must be positive.")

            if precool_duration < 0:
                raise ValueError("Precooling duration cannot be negative.")

            cursor = max(t, tt) + 10*dt

            # ====================================================
            # 1. SISYPHUS PRECOOLING
            # ====================================================

            if precool_duration > 0:

                precool_start = cursor

                Setpoint_Sisyphus.constant(
                    precool_start,
                    SISYPHUS_PRECOOL_SETPOINT_V
                )

                actual_precool_duration = NEW_TABLE_LINE(
                    "Sisyphus",
                    precool_start + 2*dt,
                    (GLOBALS["Red_MOT_Frq_fin"]
                     + 0.5*GLOBALS["SisyphusPrecool_Frq"]) / 1e6,
                    SISYPHUS_QRF_POWER_DBM,
                    precool_duration
                )

                precool_end = (
                    precool_start + 2*dt
                    + actual_precool_duration
                )

                cursor = precool_end + dt

            # Turn off Sisyphus before release
            TABLE_MODE_OFF("Sisyphus", cursor)
            cursor += 2*dt

            # ====================================================
            # 2. RELEASE AND RECAPTURE
            # ====================================================

            release_start = cursor

            tweez_hold_margin = max(100*usec, 2*dt)

            PID_Tweez_HOLD_TTL(release_start, True)

            tweezer_off = release_start + tweez_hold_margin
            Tweezers_AOM_TTL(tweezer_off, False)

            tweezer_on = tweezer_off + release_duration
            Tweezers_AOM_TTL(tweezer_on, True)

            feedback_resume = tweezer_on + tweez_hold_margin
            PID_Tweez_HOLD_TTL(feedback_resume, False)

            release_recapture_end = feedback_resume + 2*dt

            t = max(t, release_recapture_end)


        

        # ========================================================
        # 5. IMAGE 3 TIMING
        # ========================================================

        # Original Image 3 timing reference.
        tt = (
            third_image_base_t
            - Orca_Camera_fluo_readout
            - orca_trigger_delay
            - Orca_Labscript_delay
            + 100*ms
        )

        # Image 3 must not begin until the preceding
        # spectroscopy/release sequence has finished.
        if (
            GLOBALS["MJ0_after_rearrangement"]
            or GLOBALS["release_recapture"]
        ):

            preparation_lead = max(
                shutter_time_open
                + aom_dark_before_shutter
                + pid_hold_before_aom_off,
                orca_trigger_delay
                + Orca_Labscript_delay
                - 4*msec,
            )

            if GLOBALS["MJ0_after_rearrangement"]:
                sequence_end = mj0_4x4_end
            else:
                sequence_end = release_recapture_end

            tt = max(
                tt,
                sequence_end + preparation_lead + 2*dt,
            )
        if rearrangement_cooling_scan:
            # Start the independent cooling pulse after IM2 exposure and relock.
            preparation_lead = max(shutter_time_open + aom_dark_before_shutter + pid_hold_before_aom_off, orca_trigger_delay + Orca_Labscript_delay - 4*ms)
            rearr_scan_start = max(rearr_scan_im2_relock_end, rearr_scan_camera2_exposure_end, rearr_scan_im2_off) + 10*dt
            rearr_scan_start = math.ceil(rearr_scan_start/dt - 1e-6)*dt
            rearr_scan_end = rearr_scan_start + rearr_scan_duration

            Setpoint_Sisyphus.constant(rearr_scan_start - 2*dt, SISYPHUS_REARR_COOL_SETPOINT_V)
            NEW_TABLE_LINE("Sisyphus", rearr_scan_start, (GLOBALS["Red_MOT_Frq_fin"] + 0.5*rearr_scan_freq)/1e6, SISYPHUS_QRF_POWER_DBM)
            sisyphus_off_and_zero(rearr_scan_end)

            # Keep the original nominal IM3 timing and camera readiness margins.
            # Complete the scan before IM3 shutter/PID preparation begins.
            tt = max(tt, rearr_scan_end + preparation_lead + 10*dt, rearr_scan_camera2_ready + orca_trigger_delay + Orca_Labscript_delay - 4*ms + 10*dt)
            tt = math.ceil(tt/dt - 1e-6)*dt

            # Restore the same final-array imaging cooling as IM2, only at IM3.
            Setpoint_Sisyphus.constant(tt - 2*dt, SISYPHUS_IMG_2_SETPOINT_V)
            NEW_TABLE_LINE("Sisyphus", tt, (GLOBALS["Red_MOT_Frq_fin"] + 0.5*GLOBALS["SisyphusImg_Frq_2"])/1e6, SISYPHUS_QRF_POWER_DBM)

            rearr_scan_camera3_ready = tt + 4*ms + GLOBALS["FluoImaging_duration"] + Orca_extra_exposure + Orca_Camera_fluo_readout + 2*ms
            print("\n===== REARRANGEMENT COOLING SCAN (IM2 -> IM3) =====")
            print(f"IM2 camera exposure end: {rearr_scan_camera2_exposure_end/ms:.3f} ms")
            print(f"IM2 blue PID relock end: {rearr_scan_im2_relock_end/ms:.3f} ms")
            print(f"Scan pulse start: {rearr_scan_start/ms:.3f} ms")
            print(f"IM2 cooling OFF: {rearr_scan_im2_off/ms:.6f} ms")
            print(f"Scan pulse end / cooling OFF: {rearr_scan_end/ms:.6f} ms")
            print(f"IM3 cooling start: {tt/ms:.6f} ms")
            print(f"Scan duration: {(rearr_scan_end-rearr_scan_start)/ms:.6f} ms")
            print(f"Scan frequency: {rearr_scan_freq/1e6:.6f} MHz")
            print(f"Scan PID setpoint: {rearr_scan_setpoint:.6f} V")
            print(f"IM3 ORCA trigger: {(tt + 4*ms - orca_trigger_delay - Orca_Labscript_delay)/ms:.3f} ms")
            print(f"IM2 camera ready (estimate): {rearr_scan_camera2_ready/ms:.3f} ms")
            print("==================================================\n")
        if dark_lifetime:
            # Schedule the precool and dark interval backwards from IM3.
            # Camera readout and blue PID/shutter preparation must not add
            # an uncontrolled offset to the scanned dark lifetime.
            preparation_lead = max(shutter_time_open + aom_dark_before_shutter + pid_hold_before_aom_off, orca_trigger_delay + Orca_Labscript_delay - 4*ms)
            dark_restart_offset = dt if GLOBALS["FluoCoolingPulsing"] else 2*dt
            earliest_precool_start = max(dark_im2_relock_end, dark_camera2_exposure_end) + 10*dt
            precool_overhead = 3*dt if dark_precool_duration > 0 else 0
            earliest_dark_start = earliest_precool_start + dark_precool_duration + precool_overhead

            tt = max(tt, dark_im2_relock_end + preparation_lead + 10*dt, dark_camera2_ready + orca_trigger_delay + Orca_Labscript_delay - 4*ms + 10*dt, earliest_dark_start + dark_hold - dark_restart_offset)
            # Round UP to the FPGA grid so the readiness margins are preserved.
            tt = math.ceil(tt/dt - 1e-6)*dt
            dark_end = tt + dark_restart_offset
            dark_start = dark_end - dark_hold

            if dark_precool_duration > 0:
                dark_precool_start = dark_start - dark_precool_duration - 3*dt
                Setpoint_Sisyphus.constant(dark_precool_start, SISYPHUS_PRECOOL_SETPOINT_V)
                actual_dark_precool_duration = NEW_TABLE_LINE("Sisyphus", dark_precool_start + 2*dt, (GLOBALS["Red_MOT_Frq_fin"] + 0.5*GLOBALS["SisyphusPrecool_Frq"])/1e6, SISYPHUS_QRF_POWER_DBM, dark_precool_duration)
                if not math.isclose(actual_dark_precool_duration, dark_precool_duration, rel_tol=0, abs_tol=1e-6*dt):
                    raise ValueError("Actual dark precool duration differs from the requested duration.")

            sisyphus_off_and_zero(dark_start)

            print("\n===== DARK LIFETIME TIMING =====")
            print(f"Precool duration: {dark_precool_duration/ms:.6f} ms")
            if dark_precool_duration > 0:
                print(f"Precool start (QRF): {(dark_precool_start + 2*dt)/ms:.6f} ms")
            print(f"Dark start (QRF OFF): {dark_start/ms:.6f} ms")
            print(f"Dark end (QRF ON): {dark_end/ms:.6f} ms")
            print(f"Requested dark hold: {dark_hold_requested/ms:.6f} ms")
            print(f"Programmed dark hold: {(dark_end-dark_start)/ms:.6f} ms")
            print(f"IM2 camera ready (estimate): {dark_camera2_ready/ms:.6f} ms")
            print(f"IM3 start: {tt/ms:.6f} ms")
            print("===============================\n")
        elif GLOBALS.get("vacuum_lifetime", False):
            tt += GLOBALS['holdTime_between_images_2_3']
        t0 = tt

        # Start normal 4x4 imaging cooling after MJ0 spectroscopy
        if GLOBALS["MJ0_after_rearrangement"]:

            third_sisyphus_start = max(
                mj0_4x4_end + 2*dt,
                tt - 20*ms
            )

            Setpoint_Sisyphus.constant(third_sisyphus_start, SISYPHUS_IMG_2_SETPOINT_V)
            NEW_TABLE_LINE("Sisyphus", third_sisyphus_start + 2*dt, ( GLOBALS["Red_MOT_Frq_fin"] + 0.5 * GLOBALS["SisyphusImg_Frq_2"] ) / 1e6, SISYPHUS_QRF_POWER_DBM)

        if co:
            t += (
                Orca_Camera.expose(
                    tt + 4*msec - orca_trigger_delay - Orca_Labscript_delay,
                    "third-shot",
                    trigger_duration=10,
                    saving=True,
                )
                + orca_trigger_delay
                + Orca_Labscript_delay
            )
        # Measured and conservative timing values
        pid_settle_time = 1.2*ms # Total time from samplehold_OFF until the PID and PD are settled: approximately 1 ms measured + 200 us margin
        pid_hold_before_aom_off = 100*usec # Conservative time between engaging HOLD and turning off the AOM

        third_imaging_start = tt

        # Restore Sisyphus cooling after release and recapture
        if GLOBALS["release_recapture"] or dark_lifetime:

            third_img_setpoint = SISYPHUS_IMG_2_SETPOINT_V if dark_lifetime and GLOBALS["rearrangement"] else SISYPHUS_IMG_SETPOINT_V
            third_img_freq = GLOBALS["SisyphusImg_Frq_2"] if dark_lifetime and GLOBALS["rearrangement"] else GLOBALS["SisyphusImg_Frq"]
            Setpoint_Sisyphus.constant(
                third_imaging_start,
                third_img_setpoint
            )

            if not GLOBALS["FluoCoolingPulsing"]:

                NEW_TABLE_LINE(
                    "Sisyphus",
                    third_imaging_start + 2*dt,
                    (GLOBALS["Red_MOT_Frq_fin"]
                     + 0.5*third_img_freq) / 1e6,
                    SISYPHUS_QRF_POWER_DBM
                )
        # Hold the settled output before turning off the AOM.
        PID_blue_HOLD_TTL(
            third_imaging_start
            - shutter_time_open
            - aom_dark_before_shutter
            - pid_hold_before_aom_off,
            True,
        )

        # Make the beam dark before opening the shutter.
        BlueImaging_AOM_TTL(
            third_imaging_start
            - shutter_time_open
            - aom_dark_before_shutter,
            False,
        )

        Shutter_ImagingBlue_TTL(
            third_imaging_start - shutter_time_open,
            False,
        )

        while tt-t0 < GLOBALS['FluoImaging_duration']:
            
            if GLOBALS['FluoCoolingPulsing']:
                NEW_TABLE_LINE('Sisyphus', tt+dt, ( GLOBALS['Red_MOT_Frq_fin'] + 0.5 * ( GLOBALS['SisyphusImg_Frq_2'] if GLOBALS['rearrangement'] else GLOBALS['SisyphusImg_Frq'] ) ) / 1e6, SISYPHUS_QRF_POWER_DBM)

                tt += delta_cooling
                TABLE_MODE_OFF('Sisyphus', tt)

            else:
                tt += delta_cooling
            # Start the blue imaging pulse.
            BlueImaging_AOM_TTL(tt, True)

            # Release HOLD one dt after the light turns on
            PID_blue_HOLD_TTL(tt + dt, False)

            # Hold the PID value 100 us before pulse end.
            PID_blue_HOLD_TTL(tt + delta_imaging - pid_hold_before_aom_off, True) # pid_hold_before_aom_off=100us
            # End the imaging pulse.
            BlueImaging_AOM_TTL(tt + delta_imaging, False)

            tt += delta_imaging

        # TABLE_MODE_OFF('Sisyphus', tt)  #solution that turns off Sisyphus beam

        sisyphus_off_and_zero(tt)

        Shutter_ImagingBlue_TTL(tt + 2*dt, True)
        tt += 2*dt + shutter_time_close

        pid_relock_start = tt

        BlueImaging_AOM_TTL(pid_relock_start, True)

        PID_blue_HOLD_TTL(
            pid_relock_start + dt,
            False,
        )

        PID_blue_HOLD_TTL(
            pid_relock_start
            + pid_relock_duration
            - pid_hold_before_aom_off,
            True,
        )

        BlueImaging_AOM_TTL(
            pid_relock_start + pid_relock_duration,
            False,
        )

        tt = pid_relock_start + pid_relock_duration
        tt += 2*dt

        t = max(t, tt)

    if sel_abs_image:
        if sel_fluo_image:
            t-=t_ahead_fluoimag+orca_trigger_delay+Orca_Labscript_delay+GLOBALS['FluoImaging_duration'] + Orca_Camera_fluo_readout
        ImagingBeam.DDS.setfreq(t,GLOBALS['ImagingAbs_Frq']/1e6*1e3)
        ImagingBeam.DDS.setamp(t, GLOBALS['ImagingAbs_Pow']*1e2)
        # ImagingTweezBeam.DDS.setfreq(t,GLOBALS['ImagingTweez_Frq']/1e6*1e3)
        # ImagingTweezBeam.DDS.setamp(t, GLOBALS['ImagingTweez_Pow']*1e2)
        # BlueImagingTweez_AOM_TTL(t, True)
        # BlueImagingTweez_AOM_TTL(t+GLOBALS['AbsImgPulse_duration']+dt, False)

        if sel_camera_abs=='andor':
            andor_trigger_delay=20*usec
            Andor_Camera_abs_readout=(1024*1024/30e6*sec+1024*2.2*usec)+30*msec # Horizontal readout + vertical shift times + buffer
            beam_duration = 500*usec


            t+=dt

            BlueImagingTweez_AOM_TTL(t, True)
            BlueImagingTweez_AOM_TTL(t+beam_duration, False)
            t+=beam_duration+Andor_Camera_abs_readout

            BlueImagingTweez_AOM_TTL(t, True)
            BlueImagingTweez_AOM_TTL(t+beam_duration, False)
            t+=beam_duration+Andor_Camera_abs_readout

            t+=beam_duration+Andor_Camera_abs_readout

        elif sel_camera_abs =='basler_abs':
            t=take_absorbImaging(t, GLOBALS['AbsImgPulse_duration'])
            if GLOBALS['MOT_Spectroscopy']:
                MOT_Red3D_singleFrq_TTL(t + dt, False)

    t+=500*us
    # 2*t+=250*ms #removed to meke the sequence faster... to be checked, why is this here?
    # Twizzi_Switch_TTL(t, False)
    if sel_tweezer_always_on:
        t+=+dt
        # Tweezers_AOM_TTL(t,True)
        # t+=+dt
        # Twizzi_Switch_TTL(t+dt, False)
    else:
        t+=+dt
        # Tweezers_AOM_TTL(t,False)
        t+=+dt
        Twizzi_Switch_TTL(t+dt, True)
    # awg_trigger.go_high(t) # Trigger the AWG to start the sequence
    # awg_trigger.go_low(t + 2*usec) # Trigger the AWG to start the sequence
    # t+=3*ms
    #################  IMAGING SECTION ENDS HERE
    if not GLOBALS['repumpers_always_on']:
        t+=dt
        Re707_AOM_TTL(t, False)
        t+=dt
        Re679_AOM_TTL(t, False)
        t+=dt
    if GLOBALS['QuantAxis']: t += set_CompCoils_QuantizationAxis(t, "OFF", GLOBALS['QuantizAxis_ramp_duration'] )

t = standby(t)

# Close the shutter to block blue light toward the atoms.
Shutter_ImagingBlue.go_high(t)
t += shutter_time_close + dt

# Restore blue light for the PID photodiode.
BlueImaging_AOM_TTL(t, True)
t += dt

Setpoint_imaging.constant(t, GLOBALS["ImagingFluo_SetPoint"])
t += dt
RF_switch_AWG_gate.go_low(t)
t+=dt
RF_switch_QRF_gate.go_high(t)

t+=dt
# Release HOLD so feedback can continue between shots.
PID_blue_HOLD_TTL(t, False)
t += dt
# MOT_Blue3D_AOM_TTL(t, True) #re-open blue mot aom after switch off 
sisyphus_off_and_zero(t)

# stop(t+GLOBALS['stop_buffering_time'])
shot_end = t + GLOBALS['stop_buffering_time'] #+ 1*sec
if rearrangement_cooling_scan:
    shot_end = max(shot_end, rearr_scan_camera3_ready + 10*dt)
if rr_oscillation:
    shot_end = max(shot_end, rr_camera2_ready + 10*dt)
if parametric_rr or parametric_cooling:
    shot_end = max(shot_end, camera2_ready + 10*dt)
    print("\n===== PARAMETRIC CAMERA TIMING =====" if parametric_cooling else "\n===== PARAMETRIC RR CAMERA TIMING =====")
    print(f"ORCA trigger 1: {orca_trigger_time/ms:.6f} ms")
    print(f"ORCA trigger 2: {parametric_rr_trigger2/ms:.6f} ms")
    print(f"Trigger separation: {(parametric_rr_trigger2-orca_trigger_time)/ms:.6f} ms")
    print(f"IM2 camera ready (estimate): {camera2_ready/ms:.6f} ms")
    print(f"Shot end: {shot_end/ms:.6f} ms")
    print("=======================================\n")
print(f"Programmed shot duration: {shot_end / sec:.3f} seconds")

for channel in (RedMOT_gate, CompCoilsI_Z):
    print(f"\n===== {channel.name} =====")
    for timestamp, value in sorted(channel.instructions.items()):
        if abs(timestamp - 576526*us) <= 20*us:
            print(f"{timestamp/us:.3f} us: {value}")
if rr_oscillation:
    print("\n===== RR CAMERA TIMING =====")
    print(f"ORCA trigger 1: {orca_trigger_time/ms:.3f} ms")
    print(f"RR sequence end: {rr_oscillation_end/ms:.3f} ms")
    print(f"ORCA trigger 2: {rr_trigger2/ms:.3f} ms")
    print(f"Trigger separation: {(rr_trigger2-orca_trigger_time)/ms:.3f} ms")
    print(f"IM1 camera ready (estimate): {rr_camera1_ready/ms:.3f} ms")
    print(f"IM2 trigger margin: {(rr_trigger2-rr_camera1_ready)/ms:.3f} ms")
    print(f"IM2 camera ready (estimate): {rr_camera2_ready/ms:.3f} ms")
    print(f"Shot end: {shot_end/ms:.3f} ms")
    print(f"IM2 readout to shot end: {(shot_end-rr_camera2_ready)/ms:.3f} ms")
    print("============================\n")
# Catch an incomplete pair at compile time. This does not verify physical
# trigger delivery or SDK readiness; check those on the scope.
if slm_switching:
    expected_slm_triggers = 2*int(GLOBALS["n_loop"])
    if len(slm_update_times) != expected_slm_triggers:
        raise RuntimeError(f"Expected {expected_slm_triggers} SLM triggers, scheduled {len(slm_update_times)}.")
    print(f"SLM: {len(slm_update_times)} rising edges scheduled; reference A restored after each pair.")
stop(shot_end)
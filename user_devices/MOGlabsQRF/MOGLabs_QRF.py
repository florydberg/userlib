# #####################################################################



# /MOGLabs_QRF.py



# Copyright 2024, Florence University  -08/05/24



# This file is part of the module labscript_devices, in the

# labscript suite (see http://labscriptsuite.org), and is

# licensed under the Simplified BSD License. See the license.txt

# file in the root of the project for the full license.



# #####################################################################

# last modified by Andre FloRydberg 12/03/2025

import numpy as np
import time, logging

from labscript_devices import runviewer_parser, labscript_device, BLACS_tab, BLACS_worker
from labscript_utils.qtwidgets.toolpalette import ToolPaletteGroup
from labscript import Device, PseudoclockDevice, Pseudoclock, ClockLine, IntermediateDevice, DDSQuantity, config, LabscriptError, set_passed_properties
import labscript_utils.h5_lock, h5py
import labscript_utils.properties
from blacs.tab_base_classes import Worker, define_state, MODE_MANUAL, MODE_TRANSITION_TO_BUFFERED, MODE_TRANSITION_TO_MANUAL, MODE_BUFFERED
from blacs.device_base_class import DeviceTab
from user_devices.MOGlabsQRF.mogdevice import MOGDevice
from qtutils import UiLoader
import os
from qtutils.qt import QtGui
from PyQt5.QtWidgets import (
    QWidget, QGridLayout, QCheckBox, QLabel,
    QPushButton, QDoubleSpinBox, QHBoxLayout
)
from qtutils.qt.QtCore import Qt, QTimer
import zmq

if True:
    # reduce number of log entries in logfile (labscript-suite/logs/BLACS.log)
    log_level = [logging.CRITICAL, logging.ERROR, logging.WARNING, logging.INFO, logging.DEBUG, logging.NOTSET][2]

    # set number of channels
    MAX_NUM_CHANNELS = 4

    # Temporary logging for QRF_Blue; set False and restart after diagnosis.
    TRACE_QRF_COMMANDS = True

    # min/max RF frequency in MHz
    MIN_RF_FREQ     = 5.0
    MAX_RF_FREQ     = 250.0
    DEFAULT_RF_FREQ = 110e+3 # changed it to 110MHz for UV -SS

    # min/max RF amplitudes in dBm
    MIN_RF_AMP      = -50.0
    MAX_RF_AMP      = 33.0
    DEFAULT_RF_AMP = 0

    # min/max RF phase in degree
    MIN_RF_PHASE    = 0
    MAX_RF_PHASE    = 360

    # measured trigger delay in table in seconds. there is a jitter of 5us.
    TABLE_MIN_TRIGGER_DELAY = 3.5e-6
    TABLE_MAX_TRIGGER_DELAY = 8.5e-6

    # trigger delay for switching RF on/off when not in table mode.
    # this maximum value given is the specified value. the minimum value was measured.
    # no jitter seen but could be different from device to device.
    NO_TABLE_MIN_TRIGGER_DELAY = 25e-9
    NO_TABLE_MAX_TRIGGER_DELAY = 40e-9

    # this applies only for Table mode
    # clock resolution and limit calculated from MAX_BUS_RATE.
    # MAX_BUS_RATE is the maximum data output rate in Hz on the bus. individual devices can give a lower rate but not higher.
    # times are rounded to nearest integer multiple of clock_resolution in quantise_to_pseudoclock in labscript.py.
    # time deltas dt are checked vs. dt < 1/clock_line.clock_limit in collect_change_times in labscript.py.
    # we add epsilon(MAX_TIME) to clock_limit to avoid that small numerical errors cause problems.
    def epsilon(number):
        """
        returns smallest epsilon for which number + epsilon != number.
        sys.float_info.epsilon = epsilon(1.0)
        """
        e = number
        while(number + e != number):
            e /= 2
        return 2*e

    # limits in TABLE mode
    TABLE_CLOCK_RESOLUTION = 5e-6 # minimum time between table entries switching
    TABLE_MAX_BUS_RATE     = 1/TABLE_CLOCK_RESOLUTION
    TABLE_MAX_TIME         = ((2**32)-1)*TABLE_CLOCK_RESOLUTION # TODO: not clear what is largest time? maybe only 16bits?
    TABLE_CLOCK_LIMIT      = 1.0/(TABLE_CLOCK_RESOLUTION - 2*epsilon(TABLE_MAX_TIME))
    # limits when not in TABLE mode depends on actual FPGA board clock resolution
    NO_TABLE_CLOCK_RESOLUTION = NO_TABLE_MAX_TRIGGER_DELAY
    NO_TABLE_MAX_BUS_RATE     = 1/NO_TABLE_CLOCK_RESOLUTION
    def get_clock_limit(clock_resolution):
        return 1.0/(NO_TABLE_CLOCK_RESOLUTION - 2*epsilon(((2**32)-1)*clock_resolution))
    #print('Moglabs QFR: maximum bus rate %.3f MHz gives resolution %.3f ns and max time %.3f s (clock limit = bus rate + %.3f Hz)' % (MAX_BUS_RATE/1e6, CLOCK_RESOLUTION*1e9, MAX_TIME, CLOCK_LIMIT - MAX_BUS_RATE))

    # table options passed to worker
    FLAG_TABLE_MODE          = 1
    FLAG_TRIGGER_EACH_STEP  = 2

class QRF_DDS(IntermediateDevice):
    """
    wrapper class for DDS with table mode and trigger options.
    name = name of channel, must be a valid Python name
    parent_device = must be a MOGLabs_QRF device
    connection = must be 'channel %i' with %i = 0..3
    digital_gate = must contain 'device' = DigitalChannels intermediate device with free channel number given as 'connection'
    table_mode = if False: use enable/disable to switch RF on/off very fast.
                           channel frequency, amplitude, phase cannot change during the experiment.
                           set them once in experimental script, otherwise manual parameters are used.
                 if True: use table mode to program channel with every trigger (trigger_each_Step=True) or at the programmed time (trigger_each_Step=False)
                          this mode has a min 5us delay with jitter but allows the frequency, amplitude and phase to be changed during the experiment.
    trigger_each_step = used only with table_mode=True. if True for each change of the state of the channel a TTL signal is generated.
                 if False, a single trigger for the first change of the state of the channel is generated and the QRF executes the table at the programmed time.
                 if True the QRF will stay in sync with the experiment, but many triggers might be generated.
                 if False the QRF might get out of sync when the reference clock is not used.
    """

    def __init__(self, name, parent_device, connection, digital_gate=None, table_mode=True, trigger_each_step=False, freq_limits=None, freq_conv_class=None, freq_conv_params={},
                 amp_limits=None, amp_conv_class=None, amp_conv_params={}, phase_limits=None, phase_conv_class=None, phase_conv_params = {},
                 call_parents_add_device = True, **kwargs):

        # parent device must be MOGLabs_QRF device
        if not isinstance(parent_device, MOGLabs_QRF):
            raise LabscriptError("Device '%s' parent class is '%s' but must be 'MOGLabs_QRF'!" % (name, type(parent_device).__name__))

        # find parent FPGA board and check that this is correct
        # note: importing FPGA_board makes troubles, so have to check type instead of isinstance!
        #parent_board = parent_device.parent_board
        #if type(parent_board).__name__ != 'FPGA_board':
        #    raise LabscriptError("Device '%s' parent device is '%s' but must be 'FPGA_board'!" % (name, type(parent_board).__name__))

        # trigger device must be DigitalChannels intermediate device
        # note: importing FPGA_board makes troubles, so have to check type instead of isinstance!a
            raise LabscriptError("Device '%s' give digital_gate={'device':DigitalChannels, 'connection':free channel number}!" % (self.name))
        if type(digital_gate['device']).__name__ != 'DigitalChannels':
            raise LabscriptError("Device '%s' trigger device is '%s' but must be 'DigitalChannels'!" % (name, type(digital_gate['device']).__name__))

        self.table_mode = table_mode
        self.trigger_each_step = trigger_each_step

        # trigger delay and resolution depend if we are in table mode or not
        # in non-table mode we take limits of parent board
        if self.table_mode:
            self.trigger_delay = TABLE_MAX_TRIGGER_DELAY
            self.bus_rate      = TABLE_MAX_BUS_RATE
            self.clock_limit   = TABLE_CLOCK_LIMIT
            self.clock_resolution = TABLE_CLOCK_RESOLUTION
        else:
            self.trigger_delay = NO_TABLE_MAX_TRIGGER_DELAY
            self.bus_rate      = NO_TABLE_MAX_BUS_RATE
            #self.clock_limit   = get_clock_limit(parent_board.clock_resolution)
            #self.clock_resolution = parent_board.clock_resolution
            self.clock_limit   = get_clock_limit(1e-6)
            self.clock_resolution = 1e-6

        # create pseudoclock
        # Pseudoclock is initialized with the parent_device clock limit/resolution which is NOT what we want.
        # we want limit/resolution of this device. the paren_device will set its limit/resolution to the fastest clock.
        # we call add_device later when chain of devices is created othwise lists of child_devices are empty
        self.pseudoclock = Pseudoclock(name=name+'_ps', pseudoclock_device=parent_device, connection='ps%i'%digital_gate['connection'], call_parents_add_device=False)
        self.pseudoclock.clock_limit = self.clock_limit
        self.pseudoclock.clock_resolution = self.clock_resolution

        # create clockline
        self.clockline = ClockLine(name=name+'_cl', pseudoclock=self.pseudoclock, connection='cl%i'%digital_gate['connection'])

        # init class. this will call parent_device.add_device
        IntermediateDevice.__init__(self, 'QRF_%s'%name, parent_device=self.clockline)

        if True: # Andi: old version of labscript device.
            # create new DDS. self.DDS.gate contains new DigitalOutput used as trigger
            self.DDS = DDSQuantity(name, parent_device=self, connection=connection, digital_gate=digital_gate)
        else:
            # Andi: fast fix for incompatibility for digital gate with my newer labscript device.
            self.DDS = DDSQuantity(name, parent_device=self, connection=connection, digital_gate={})
            if digital_gate is not None:
                if 'device' in digital_gate and 'connection' in digital_gate:
                    dev = digital_gate.pop('device')
                    conn = digital_gate.pop('connection')
                    from user_devices.FPGA_device.labscript_device import DigitalOutput
                    self.DDS.gate = DigitalOutput(name + '_gate', dev, conn, **digital_gate)
                # Did they only put one key in the dictionary, or use the wrong keywords?
                elif len(digital_gate) > 0:
                    raise LabscriptError(
                        'You must specify the "device" and "connection" for the digital gate of %s.' % (self.name))

        # set default frequency in MHz
        self.DDS.frequency.default_value = DEFAULT_RF_FREQ

        self.DDS.amplitude.default_value = DEFAULT_RF_AMP

        # notify MOGLabs_QRF of new pseudoclock. this will adapt the clock_limt and clock_resolution to fastest clock
        parent_device.add_device(self.pseudoclock)

        # def setfreq(self, freq):

class MOGLabs_QRF(PseudoclockDevice):
    """
    MOGLabs QRF device.
    init with:
    name = allowed python name
    trigger_device = must be FPGA_board
    addr = address for MOGDevice.__init__
    port = prot for MOGDevice.__init__
    worker_args = arguments passed to MOGLabs_QRF_Worker
    """

    description = 'QRF'
    allowed_children = [Pseudoclock]

    # these values will be updated in add_device for fastest channels
    # TODO: inserted temporarily - should be updated later by fastest DDS channel.
    #       the problem here is that the channels can have different clock rates and limits which is not intended here.
    #       a solution would be to create one QRF device for each channel but only one worker can talk to the real device. possible but not practical.
    clock_limit = get_clock_limit(1e-6)
    clock_resolution = 1e-6
    trigger_delay = 1e-6
    trigger_minimum_duration = 5e-6

    @set_passed_properties(
        property_names={'connection_table_properties': ['addr', 'port', 'worker_args']}
    )
    def __init__(self, name, parent_device, addr=None, port=7802, worker_args=None):
        self.BLACS_connection = '%s,%s' % (addr, str(port))

        self.name = name
        self.parent_device = parent_device # will be replaced with digital channel of fastest QRF_DDS
        self.parent_board  = parent_device

        # parent device must be FPGA_board
        # note: importing FPGA_board makes troubles, so have to check type instead of isinstance!
        #if type(parent_device).__name__ != 'FPGA_board':
        #    raise LabscriptError("Device '%s' trigger class is '%s' but must be 'FPGA_board'!" % (self.name, type(parent_device).__name__))

        if parent_device is None:
            self.is_primary = True
            self.primary_board = None
            # inputs = default_in_prim
            # outputs = default_out_prim
        else:
            self.is_primary = False
            self.primary_board = True
            # inputs = default_in_sec
            # outputs = default_out_sec


        # init parent class. we must give a trigger_device and trigger_connection (name seems not to matter)
        # this will create a Trigger device which needs to have parent_device = DigitalOut
        # we will fill this in as soon as QRF_DDS channels are created and clockline is added in add_device
        print(f"parent device of QRF: '{parent_device}")
        PseudoclockDevice.__init__(self, name, trigger_device=parent_device, trigger_connection='trigger')
        # add QRF to list of secondary boards. this is needed, otherwise generate_code is not called.
        #self.parent_board.add_device(self)

    def add_device(self, device):
        # called with device = Pseudoclock from child channel QRF_DDS
        print('QRF add_device called for device',device.name)
        Device.add_device(self, device)

        if False:
            # we need to provide a valid DigitalChannel as trigger_device also for the MOGLabs_QRF, otherwise start() will give an error.
            # we choose the fastest channel for this.
            # TODO: I cannot say at the moment if this has negative side-effects.
            #       its also strange that for the Secondary boards this is NOT needed!?
            IM = device.child_devices[0].child_devices[0]
            clock_limit = IM.clock_limit
            if self.clock_limit is None or clock_limit > self.clock_limit:
                self.clock_limit = clock_limit
                self.clock_resolution = IM.clock_resolution
                self.trigger_device.parent_device = IM.DDS.gate

    def generate_code(self, hdf5_file):

        print(f"'{self.name}' generating code...")

        # create list of times and raw_data for each device
        PseudoclockDevice.generate_code(self, hdf5_file)

        grp = self.init_device_group(hdf5_file)
        dtypes = [('time', np.uint32), ('freq', np.uint32), ('amp', np.uint16), ('phase', np.uint16), ('pid_setpoint', np.uint16)]

        # get values of all channels. channels might have different numbers of entries.
        for pseudoclock in self.child_devices:
            #print(pseudoclock)
            for clockline in pseudoclock.child_devices:
                #print(clockline)
                for IM in clockline.child_devices:
                    if False:
                        print(IM)
                    for dds in IM.child_devices:
                        dds.setpoint=0
                        #print(dds.name)
                        try:
                            prefix, channel = dds.connection.split()
                            channel = int(channel)
                        except:
                            raise LabscriptError('%s has invalid connection string: \'%s\'. ' % (dds.name, str(dds.connection)) + 'Format must be \'channel n\' with n from 0 to 4.')

                        gate = dds.gate
                        print(gate.name)
                        gate_cl = gate.parent_device.parent_device
                        gate_ps = gate_cl.parent_device
                        if False:
                            print(gate_ps.times[gate_cl])
                            print(gate.raw_output)
                            print(gate.child_devices)

                        # for connection in DDSs:
                        #     if connection in range(2):
                        #         # Dynamic DDS
                        #         dds = DDSs[connection]
                        #         print(dds.frequency.scale_factor)
                        #     else:
                        #         raise LabscriptError('%s %s has invalid connection string: \'%s\'. '%(dds.description,dds.name,str(dds.connection)) +
                        #                              'Format must be \'channel n\' with n from 0 to 4.')

                        times = pseudoclock.times[clockline]
                        if False:
                            print(f"'{dds.name}' times: {times}")
                        #print(f"'{self.name}' DDSs: {DDSs}")

                        # TODO: enable/disable act on the TTL. in table mode we need to know the RF level and set amp to minimum / last level.
                        #       if level is never set use manual values

                        out_table = np.zeros(len(times), dtype=dtypes)
                        out_table['freq'].fill(DEFAULT_RF_FREQ)

                        #print(f"Channel {connection} output: {[dds.frequency.raw_output,dds.amplitude.raw_output,dds.phase.raw_output]}")
                        # The last two instructions are left blank, for BLACS
                        # to fill in at program time.
                        out_table['time'][:]  = times
                        out_table['freq'][:]  = dds.frequency.raw_output
                        out_table['amp'][:]   = dds.amplitude.raw_output
                        out_table['phase'][:] = dds.phase.raw_output
                        # out_table['pid_setpoint'][:] = dds.setpoint.raw_output #"setpoint_flag" #dds.PIDbox.setpoint

                        if IM.table_mode:
                            grp.create_dataset('TABLE_DATA%i'%channel, compression=config.compression, data=out_table)
                            flags = (FLAG_TABLE_MODE) | (FLAG_TRIGGER_EACH_STEP if IM.trigger_each_step else 0)
                            grp.create_dataset('TABLE_OPT%i' % channel, compression=config.compression, data=np.array([flags], dtype=np.uint8))
                        else:
                            grp.create_dataset('STATIC_DATA%i'%channel, compression=config.compression, data=out_table)                        

                        if False:
                            print(f"'{dds.name}' generate_code, out_table:\n time/freq/amp/phase\n", out_table)

class power_check_boxes(QWidget):
    # Andi: power check boxes for each DDS
    labels = ['signal', 'amplifier', 'both', 'Modulation']  # labels for check boxes

    def __init__(self, parent, name, channel, signal=False, amplifier=False, Mod=False, align_horizontal=False):
        super(power_check_boxes, self).__init__(parent._ui)

        # init class
        self.parent    = parent                 # parent (DeviceTab instance)
        self.name      = name                   # channel name in connection table (string)
        self.channel   = channel                # channel number (integer)
        self.signal    = signal                 # initial state of signal check box (bool)
        self.amplifier = amplifier              # initial state of amplifier check box (bool)
        self.both      = signal and amplifier   # initial state of both check box (bool)
        self.PID       = False                  # initial state of PID
        self.Mod       = Mod                    # initial state of external imput for modulation

        # create layout
        grid = QGridLayout(self)
        self.setLayout(grid)

        # create check boxes
        states  = [signal, amplifier, signal and amplifier, Mod]
        connect = [self.onSignal, self.onAmp, self.onBoth, self.onMod]
        self.cb = []
        for i,name in enumerate(self.labels):
            cb = QCheckBox(name)
            cb.setChecked(states[i])
            cb.clicked.connect(connect[i])
            self.cb.append(cb)
            if align_horizontal: grid.addWidget(cb, 0, i)
            else:                grid.addWidget(cb, i, 0)

    def onSignal(self, state):
        # 'signal' clicked: manually insert event into parent event queue. see tab_base_classes.py @define_state(MODE_MANUAL, True)
        self.parent.event_queue.put(allowed_states=MODE_MANUAL, queue_state_indefinitely=True, delete_stale_states=False,
                                    data=[self._onSignal, [[self.channel, state], {}]])

    def onAmp(self, state, both=False):
        # 'amplifier' clicked: manually insert event into parent event queue. see tab_base_classes.py @define_state(MODE_MANUAL, True)
        self.parent.event_queue.put(allowed_states=MODE_MANUAL, queue_state_indefinitely=True, delete_stale_states=False,
                                    data=[self._onAmp, [[self.channel, state], {}]])

    def onBoth(self, state):
        # 'both' clicked: manually insert event into parent event queue. see tab_base_classes.py @define_state(MODE_MANUAL, True)
        self.parent.event_queue.put(allowed_states=MODE_MANUAL, queue_state_indefinitely=True, delete_stale_states=False,
                                    data=[self._onBoth, [[self.channel, state], {}]])

    def _onSignal(self, parent, channel, state):
        # executed by QT main thread (tab_base_classes.py Tab::mainloop). must be generator (with yield).
        info = "'%s' %s signal" % (self.name, 'enable' if state else 'disable')
        result = yield (self.parent.queue_work(self.parent.primary_worker, 'onSignal', channel, state))
        if (result is not None) and result:
            self.signal = state
            print(info)
            self.cb[0].setChecked(self.signal)
            self.set_both()
        else:
            print(info + ' failed!')
            self.cb[0].setChecked(self.signal)

    def _onAmp(self, parent, channel, state):
        # executed by QT main thread (tab_base_classes.py Tab::mainloop). must be generator (with yield).
        info = "'%s' %s amplifier" % (self.name, 'enable' if state else 'disable')
        result = yield (self.parent.queue_work(self.parent.primary_worker, 'onAmp', channel, state))
        if (result is not None) and result:
            self.amplifier = state
            print(info)
            self.cb[1].setChecked(self.amplifier)
            self.set_both()
        else:
            print(info + ' failed!')
            self.cb[1].setChecked(self.amplifier)

    def _onBoth(self, parent, channel, state):
        # executed by QT main thread (tab_base_classes.py Tab::mainloop). must be generator (with yield).
        info = "'%s' %s signal & amplifier" % (self.name, 'enable' if state else 'disable')
        result = yield (self.parent.queue_work(self.parent.primary_worker, 'onBoth', channel, state))
        if (result is not None) and result:
            self.signal    = state
            self.amplifier = state
            print(info)
            self.cb[0].setChecked(self.signal)
            self.cb[1].setChecked(self.amplifier)
            self.set_both()
        else:
            print(info + ' failed!')
            self.cb[2].setChecked(self.both)

    def set_both(self):
        # returns new checked state of 'both' checkbox
        # changes state only when signal and amplifier are both on or both off
        # this allows to click on 'both' to perform the last selection for both.
        if self.both:
            self.both = self.signal or self.amplifier
        else:
            self.both = self.signal and self.amplifier
        self.cb[2].setChecked(self.both)

    def get_save_data(self, data):
        "save current settings to data dictionary"
        state = (4 if self.both else 0)|(2 if self.amplifier else 0)|(1 if self.signal else 0)
        #print('get_save_data state =',state)
        data[self.name] = state

    def restore_save_data(self, data):
        "restore saved settings from data dictionary"
        if self.name in data:
            state = data[self.name]
            #print('restore_save_data state =', state)
            signal = (state & 1) == 1
            amp    = (state & 2) == 2
            both   = (state & 4) == 4
            if (signal == amp) and ((self.signal != signal) or (self.amplifier != amp)):
                self.onBoth(signal)
            else:
                if self.signal != signal: self.onSignal(signal)
                if self.amplifier != amp: self.onAmp(amp)
                self.both = both
                self.cb[2].setChecked(both)

    def onMod(self, state):
        #modulation according to the combobox
        self.parent.event_queue.put(allowed_states=MODE_MANUAL, queue_state_indefinitely=True, delete_stale_states=False,
                                data=[self._onMod_, [[self.channel, state], {}]])

    
    def _onMod_(self,  parent, channel, state):       
        # check if PID is still ON
        if state:
            parent.mod_box[self.channel].ui.radioButton_PID.setEnabled(True)
    
        elif not state: 
            parent.mod_box[self.channel].ui.radioButton_PID.setEnabled(False)
            if parent.mod_box[self.channel].ui.radioButton_PID.isChecked():
                parent.mod_box[self.channel].ui.radioButton_PID.setChecked(False)
                self.PID = state

        self.parent.event_queue.put(allowed_states=MODE_MANUAL, queue_state_indefinitely=True, delete_stale_states=False,
                                data=[self._onMod, [[self.channel, state], {}]])

    def _onMod(self, parent, channel, state):
        info = "'%s' Modulation for channel %i is %s" % (self.name, channel, 'enable' if state else 'disable')
        result = yield (self.parent.queue_work(self.parent.primary_worker, 'onMod', channel, state))
        if (result is not None) and result:
            self.Mod = state
            print(info)
            self.cb[3].setChecked(self.Mod)
            self.set_both()
        else:
            print(info + ' failed!')
            self.cb[3].setChecked(self.Mod)
        

    def  onPID(self, state):
        # 'PID' clicked: manually insert event into parent event queue. see tab_base_classes.py @define_state(MODE_MANUAL, True)
        self.parent.event_queue.put(allowed_states=MODE_MANUAL, queue_state_indefinitely=True, delete_stale_states=False,
                                    data=[self._onPID, [[self.channel, state], {}]])

    def _onPID(self, parent, channel, state):
        # executed by QT main thread (tab_base_classes.py Tab::mainloop). must be generator (with yield).
        info = "'%s' PID channel %i is %s" % (self.name, channel, 'enable' if state else 'disable')
        result = yield (self.parent.queue_work(self.parent.primary_worker, 'onPID', channel, state))
        if (result is not None) and result:
            self.PID = state
            print(info)
            self.cb[1].setChecked(self.PID)
            self.set_both()
        else:
            print(info + ' failed!')
            self.cb[1].setChecked(self.PID)

    def update(self, remote_values):
        """Update the display without sending commands to the QRF."""
        if "STATUS" not in remote_values:
            print(
                f"MOGlabs QRF: missing STATUS; "
                f"received {remote_values!r}"
            )
            return  # Preserve the previous displayed state.

        state = int(remote_values["STATUS"])

        self.signal = bool(state & 1)
        self.amplifier = bool(state & 2)
        self.both = self.signal and self.amplifier

        pid_status = str(
            remote_values["PID"]["STATUS"]
        ).strip().upper()

        self.PID = (
            pid_status.startswith("ENABLED")
            or pid_status in ("AMPL", "FREQ", "PHAS")
        )

        for checkbox, value in zip(
            self.cb[:3],
            (self.signal, self.amplifier, self.both),
        ):
            previous = checkbox.blockSignals(True)
            try:
                checkbox.setChecked(value)
            finally:
                checkbox.blockSignals(previous)

class MOD_boxes(QWidget):
    # Andre: PID box for each DDS
    labels = ['Proportional', 'Integral', 'Derivative', 'Setpoint', 'Invert']  # labels for check boxes

    def __init__(self, parent, name, channel, Proportional=False, Integral=False, Derivative=False, Setpoint=False, Invert=False):
        super(MOD_boxes, self).__init__(parent._ui)

        # init class
        self.parent       = parent                 # parent (DeviceTab instance)
        self.name         = name                   # channel name in connection table (string)
        self.channel      = channel                # channel number (integer)
        self.Proportional = Proportional           # initial state of signal check box (bool)
        self.Integral     = Integral               # initial state of amplifier check box (bool)
        self.Derivative   = Derivative             # initial state of both check box (bool)
        self.Setpoint     = Setpoint               # initial state of PID
        self.Invert       = Invert                 # initial state of PID
        self.error_display= False
        self.ErrorSignal  = 500

        # Capabilities
        self.base_units = {'proportional': ' ', 'integral': ' ', 'derivative': ' '}
        self.base_min = {'proportional': 0, 'integral': 0, 'derivative': -1}
        self.base_max = {'proportional': 100, 'integral': 100, 'derivative': +1}
        self.base_step = {'proportional': 0, 'integral': 0, 'derivative': 0}
        self.base_decimals = {'proportional': 3, 'integral': 3, 'derivative': 1}
        self.num_DDS = MAX_NUM_CHANNELS

        # Create P.I.D. objects
        PID_prop = {}
        for i in range(self.num_DDS):  # 4 is the number of DDS outputs on this device
            PID_prop['channel %d' % i] = {}
            for subchnl in ['proportional', 'integral', 'derivative']:
                PID_prop['channel %d' % i][subchnl] = {'base_unit': self.base_units[subchnl],
                                                       'min': self.base_min[subchnl],
                                                       'max': self.base_max[subchnl],
                                                       'step': self.base_step[subchnl],
                                                       'decimals': self.base_decimals[subchnl]
                                                       }

        # Create UI
        self.ui = UiLoader().load(os.path.join(os.path.dirname(os.path.realpath(__file__)),"./PID_blacs_widget.ui"))
        # self.ui.pushButton_invert.setIcon(QtGui.QIcon(':/qtutils/fugue/arrow-circle-double'))
        self.start_icon = QtGui.QIcon(':/qtutils/fugue/control')
        self.stop_icon = QtGui.QIcon(':/qtutils/fugue/control-stop-square')
        # self.ui.pushButton_errorSignal.setIcon(self.start_icon)
        # self.ui.pushButton_errorSignal.clicked.connect(lambda: self.display_errorSignal())
        self.ui.doubleSpinBox_Proportional.valueChanged.connect(lambda: self.set_proportional())
        self.ui.slider_Proportional.valueChanged.connect(lambda: self.slide_proportional())
        self.ui.doubleSpinBox_Integral.valueChanged.connect(lambda: self.set_integral())
        self.ui.slider_Integral.valueChanged.connect(lambda: self.slide_integral())
        self.ui.doubleSpinBox_Derivative.valueChanged.connect(lambda: self.set_derivative())
        self.ui.slider_Derivative.valueChanged.connect(lambda: self.slide_derivative())
        self.ui.doubleSpinBox_PreGain.valueChanged.connect(lambda: self.set_pregain())
        self.ui.slider_PreGain.valueChanged.connect(lambda: self.slide_pregain())
        self.ui.doubleSpinBox_SetPoint.valueChanged.connect(lambda: self.set_setpoint())

        self.ui.radioButton_PID.toggled.connect(self.onPID)

        self.ui.doubleSpinBox_Proportional.setEnabled(False)
        self.ui.slider_Proportional.setEnabled(False)
        self.ui.doubleSpinBox_Integral.setEnabled(False)
        self.ui.slider_Integral.setEnabled(False)
        self.ui.doubleSpinBox_Derivative.setEnabled(False)
        self.ui.slider_Derivative.setEnabled(False)
        self.ui.doubleSpinBox_SetPoint.setEnabled(False)
        self.ui.radioButton_PID.setEnabled(False)


        self.ui.comboBox_modulation.currentTextChanged.connect(lambda: self.setMod())


        # self.ui.slider_ErrorSignal.setSliderPosition(self.ErrorSignal)

        self.parent.auto_place_widgets((f"Modulation External Input settings for channel {self.channel}",{"Ext_Input":self.ui}))

        # yield(self.parent.queue_work(self.parent.primary_worker,'print_main', notify_queue))

    def slide_pregain(self):
        value = self.ui.slider_PreGain.value()
        self.ui.doubleSpinBox_PreGain.setValue(value)

    def set_pregain(self):
        value = self.ui.doubleSpinBox_PreGain.value()
        self.ui.slider_PreGain.setSliderPosition(value)
        self.parent.event_queue.put(allowed_states=MODE_MANUAL, queue_state_indefinitely=True, delete_stale_states=False,
                                    data=[self._set_pregain, [[self.channel, value], {}]])

    def _set_pregain(self, parent, channel, value=0):
        info = "'%s' PID proportional set to %s" % (self.name, value)
        result = yield (self.parent.queue_work(self.parent.primary_worker, 'pregainMod', channel, value))
        if (result is not None) and result:
            print(info)
        else:
            print(info + ' failed!')        

    def slide_proportional(self):
        value = self.ui.slider_Proportional.value()
        self.ui.doubleSpinBox_Proportional.setValue(value)
    
    def set_proportional(self):
        value = self.ui.doubleSpinBox_Proportional.value()
        self.ui.slider_Proportional.setSliderPosition(value)
        self.parent.event_queue.put(allowed_states=MODE_MANUAL, queue_state_indefinitely=True, delete_stale_states=False,
                                    data=[self._setPID, [[self.channel, 'P', value], {}]])

    def slide_integral(self):
        value = self.ui.slider_Integral.value()
        self.ui.doubleSpinBox_Integral.setValue(value)

    def set_integral(self):
        value = self.ui.doubleSpinBox_Integral.value()
        self.ui.slider_Integral.setSliderPosition(value)
        self.parent.event_queue.put(allowed_states=MODE_MANUAL, queue_state_indefinitely=True, delete_stale_states=False,
                                    data=[self._setPID, [[self.channel, 'I', value], {}]])

    def slide_derivative(self):
        value = self.ui.slider_Derivative.value()
        self.ui.doubleSpinBox_Derivative.setValue(value)

    def set_derivative(self):
        value = self.ui.doubleSpinBox_Derivative.value()
        self.ui.slider_Derivative.setSliderPosition(value)
        self.parent.event_queue.put(allowed_states=MODE_MANUAL, queue_state_indefinitely=True, delete_stale_states=False,
                                    data=[self._setPID, [[self.channel, 'D', value], {}]])

    def setMod(self):
        parameter = self.ui.comboBox_modulation.currentText()
        self.parent.event_queue.put(allowed_states=MODE_MANUAL, queue_state_indefinitely=True, delete_stale_states=False,
                                    data=[self._setMod, [[self.channel, parameter], {}]])

    def _setMod(self, parent, channel, parameter):
        info = "'%s' Channel %i's Modulation set to %s " % (self.name, channel, parameter)
    
        result = yield (self.parent.queue_work(self.parent.primary_worker, 'setMod', channel, parameter))
        print(info + (' ok' if (result is not None) and result else ' failed'))

    def _setPID(self, parent, channel, type, value):
        info = "'%s' PID channel %i set %s to %s" % (self.name, channel, type, value)
        result = yield (self.parent.queue_work(self.parent.primary_worker, 'setPID', channel, type, value))
        print(info + (' ok' if (result is not None) and result else ' failed'))

    def set_setpoint(self):
        value = self.ui.doubleSpinBox_SetPoint.value()
        self.parent.event_queue.put(allowed_states=MODE_MANUAL, queue_state_indefinitely=True, delete_stale_states=False,
                                    data=[self._set_setpoint, [[self.channel, value], {}]])
    
    def _set_setpoint(self, parent, channel, value):
        info = "'%s' PID setpoint set to %s" % (self.name, value)
        result = yield (self.parent.queue_work(self.parent.primary_worker, 'setpointPID', channel, value))
        if (result is not None) and result:
            print(info)
        else:
            print(info + ' failed!')                

    def invertPID(self, state=True):
        # 'PID' clicked: manually insert event into parent event queue. see tab_base_classes.py @define_state(MODE_MANUAL, True)
        self.parent.event_queue.put(allowed_states=MODE_MANUAL, queue_state_indefinitely=True, delete_stale_states=False,
                                    data=[self._invertPID, [[self.channel, state], {}]])

    def _invertPID(self, parent, channel, state=True):
        info = "'%s' PID polarity got inverted to %s" % (self.name, 'ON' if state else 'OFF')
        result = yield (self.parent.queue_work(self.parent.primary_worker, 'invertPID', channel, state))
        if (result is not None) and result:
            print(info)
        else:
            print(info + ' failed!')

    def display_errorSignal(self):
        if not self.error_display:
            # self.ui.pushButton_errorSignal.setIcon(self.stop_icon)
            self.error_display = True
            self.parent.event_queue.put(allowed_states=MODE_MANUAL, queue_state_indefinitely=True, delete_stale_states=False,
                                        data=[self._display_errorSignal, [[self.channel, ], {}]])
        else:
            # self.ui.pushButton_errorSignal.setIcon(self.start_icon)
            self.error_display = False
            # self.ui.slider_ErrorSignal.setSliderPosition(500)        
        
    def _display_errorSignal(self, parent, channel):
        result = yield(self.parent.queue_work(self.parent.primary_worker,'errorPID', channel) )
        if (result is not None):
            # self.ui.slider_ErrorSignal.setSliderPosition(result)
            print('displaying error')
        else:
            # self.ui.slider_ErrorSignal.setSliderPosition(0)
            print('displaying error'+ ' failed!')

    def update(self, remote_values):
        """Update PID controls without sending gain commands."""
        for name, key in (
            ("Proportional", "P"),
            ("Integral", "I"),
            ("Derivative", "D"),
        ):
            spinbox = getattr(self.ui, "doubleSpinBox_" + name)
            slider = getattr(self.ui, "slider_" + name)

            spinbox_previous = spinbox.blockSignals(True)
            slider_previous = slider.blockSignals(True)

            try:
                spinbox.setValue(remote_values[key])
                slider.setValue(remote_values[key])
            finally:
                slider.blockSignals(slider_previous)
                spinbox.blockSignals(spinbox_previous)

    def onPID(self, state):
        # 'PID' clicked: manually insert event into parent event queue. see tab_base_classes.py @define_state(MODE_MANUAL, True)
        print("clicked")
        if state:
            self.ui.doubleSpinBox_Proportional.setEnabled(True)
            self.ui.slider_Proportional.setEnabled(True)
            self.ui.doubleSpinBox_Integral.setEnabled(True)
            self.ui.slider_Integral.setEnabled(True)
            self.ui.doubleSpinBox_Derivative.setEnabled(True)
            self.ui.slider_Derivative.setEnabled(True)
            self.ui.doubleSpinBox_SetPoint.setEnabled(True)
        else:
            self.ui.doubleSpinBox_Proportional.setEnabled(False)
            self.ui.slider_Proportional.setEnabled(False)
            self.ui.doubleSpinBox_Integral.setEnabled(False)
            self.ui.slider_Integral.setEnabled(False)
            self.ui.doubleSpinBox_Derivative.setEnabled(False)
            self.ui.slider_Derivative.setEnabled(False)
            self.ui.doubleSpinBox_SetPoint.setEnabled(False)

        self.parent.event_queue.put(allowed_states=MODE_MANUAL, queue_state_indefinitely=True, delete_stale_states=False,
                                    data=[self._onPID, [[self.channel, state], {}]])

    def _onPID(self, parent, channel, state):
        # executed by QT main thread (tab_base_classes.py Tab::mainloop). must be generator (with yield).
        info = "'%s' PID channel %i is %s" % (self.name, channel, 'enable' if state else 'disable')
        result = yield (self.parent.queue_work(self.parent.primary_worker, 'onPID', channel, state))
        if (result is not None) and result:
            self.PID = state
            print(info)
            # self.cb[1].setChecked(self.PID)
            # self.set_both()

        else:
            print(info + ' failed!')
            # self.cb[1].setChecked(self.PID)

@BLACS_tab
class MOGLabs_QRF_Tab(DeviceTab):
    def initialise_GUI(self):
        # Andi: reduce number of log entries in logfile (labscript-suite/logs/BLACS.log)
        self.logger.setLevel(log_level)

        # Capabilities
        self.base_units = {'freq': 'MHz', 'amp': 'dBm', 'phase': 'Degrees'}
        self.base_min = {'freq': MIN_RF_FREQ, 'amp': MIN_RF_AMP, 'phase': MIN_RF_PHASE}
        self.base_max = {'freq': MAX_RF_FREQ, 'amp': MAX_RF_AMP, 'phase': MAX_RF_PHASE}
        self.base_step = {'freq': 1.0, 'amp': 1.0, 'phase': 1.0}
        self.base_decimals = {'freq': 3, 'amp': 2, 'phase': 3}  # TODO: find out what the phase precision is! #freq was at 6
        self.num_DDS = MAX_NUM_CHANNELS


        connection_object = self.settings['connection_table'].find_by_name(self.device_name)
        connection_table_properties = connection_object.properties

        self.addr = connection_table_properties['addr']
        self.port = connection_table_properties['port']
        self.worker_args = connection_table_properties['worker_args']

        # ------------------------------------------------------------------
        # Create DDS outputs (STANDARD BLACS naming: channel X)
        # ------------------------------------------------------------------
        dds_prop = {}
        for i in range(self.num_DDS):
            ch_name = f'channel {i}'
            dds_prop[ch_name] = {}

            for subchnl in ['freq', 'amp', 'phase']:
                dds_prop[ch_name][subchnl] = {
                    'base_unit': self.base_units[subchnl],
                    'min': self.base_min[subchnl],
                    'max': self.base_max[subchnl],
                    'step': self.base_step[subchnl],
                    'decimals': self.base_decimals[subchnl],
                }

        self.create_dds_outputs(dds_prop)

        # Create widgets
        dds_widgets, ao_widgets, do_widgets = self.auto_create_widgets()
        self.auto_place_widgets(("DDS Outputs", dds_widgets))

        # ------------------------------------------------------------------
        # Worker
        # ------------------------------------------------------------------
        self.create_worker(
            "main_worker",
            MOGLabs_QRF_Worker,
            {'addr': self.addr, 'port': self.port, 'worker_args': self.worker_args}
        )
        self.primary_worker = "main_worker"

        self.supports_remote_value_check(True)
        self.supports_smart_programming(True)

        # ------------------------------------------------------------------
        # Build mapping: "channel X" → "your_name"
        # ------------------------------------------------------------------
        channels = {}
        for pseudoclock in connection_object.child_list.values():
            for clockline in pseudoclock.child_list.values():
                for IM in clockline.child_list.values():
                    for name, child in IM.child_list.items():
                        channels[child.parent_port] = name

        print("Channel mapping:", channels)

        # ------------------------------------------------------------------
        # Enhance UI: add custom labels + checkboxes
        # ------------------------------------------------------------------
        place_below = False
        layout = self.get_tab_layout()
        count = layout.count()

        self.power_cb = [None for _ in range(MAX_NUM_CHANNELS)]

        for i in range(count):
            widget = layout.itemAt(i).widget()
            if widget is None:
                continue

            children = widget.findChildren(ToolPaletteGroup)

            for child in children:
                if 'DDS Outputs' not in child._widget_groups:
                    continue

                _, toolpalette, _ = child._widget_groups['DDS Outputs']

                for j, dds in enumerate(toolpalette._widget_list):

                    layout = dds._layout
                    channel = dds._hardware_name  # "channel X"

                    # Extract index
                    try:
                        channel_index = int(channel.split(' ')[-1])
                    except ValueError:
                        print(f"Unexpected channel name '{channel}'")
                        continue

                    # Get custom name
                    custom_name = channels.get(channel, channel)

                    # -----------------------------
                    # 🔹 Add nice label under DDS
                    # -----------------------------
                    label = QLabel(custom_name)
                    label.setAlignment(Qt.AlignCenter)
                    label.setStyleSheet("""
                        QLabel {
                            color: #0d0d0d;
                            font-size: 8pt;
                            font-style: italic;
                        }
                    """)

                    # place label 
                    layout.addWidget(label, 0, 0, 1, 2)

                    # -----------------------------
                    # 🔹 Add checkbox (your logic)
                    # -----------------------------
                    cb = power_check_boxes(
                        parent=self,
                        name=custom_name,
                        channel=channel_index,
                        align_horizontal=place_below
                    )

                    if place_below:
                        layout.addWidget(cb)
                    else:
                        layout.addWidget(cb, 1, 1)

                    # store reference
                    if 0 <= channel_index < MAX_NUM_CHANNELS:
                        self.power_cb[channel_index] = cb
                    else:
                        print(f'Error: max channels {MAX_NUM_CHANNELS}, found {len(toolpalette._widget_list)}')
                        exit()
        # Andre: PID SECTION #######################################################################
 

        if True:
            self.mod_box = [None for _ in range(MAX_NUM_CHANNELS)]
            for ch in range(4):
                box_name=str('MOD'+str(ch))
                self.mod_box[ch] = MOD_boxes(parent=self, name=box_name, channel=ch)
        # ============================================================
        # BLUE IMAGING RUNTIME FREQUENCY TEST
        # ============================================================

        if self.device_name == "QRF_Blue":

            self.runtime_freq = QDoubleSpinBox()
            self.runtime_freq.setRange(5.0, 250.0)
            self.runtime_freq.setDecimals(6)
            self.runtime_freq.setSuffix(" MHz")
            self.runtime_freq.setValue(75.0)

            self.runtime_freq_button = QPushButton(
                "Set Imaging Frequency"
            )

            self.runtime_freq_button.clicked.connect(
            lambda checked=False: self.test_runtime_frequency()
            )

            controls = QWidget()
            layout = QHBoxLayout(controls)

            layout.addWidget(self.runtime_freq)
            layout.addWidget(self.runtime_freq_button)

            self.get_tab_layout().addWidget(controls)
            # ============================================================
            # AUTOMATIC FREQUENCY CHANGE: ORCA EVENT LISTENER
            # ============================================================

            self._imaging_event_ctx = zmq.Context.instance()

            self._imaging_event_sub = self._imaging_event_ctx.socket(
                zmq.SUB
            )

            self._imaging_event_sub.setsockopt(
                zmq.SUBSCRIBE, b""
            )

            self._imaging_event_sub.setsockopt(
                zmq.RCVHWM, 10
            )

            self._imaging_event_sub.connect(
                "tcp://127.0.0.1:5557"
            )

            # Check for ORCA notifications every 10 ms.
            self._imaging_event_timer = QTimer()
            self._imaging_event_timer.setInterval(10)

            self._imaging_event_timer.timeout.connect(
                self._poll_imaging_events
            )

            self._imaging_event_timer.start()
    @define_state(MODE_MANUAL | MODE_BUFFERED, True)
    def test_runtime_frequency(self):

        frequency = float(self.runtime_freq.value())

        self.logger.warning(
            f"RUNTIME FREQUENCY BUTTON PRESSED: {frequency} MHz"
        )

        result = yield self.queue_work(
            self.primary_worker,
            "set_imaging_frequency_runtime",
            frequency
        )

        self.logger.warning(
            f"RUNTIME FREQUENCY RESULT: {result} MHz"
        )
    def _poll_imaging_events(self):
        """Receive first-image events from the ORCA worker."""

        if self.device_name != "QRF_Blue":
            return

        for _ in range(10):

            try:
                event = self._imaging_event_sub.recv_json(
                    flags=zmq.NOBLOCK
                )

            except zmq.Again:
                break

            except Exception:
                self.logger.exception(
                    "Invalid ORCA imaging-frequency event"
                )
                break

            if event.get("event") != "image1_ready":
                continue

            shot_name = event.get("shot")

            if (
                not isinstance(shot_name, str)
                or not shot_name.endswith(".h5")
            ):
                self.logger.warning(
                    "Ignored bad ORCA shot event: %r",
                    event
                )
                continue

            self._automatic_imaging_frequency_change(
                shot_name
            )


    @define_state(MODE_MANUAL | MODE_BUFFERED, True)
    def _automatic_imaging_frequency_change(self, shot_name):

        result = yield self.queue_work(
            self.primary_worker,
            "switch_to_second_imaging_frequency",
            shot_name
        )

        self.logger.warning(
            "AUTO_BLUE_FREQ shot=%s result=%r",
            shot_name,
            result
        )
    def get_save_data(self):
        # Andi: save user selection on shutdown
        data = {}
        for cb in self.power_cb:
            cb.get_save_data(data)
        #print("'%s' get_save_data:" % self.device_name, data)
        return data

    def restore_save_data(self, data):
        # Andi: restore user selection on restart
        # print("'%s' restore_save_data:" % self.device_name, data)
        for cb in self.power_cb:
            cb.restore_save_data(data)

    @define_state(MODE_MANUAL | MODE_BUFFERED, True)
    def get_error( self, channel, notify_queue, control, error_slider):
        if control:
            error_values = yield(self.queue_work(self.primary_worker, 'errorPID', channel))
            return error_values

    # Andi: we use check_remote_values to get state of all GUI elements of QRF incl. ON/OFF, PID.
    # problem:
    #       - this function overwrites super = blacs.device_base_classe.check_remote_values
    #       - the decorator blacs.tab_base_classes.define_state is also used in the super class
    #         and does NOT call blacs.device_base_classe.check_remote_values directly but inserts into the event_queue.
    #       - this has the unexpected side-effect that when we call super here it is NOT immediately executed!
    #         but only AFTER we return here. This causes that self._last_remote_values here is NOT updated!
    # solution:
    #       - we insert another function self._update_remote_values into event queue which is called
    #         after blacs.device_base_classe.check_remote_values returns
    #       - its a bit messy and inefficient due to the many events but it works and I do not know how to do it better.
    # alternative:
    #       - call here: yield(self.queue_work(self._primary_worker,'check_remote_values'))
    #         to get the remote values from the worker and in the second call from the super
    #         only return the already obtained values. but this is most likeley even less efficient.

    @define_state(MODE_MANUAL,True)
    def check_remote_values(self):
        super(MOGLabs_QRF_Tab, self).check_remote_values()
        self.event_queue.put(allowed_states=MODE_MANUAL,
                             queue_state_indefinitely=True,
                             delete_stale_states=False,
                             data=[self._update_remote_values, [[], {}]])
        #print('check_remove_values:', self._last_remote_values)

    def _update_remote_values(self, parent):
        #print('update_remove_values:', self._last_remote_values)
        for ch in range(4):
            ch_data = self._last_remote_values['channel %i'%ch]
            self.power_cb[ch].update(ch_data)
            self.mod_box[ch].update(ch_data['PID'])

# @BLACS_worker # Andi: disabled due to warning

class MOGLabs_QRF_Worker(Worker):
    def _set_qrf_phase(self, phase):
        self._qrf_phase = phase
        if TRACE_QRF_COMMANDS and self.device_name in ("QRF_Blue", "QRF_Red"):
            self.logger.warning(
                "QRF_PHASE monotonic=%.6f phase=%s shot=%s",
                time.monotonic(), phase, getattr(self, 'shot_file', None),
            )

    def init(self):
        global h5py
        import labscript_utils.h5_lock, h5py

        # Andi: reduce number of log entries in logfile (labscript-suite/logs/BLACS.log)
        self.logger.setLevel(log_level)

        self._set_qrf_phase('initialising')
        self.PIDstatus={}
    
        self.smart_cache = {'TABLE_DATA': ''}
        self.smart_cache = {'STATIC_DATA': ''}
        self.ModStatus = {}            
        self.ModParameter = {} 

        # Recover channels from a previous buffered shot before BLACS starts.
        # QRF_Red must start in NSB on all four physical channels, so the
        # front panel can change FREQ/POW before a shot is queued.
        if self.reconnect('init'):
            for channel in range(MAX_NUM_CHANNELS):
                physical_ch = channel + 1
                current_mode = self.dev.ask(f"MODE,{physical_ch}").strip().upper()

                if self.device_name == "QRF_Red":
                    if current_mode == "TSB":
                        table_status = self.dev.ask(
                            f"TABLE,STATUS,{physical_ch}"
                        ).strip().upper()
                        if table_status not in ("EMPTY", "READY"):
                            self.dev.cmd(f"TABLE,STOP,{physical_ch}")
                        self.dev.cmd(f"TABLE,CLEAR,{physical_ch}")
                        self.dev.cmd(f"MODE,{physical_ch},NSB")
                    elif current_mode != "NSB":
                        self.dev.cmd(f"MODE,{physical_ch},NSB")

                    # Sisyphus (CH1), Red MOT (CH2), and the spare CH4
                    # are enabled in normal mode for manual/front-panel use.
                    # CH3's external AM configuration is restored below.
                    if physical_ch in (1, 2, 4):
                        self.dev.cmd(f"ON,{physical_ch},ALL")
                    else:
                        self.dev.cmd(f"ON,{physical_ch},SIG")
                    actual_mode = self.dev.ask(f"MODE,{physical_ch}").strip().upper()
                    if actual_mode != "NSB":
                        raise RuntimeError(
                            f"QRF_Red CH{physical_ch}: expected NSB at startup, "
                            f"got {actual_mode}"
                        )
                    print(f"QRF_Red CH{physical_ch} STARTUP MODE: {actual_mode}")
                else:
                    # Preserve the existing startup behavior of QRF_Blue.
                    if current_mode == "TSB":
                        self.dev.cmd(f"TABLE,CLEAR,{physical_ch}")
                        self.dev.cmd(f"MODE,{physical_ch},NSB")
                    elif current_mode != "NSB":
                        self.dev.cmd(f"MODE,{physical_ch},NSB")
                    self.dev.cmd(f"ON,{physical_ch},SIG")

                self.ModStatus[channel] = False
                self.ModParameter[channel] = 'AMPL'
                self.PIDstatus[channel] = False
                ask = self.dev.ask(f'PID,STATUS,{physical_ch}')

            self.restore_imaging_am(2)
            if self.device_name == "QRF_Blue":
                self.dev.cmd("ON,3,ALL")
                print("Blue Imaging QRF: RF output kept ON")
        self._set_qrf_phase('manual')

    def reconnect(self, name):
        # Andi: try to connect to device. returns True on success, otherwise False.
        #       check if self.dev is None if device is connected or not and call this again.
        try:
            self.dev = MOGDevice(self.addr, self.port)
        except Exception: # on Linux gives OSError, on Windows dont know
            self.dev = None
            print('%s: no connection.' % (name))
            return False
        self.dev.flush()
        if TRACE_QRF_COMMANDS and self.device_name in ("QRF_Blue", "QRF_Red"):
            import sys
            original_cmd = self.dev.cmd

            def traced_cmd(command):
                caller = sys._getframe(1).f_code.co_name
                started = time.monotonic()
                phase = getattr(self, '_qrf_phase', 'unknown')
                self.logger.warning(
                    "QRF_WRITE BEGIN monotonic=%.6f phase=%s caller=%s command=%s",
                    started, phase, caller, command,
                )
                # Observe the existing command; preserve its result or exception.
                try:
                    result = original_cmd(command)
                except Exception as error:
                    self.logger.warning(
                        "QRF_WRITE ERROR monotonic=%.6f elapsed_ms=%.3f "
                        "phase=%s caller=%s command=%s error=%r",
                        time.monotonic(), 1000 * (time.monotonic() - started),
                        phase, caller, command, error,
                    )
                    raise
                self.logger.warning(
                    "QRF_WRITE END monotonic=%.6f elapsed_ms=%.3f "
                    "phase=%s caller=%s command=%s",
                    time.monotonic(), 1000 * (time.monotonic() - started),
                    phase, caller, command,
                )
                return result

            self.dev.cmd = traced_cmd
        return True

    def check_remote_values(self):
        # Andi: try to reconnect. return 0's on failure.
        results = {}
        if (self.dev is None) and not self.reconnect('check_remote_values'):
            for i in range(MAX_NUM_CHANNELS):
                results['channel %d' % i] = {}
                results['channel %d' % i]['freq'] = 0.0
                results['channel %d' % i]['amp']  = 0.0
                results['channel %d' % i]['phase'] = 0.0
            return results
        # Get the currently output values:
        for i in range(MAX_NUM_CHANNELS):
            results['channel %d' % i] = {}
            freq = float(self.dev.ask('FREQ,%d' % (i + 1)).split()[0])
            amp = float(self.dev.ask('POW,%d' % (i + 1)).split()[0])
            phase = float(self.dev.ask('PHASE,%d' % (i + 1)).split()[0])

            results['channel %d' % i]['freq'] = freq
            results['channel %d' % i]['amp'] = amp
            results['channel %d' % i]['phase'] = phase
            # print(results)

            # signal (1), amplifier (2) or both (3)
            rsp = self.dev.ask(f'STATUS,{i + 1}')
            results['channel %d' % i]['STATUS'] = int(rsp)

            pid = {}
            rsp = self.dev.ask(f'PID,STATUS,{i + 1}')
            if rsp.startswith('ENABLED'):
                pid['STATUS'] = rsp.split(',')[1].strip()
            else:
                pid['STATUS'] = rsp
            for q in ['P','I','D']:
                rsp = self.dev.ask(f'PID,GAIN,{i+1},{q})')
                pid[q] = int(round(float(rsp)*100)) # value in %
            results['channel %d' % i]['PID'] = pid

        #print('remote values =', results)
        return results

    def program_manual(self, front_panel_values):
        self._set_qrf_phase('programming_manual')
        # try to reconnect. return on failure.
        if (self.dev is None) and (not self.reconnect('program_manual')):
            return
        # BLACS manual edits can change RF settings on CH1/CH2 once the
        # preceding shot has returned them to NSB. Never send static
        # frequency/power/phase commands to an active table-mode channel.
        for i in range(MAX_NUM_CHANNELS):
            if self.device_name == "QRF_Red" and i in (0, 1):
                mode = self.dev.ask(f"MODE,{i+1}").strip().upper()
                if mode == "TSB":
                    self.logger.warning(
                        "Skipping manual FREQ/POW/PHASE for CH%d: still in TSB", i+1
                    )
                    continue
            for subchnl in ['freq', 'amp', 'phase']:
                self.program_static(i, subchnl, front_panel_values['channel %d' % i][subchnl])
            # for pid_setting in ['P', 'I', 'D', 'SetPoint']:
            #     self.program_PID(i, pid_setting, PID_values['channel %d' % i][pid_setting])

        # In BLACS manual mode, keep CH1 and CH2 RF signals enabled.
        # This makes their QRF LEDs green if their amplifiers are also on.
        # WARNING: RF (and potentially laser light) remains on between shots.
        if self.device_name == "QRF_Red":
            self.dev.cmd("ON,1,SIG")
            self.dev.cmd("ON,2,SIG")
        values = self.check_remote_values()
        self._set_qrf_phase('manual')
        return values

    def program_static(self, channel, type, value):
        if type == 'freq':
            # print(value)
            command = 'FREQ,%d,%fMHz' % (channel + 1, value)
            self.dev.cmd(command)
        elif type == 'amp':
            if self.device_name == "QRF_Blue" and channel == 2:
                value = 15.0

            self.dev.cmd('POW,%d,%f dBm' % (channel + 1, value))
        elif type == 'phase':
            # print(value)
            command = 'PHASE,%d,%fdeg' % (channel + 1, value)
            self.dev.cmd(command)
        else:
            raise TypeError(type)
        # Now that a static update has been done, we'd better invalidate the saved STATIC_DATA:
        self.smart_cache['STATIC_DATA'] = None
    def set_imaging_frequency_runtime(self, frequency_mhz):
        
        if self.device_name != "QRF_Blue":
            raise RuntimeError("Not the blue imaging QRF")

        if self.dev is None:
            raise RuntimeError("QRF is not connected")

        frequency_mhz = float(frequency_mhz)

        if not MIN_RF_FREQ <= frequency_mhz <= MAX_RF_FREQ:
            raise ValueError("Frequency outside QRF limits")

        # Physical channel 3 = Python channel 2
        self.dev.cmd(
            f"FREQ,3,{frequency_mhz:.6f}"
        )

        # Verify frequency actually programmed
        actual_freq = float(
            self.dev.ask("FREQ,3").split()[0]
        )

        print(
            f"Blue imaging QRF: "
            f"requested={frequency_mhz:.6f} MHz, "
            f"actual={actual_freq:.6f} MHz"
        )

        return actual_freq
    def switch_to_second_imaging_frequency(self, shot_name):
        """Switch blue imaging frequency after Image 1."""

        if self.device_name != "QRF_Blue":
            return {
                "ok": False,
                "reason": "not_blue"
            }

        if getattr(self, "_qrf_phase", None) != "buffered_ready":
            return {
                "ok": False,
                "reason": "not_buffered"
            }

        if shot_name != getattr(self, "_active_shot_name", None):
            return {
                "ok": False,
                "reason": "wrong_shot",
                "shot": shot_name
            }

        if getattr(self, "_second_freq_done", False):
            return {
                "ok": True,
                "reason": "already_switched"
            }

        frequency_mhz = getattr(
            self,
            "_second_freq_mhz",
            None
        )

        if frequency_mhz is None:
            return {
                "ok": False,
                "reason": "no_second_frequency"
            }

        # Reuse the method already tested successfully.
        actual = self.set_imaging_frequency_runtime(
            frequency_mhz
        )

        if abs(actual - frequency_mhz) > 0.001:
            raise RuntimeError(
                f"QRF imaging frequency mismatch: "
                f"wanted {frequency_mhz} MHz, "
                f"got {actual} MHz"
            )

        self._second_freq_done = True

        self.logger.warning(
            "AUTO_BLUE_FREQ SUCCESS shot=%s actual=%.6f MHz",
            shot_name,
            actual
        )

        return {
            "ok": True,
            "frequency_mhz": actual
        }
    def transition_to_buffered(self, device_name, h5file, initial_values, fresh):
        self.shot_file = h5file
        self._set_qrf_phase('preparing')
        # try to reconnect. return on failure.
        if (self.dev is None) and (not self.reconnect('check_remote_values')):
            # Andi: TODO update code as in test case without connection above!
            # each channel can be in table mode or not and in table mode can be triggered one time or each step
            # these options are given in connection table.
            # the table_data contains time/frequency/amplitude/phase for all cases.
            # time is in seconds and needs to be divided by 5us and is needed only in table mode with single trigger.
            return False

        # Store the initial values in case we have to abort and restore them:
        self.initial_values = initial_values
        print(f"'{device_name}' Transition to buffered. Device info: {self.dev.ask('info')}  ")
        # Store the final values to for use during transition_to_static:
        self.final_values = {}
        static_data = None
        table_data = None

        self.shot_file = h5file

        # ============================================================
        # PREPARE AUTOMATIC IMAGE 2/3 FREQUENCY
        # ============================================================

        self._active_shot_name = os.path.basename(h5file)
        self._second_freq_done = False
        self._second_freq_mhz = None

        with h5py.File(self.shot_file, 'r') as hdf5_file:

            if self.device_name == "QRF_Blue":

                globals_attrs = hdf5_file["globals"].attrs

                if bool(globals_attrs.get("rearrangement", False)):

                    if "ImagingTweez_Frq_2" not in globals_attrs:
                        raise RuntimeError(
                            "Missing ImagingTweez_Frq_2 shot global"
                        )

                    # Global is in Hz; QRF command expects MHz.
                    self._second_freq_mhz = (
                        float(globals_attrs["ImagingTweez_Frq_2"])

                    )

                    if not (
                        MIN_RF_FREQ
                        <= self._second_freq_mhz
                        <= MAX_RF_FREQ
                    ):
                        raise RuntimeError(
                            f"Invalid imaging frequency: "
                            f"{self._second_freq_mhz} MHz"
                        )

                    self.logger.warning(
                        "AUTO_BLUE_FREQ ARMED shot=%s target=%.6f MHz",
                        self._active_shot_name,
                        self._second_freq_mhz
                    )

            group = hdf5_file['/devices/' + device_name]
            for channel in range(MAX_NUM_CHANNELS):
                # If there are values to set the unbuffered outputs to, set them now:
                static_data = None
                table_data = None
                if 'STATIC_DATA%i'%channel in group:
                    static_data = group['STATIC_DATA%i'%channel][:]
                if 'TABLE_DATA%i'%channel in group:
                    table_data = group['TABLE_DATA%i'%channel][:]

                if table_data is not None: #Added by Andre
                    current_mode = self.dev.ask(
                        f"MODE,{channel+1}"
                    ).strip().upper()

                    if current_mode != "TSB":
                        self.dev.cmd(f"MODE,{channel+1},TSB")         
                    self.dev.cmd(f'TABLE,CLEAR,{channel+1}')            
                    self.dev.cmd(F'TABLE,EDGE,{channel+1},RISING') # set trigger edge rising
                    print(f"Ch {channel} in table mode:")
                    if True:
                        data = table_data
                        for i, line in enumerate(data):
                            st = time.time()
                            # oldtable = self.smart_cache['TABLE_DATA%i'%channel]
                            ddsno = channel
                            if fresh or (line['freq'], line['phase' ], line['amp']) != 0:
                                # Only Sisyphus CH1 needs a true RF-OFF table entry.
                                # 0.000 means 0 dBm (still RF), whereas 0x0 is DDS OFF.
                                if self.device_name == "QRF_Red" and channel == 0 and line['amp'] == 0:
                                    rf_power = "0x0"
                                else:
                                    rf_power = f"{1e-2 * line['amp']:.3f}"
                                command = f"TABLE,APPEND,{ddsno+1},{1e-3*line['freq']:.3f},{rf_power},{line['phase']:.3f},0x1,TRIG"
                                print(f"A line in the table of Ch {ddsno} has changed sending command", command)
                                self.dev.cmd(command)

                            et = time.time()
                            tt = et - st
                            self.logger.debug('Time spent on line %s: %s' % (i, tt))
                        # command = 'TABLE,APPEND,%d,10,0x0,0,0x1, TRIG' % (channel+1)
                        # print(f"A line in the table of Ch {channel} has changed sending command", command)
                        # self.dev.cmd(command)
                        # -------------------------------------------------
                    # RedMOT output diagnostic
                    # -------------------------------------------------

                    if self.device_name == "QRF_Red" and channel == 1:

                        print(
                            "REDMOT STATUS BEFORE ON ALL:",
                            self.dev.ask("STATUS,2"),
                        )

                        self.dev.cmd("ON,2,ALL")

                        print(
                            "REDMOT STATUS AFTER ON ALL:",
                            self.dev.ask("STATUS,2"),
                        )


                    # -------------------------------------------------
                    # Sisyphus is on QRF_Red physical CH1 (Python channel 0).
                    # MODE,1,TSB and arming the table are independent of the
                    # external PID voltage; ensure the CH1 RF output is enabled.
                    # -------------------------------------------------
                    if self.device_name == "QRF_Red" and channel == 0:
                        self.dev.cmd("ON,1,ALL")
                        status = int(self.dev.ask("STATUS,1"))
                        print(f"SISYPHUS CH1 output STATUS before ARM: {status}")
                        if status != 3:
                            raise RuntimeError(f"Sisyphus CH1 RF signal/amplifier not enabled: STATUS={status}")

                    # -------------------------------------------------
                    # ARM EVERY TABLE-MODE CHANNEL
                    # -------------------------------------------------

                    self.dev.cmd(
                        'TABLE,ARM,%i' % (channel + 1)
                    )


                    # -------------------------------------------------
                    # RedMOT diagnostics after ARM
                    # -------------------------------------------------

                    if self.device_name == "QRF_Red" and channel == 1:

                        print(
                            "REDMOT OUTPUT STATUS AFTER ARM:",
                            self.dev.ask("STATUS,2"),
                        )

                        print(
                            "REDMOT TABLE STATUS AFTER ARM:",
                            self.dev.ask("TABLE,STATUS,2"),
                        )


                    print(
                        f"QRF {device_name} channel {channel + 1} "
                        f"table status after ARM: "
                        f"{self.dev.ask('TABLE,STATUS,%i' % (channel + 1))}"
                    )

                    table_data = None
                    print('table armed')
                    status = self.dev.ask(
                        'TABLE,STATUS,%i' % (channel + 1)
                    )

                    print(
                        f"QRF {device_name} channel {channel + 1} "
                        f"after ARM: {status}"
                    )
                    print('table armed')
                    if self.device_name == "QRF_Red" and channel == 0:
                        print("SISYPHUS CH1 TABLE STATUS AFTER ARM:", self.dev.ask("TABLE,STATUS,1"))
                        print("SISYPHUS CH1 OUTPUT STATUS AFTER ARM:", self.dev.ask("STATUS,1"))
                    # self.dev.cmd('TABLE,START,%i' % (channel+1))
                    # print('table started')
                    table_data = None


                elif static_data is not None: # Added by Andre
                    print(f"Ch {channel} in static mode: {static_data[-1]['freq']} MHz, {static_data[-1]['amp']} dBm")
                
                    # self.dev.cmd(f'MODE,{channel+1},NSB') 
                    # init() already sets the blue imaging channel to NSB.
                    # Avoid resetting its mode before every shot.
                    # Both AM channels already remain in NSB mode.
                    if not (self.device_name in ("QRF_Blue", "QRF_Red") and channel == 2):
                        self.dev.cmd(f'MODE,{channel+1},NSB')
                    self.dev.cmd(f"FREQ,{channel+1},{1e-3*static_data[-1]['freq']}") ##### BUG  TODO: FIX removing 1e-3 ask Andre #################
                    # self.dev.cmd(f"POW,{channel+1},{1e-2*static_data[-1]['amp']}")   ##### BUG  TODO: FIX removing 1e-2 ask Andre #################
                    power = 1e-2 * static_data[-1]['amp']

                    if self.device_name == "QRF_Blue" and channel == 2:
                        power = 15.0

                    self.dev.cmd(f"POW,{channel+1},{power}")
                    self.dev.cmd(f"PID, SETPOINT, {channel + 1}, {static_data[-1]['pid_setpoint']/1000}")

                
                    parameter = self.ModParameter[channel]

                    if self.ModStatus[channel]:
                        self.dev.cmd('MOD, %i, %s, ON' % (channel + 1, parameter))
                        print(f"Modulation of channel {channel} is ON")
                        if self.PIDstatus[channel]:
                            self.dev.cmd('PID,ENABLE,%i, %s' % (channel+1, parameter))
                    else:
                        print(f"Modulation of channel {channel} is OFF")

                    ask=self.dev.ask(f'PID,STATUS,{channel+1}')
                    print(f'PID of channel {channel} is {str(ask)}')

                    self.dev.cmd('ON,%i,ALL' % (channel+1))
        # Restore AM after all buffered-mode configuration.

        # Ready for the shot, not the timestamp of the actual FPGA start.
        self._set_qrf_phase('buffered_ready')
        return self.final_values

    def abort_transition_to_buffered(self):
        return self.transition_to_manual(True)

    def abort_buffered(self):
        # TODO: untested
        return self.transition_to_manual(True)
    def transition_to_manual(self, abort=False):
        
        # Warn if Image 1 occurred but no automatic
        # frequency change was confirmed.
        if (
            self.device_name == "QRF_Blue"
            and getattr(self, "_second_freq_mhz", None) is not None
            and not getattr(self, "_second_freq_done", False)
            and not abort
        ):
            self.logger.error(
                "AUTO_BLUE_FREQ MISSING for shot=%s: "
                "Images 2/3 may have used Image-1 frequency!",
                getattr(self, "_active_shot_name", "unknown")
            )

        self._set_qrf_phase(
            'aborting' if abort else 'returning_to_manual'
        )
        print('Transition to manual')

        if self.device_name == "QRF_Red" and self.dev is not None:
            # End-of-shot recovery: CH1 Sisyphus and CH2 Red MOT return to
            # normal (NSB) mode so front-panel and BLACS manual controls work.
            # Only stop a table that is actually armed/running/waiting.
            for physical_ch in (1, 2):
                mode = self.dev.ask(f"MODE,{physical_ch}").strip().upper()
                if mode == "TSB":
                    table_status = self.dev.ask(
                        f"TABLE,STATUS,{physical_ch}"
                    ).strip().upper()
                    if table_status not in ("EMPTY", "READY"):
                        self.dev.cmd(f"TABLE,STOP,{physical_ch}")
                    self.dev.cmd(f"TABLE,CLEAR,{physical_ch}")
                    self.dev.cmd(f"MODE,{physical_ch},NSB")
                elif mode != "NSB":
                    self.dev.cmd(f"MODE,{physical_ch},NSB")
                actual_mode = self.dev.ask(f"MODE,{physical_ch}").strip().upper()
                if actual_mode != "NSB":
                    raise RuntimeError(
                        f"QRF_Red CH{physical_ch}: expected NSB after shot, got {actual_mode}"
                    )
                print(f"QRF_Red CH{physical_ch} AFTER SHOT MODE: {actual_mode}")

            # MODE -> NSB disables the RF signal. Reenable it AFTER switching
            # each channel to NSB so CH1 and CH2 have green channel LEDs.
            # WARNING: RF (and potentially laser light) remains on between shots.
            self.dev.cmd("ON,1,SIG")
            self.dev.cmd("ON,2,SIG")
            for physical_ch in (1, 2):
                status = int(self.dev.ask(f"STATUS,{physical_ch}"))
                print(f"QRF_Red CH{physical_ch} AFTER SHOT STATUS: {status}")
                if status != 3:
                    self.logger.warning(
                        "QRF_Red CH%d expected green LED (STATUS=3), got %d",
                        physical_ch, status,
                    )
            if abort:
                self.restore_imaging_am(2)
            self._set_qrf_phase('manual')
            return True

        if self.dev is not None:

            for channel in range(MAX_NUM_CHANNELS):

                # QRF_Red physical CH4 is not used for Sisyphus anymore.
                # Its normal mode must not receive TABLE,STOP,4.
                if self.device_name == "QRF_Red" and channel == 3:
                    mode = self.dev.ask("MODE,4").strip().upper()
                    if mode != "TSB":
                        print("QRF_Red CH4 already in normal mode; skipping TABLE,STOP")
                        continue

                # Leave physical channel 3 unchanged on both QRFs
                # after a successfully completed shot.
                if (
                    self.device_name in ("QRF_Blue", "QRF_Red")
                    and channel == 2
                    and not abort
                ):
                    continue

                try:

                    if self.device_name == "QRF_Red" and channel == 0:
                        print("SISYPHUS CH1 TABLE STATUS BEFORE CLEANUP:", self.dev.ask("TABLE,STATUS,1"))
                        print("SISYPHUS CH1 OUTPUT STATUS BEFORE CLEANUP:", self.dev.ask("STATUS,1"))

                    # =========================================================
                    # RED MOT DIAGNOSTIC BEFORE CLEANUP
                    # Python channel 1 = physical QRF channel 2
                    # =========================================================
                    if (
                        self.device_name == "QRF_Red"
                        and channel == 1
                    ):

                        try:
                            print(
                                "======= REDMOT END OF SHOT ======="
                            )

                            print(
                                "REDMOT BEFORE CLEANUP:",
                                self.dev.ask(
                                    "TABLE,STATUS,2"
                                ),
                            )

                        except Exception as error:
                            print(
                                "REDMOT BEFORE CLEANUP ERROR:",
                                repr(error),
                            )


                    # =========================================================
                    # STOP TABLE
                    # =========================================================
                    self.dev.cmd(
                        f'TABLE,STOP,{channel+1}'
                    )


                    if (
                        self.device_name == "QRF_Red"
                        and channel == 1
                    ):

                        try:
                            print(
                                "REDMOT AFTER STOP:",
                                self.dev.ask(
                                    "TABLE,STATUS,2"
                                ),
                            )

                        except Exception as error:
                            print(
                                "REDMOT AFTER STOP ERROR:",
                                repr(error),
                            )


                    # =========================================================
                    # CLEAR TABLE
                    # =========================================================
                    self.dev.cmd(
                        f'TABLE,CLEAR,{channel+1}'
                    )


                    if (
                        self.device_name == "QRF_Red"
                        and channel == 1
                    ):

                        try:
                            print(
                                "REDMOT AFTER CLEAR:",
                                self.dev.ask(
                                    "TABLE,STATUS,2"
                                ),
                            )

                        except Exception as error:
                            print(
                                "REDMOT AFTER CLEAR ERROR:",
                                repr(error),
                            )


                    # =========================================================
                    # RETURN TO NORMAL MODE AFTER STOP + CLEAR.
                    # This includes QRF_Red CH2 (RedMOT); leaving CH2 in TSB
                    # prevents normal-mode power/frequency adjustments.
                    # =========================================================
                    self.dev.cmd(f'MODE,{channel+1},NSB')


                    # Keep RF signal enabled.
                    self.dev.cmd(
                        f'ON,{channel+1},SIG'
                    )


                    if (
                        self.device_name == "QRF_Red"
                        and channel == 1
                    ):

                        print("REDMOT MODE AFTER CLEANUP:", self.dev.ask("MODE,2"))

                        print(
                            "REDMOT OUTPUT STATUS AFTER CLEANUP:",
                            self.dev.ask(
                                "STATUS,2"
                            ),
                        )

                        print(
                            "=================================="
                        )


                except Exception as error:

                    print(
                        f"transition_to_manual cleanup error "
                        f"on {self.device_name} "
                        f"channel {channel}: {repr(error)}"
                    )

                    # Recover a table-mode channel before normal-mode updates.
                    current_mode = self.dev.ask(f"MODE,{channel+1}").strip().upper()
                    if current_mode == "TSB":
                        self.dev.cmd(f'TABLE,CLEAR,{channel+1}')
                    if current_mode != "NSB":
                        self.dev.cmd(f'MODE,{channel+1},NSB')
                    self.dev.cmd(f'ON,{channel+1},SIG')


            # Abort recovery resets channel 3,
            # so restore its AM configuration.
            # Successful shots leave it untouched.
            if abort:

                self.restore_imaging_am(2)


        # Keep Blue Imaging RF running between shots.
        if self.device_name == "QRF_Blue" and self.dev is not None:
            self.restore_imaging_am(2)
            self.dev.cmd("ON,3,ALL")

            print(
                "Blue Imaging QRF: RF signal and amplifier ON between shots"
            )

        # After the buffered shot CH1 should be editable in NSB mode
        # and the Sisyphus light should remain off between shots.
        if self.device_name == "QRF_Red" and self.dev is not None:
            mode = self.dev.ask("MODE,1").strip().upper()
            if mode == "TSB":
                self.dev.cmd("TABLE,STOP,1")
                self.dev.cmd("TABLE,CLEAR,1")
                self.dev.cmd("MODE,1,NSB")
            self.dev.cmd("OFF,1,SIG")
            print("SISYPHUS CH1 AFTER SHOT MODE:", self.dev.ask("MODE,1"))
            print("SISYPHUS CH1 AFTER SHOT STATUS:", self.dev.ask("STATUS,1"))

        self._set_qrf_phase('manual')

        return True

    def shutdown(self):
        self._set_qrf_phase('shutdown')
        # Andi: execute only when we are connected
        if self.dev is not None:
            # turn both channels off
            for i in range(MAX_NUM_CHANNELS):
                self.dev.cmd('off,%d,all' % (i + 1))
            self.dev.close()

    def onSignal(self, channel, state):
        # Andi: switch RF signal on/off. returns True if ok, False on error.
        cmd = 'ON' if state else 'OFF'
        info = "'%s' channel %i: RF signal %s" % (self.device_name, channel, cmd)
        if self.dev is not None:
            self.dev.cmd('%s,%i,SIG' % (cmd, channel + 1))
            print(info)
            return True
        print(info + ' failed!')
        return False

    def onAmp(self, channel, state):
        # Andi: switch RF amplifier on/off. returns True if ok, False on error.
        cmd = 'ON' if state else 'OFF'
        info = "'%s' channel %i: RF amplifier %s" % (self.device_name, channel, cmd)
        if self.dev is not None:
            self.dev.cmd('%s,%i,POW' % (cmd, channel + 1))
            print(info)
            return True
        print(info + ' failed!')
        return False

    def onBoth(self, channel, state):
        # Andi: switch RF signal & amplifier on/off. returns True if ok, False on error.
        cmd = 'ON' if state else 'OFF'
        info = "'%s' channel %i: RF signal & amplifier %s" % (self.device_name, channel, cmd)
        if self.dev is not None:
            self.dev.cmd('%s,%i,ALL' % (cmd, channel + 1))
            print(info)
            return True
        print(info + ' failed!')
        return False

    def onMod(self, channel, state):
        # Andre: switch Modulation mode ENABLEd or DISABLEd. returns True if ok, False on error.
        cmd = 'ENABLE' if state else 'DISABLE'
        mod_cmd='ON' if state else 'OFF'
        parameter = self.ModParameter[channel]

    
        if self.dev is not None:
            if state:
                info = "'%s' channel %i: %s modulation is %sD" % (self.device_name, channel, parameter, cmd)
                self.dev.cmd('MOD, %i, %s, ON' % (channel + 1, parameter))
                self.dev.cmd('MAPMOD, %i, %s' % (channel + 1, channel + 1))
            else:
                for para in ['AMPL', 'FREQ', 'PHAS']:
                    self.dev.cmd('MOD, %i, %s, OFF' % (channel + 1, para))
                info = "'%s' channel %i: every modulation is %sD" % (self.device_name, channel, cmd)
            self.ModStatus[channel]=state
            print(info)
            return True
        print(info + ' failed!')
        return False

    def onPID(self, channel, state):
        # Andre: switch PID mode ENABLEd or DISABLEd. returns True if ok, False on error.
        cmd = 'ENABLE' if state else 'DISABLE'
        mod_cmd='ON' if state else 'OFF'
        parameter = self.ModParameter[int(channel)] 
        info = "'%s' channel %i: %s PID is %sD" % (self.device_name, channel, parameter, cmd)
        if self.dev is not None:
            print(info)
            if state:
                self.dev.cmd('MOD, %i, %s, %s' % (channel + 1, parameter, mod_cmd))
                self.dev.cmd('MAPMOD, %i, %s' % (channel + 1, channel + 1))
                self.dev.cmd('PID, %s ,%i, AMPL' % (cmd, channel + 1))
            else:
                self.dev.cmd('PID, %s ,%i, AMPL' % (cmd, channel + 1))
                self.dev.cmd('MOD, %i, AMPL, %s' % (channel + 1, mod_cmd))
            self.PIDstatus[channel]=state
        
            return True
        print(info + ' failed!')
        return False
   
    def setPID(self, channel, setting, value):
        # Andre: set PID GAIN P proportional, I integral, D derivative. returns True if ok, False on error.
        info = "'%s' channel %i: PID's %s is set to %.1f %s" % (self.device_name, channel, setting, value, '%')
        if self.dev is not None:
            self.dev.cmd('PID, GAIN, %i, %s, %f' % (channel + 1, setting, value/100))
            print(info)
            return True
        print(info + ' failed!')
        return False

    def update_parameter(self, channel, parameter):
        # Andre: switch Modulation mode

        info = "'%s' channel %i: %s modulation" % (self.device_name, channel, parameter)
        if self.dev is not None:
            self.dev.cmd('MOD, %i, %s' % (channel + 1, parameter))
            print(info)
            return True
        print(info + ' failed!')
        return False        
    
    def setMod(self, channel, parameter):
        self.ModParameter[int(channel)] = parameter
        print(f"Modulation parameter for channel {channel} updated: {parameter}")
        self.update_parameter(channel, parameter)
    
    def setpointPID(self, channel, value): #value must be [-1,+1] V
        # Andre: PID setpoint: applies a DC offset to anable locking at non-zero setpoint voltage. returns True if ok, False on error.
        info = "'%s' channel %i: PID's setpoint at %.1f mV" % (self.device_name, channel, value)
        if self.dev is not None:
            self.dev.cmd('PID, SETPOINT, %i, %f' % (channel + 1, value/1000))
            print(info)
            return True
        print(info + ' failed!')
        return False
       
    def invertPID(self, channel, state):
        # Andre: inverts the controller action. returns True if ok, False on error.
        cmd = 'ON' if state else 'OFF'
        info = "'%s' channel %i: PID is inverted to %s" % (self.device_name, channel, cmd)
        if self.dev is not None:
            print(info)
            self.dev.cmd('P, INVERT, %i' % (channel + 1))
            return True
        print(info + ' failed!')
        return False   

    def errorPID(self, channel):
        # Andre: returns the value of the error signal fed into the PID control loop, for diagnostic purposes
        result = self.dev.ask('PID, ERROR, %i' % (channel + 1))
        value = float(result[0:4])*1000
        print(f'error signal at: {value}') 
        return value
 
    def statusPID(self, channel):
        # Andre: report the current status of the PID controller and whether saturation occured
        return self.dev.cmd('PID, STATUS, %i' % (channel + 1)) 

    def pregainMod(self, channel, value):
        # Andre: set Mod preGAIN. It returns True if ok, False on error.
        parameter = self.ModParameter[int(channel)] 
        info = "'%s' channel %i: Modulation %s PreGAIN is set to %i  %s" % (self.device_name, channel, parameter, value, '%')
        if self.dev is not None:
            self.dev.cmd('GAIN, %i, %s, %f' % (channel + 1, parameter, value)) 
            print(info)
            return True
        print(info + ' failed!')
        return False

    def pregainPID(self, channel, value):
        # Andre: set PID preGAIN. It returns True if ok, False on error.
        mod_type=self.ModParameter[int(channel)] 
        info = "'%s' channel %i: PID's %s PreGAIN is set to %i  %s" % (self.device_name, channel, mod_type, value, '%')
        if self.dev is not None:
            self.dev.cmd('PID, GAIN, %i, %s, %f' % (channel + 1, mod_type, value)) 
            print(info)
            return True
        print(info + ' failed!')
        return False

    def print_main(self, string):
        print(string)     
    def restore_imaging_am(self, channel):
        """Restore external AM for the imaging and tweezer channels."""

        if self.dev is None or channel != 2:
            return

        if self.device_name not in ("QRF_Blue", "QRF_Red"):
            return

        rf_channel = channel + 1  # Python index 2 = physical channel 3

        # Use the external PID.
        # Disable the QRF's internal PID only if it is enabled.
        pid_status = self.dev.ask(
            f"PID,STATUS,{rf_channel}"
        ).strip().upper()

        if pid_status.startswith("ENABLED"):
            self.dev.cmd(f"PID,DISABLE,{rf_channel}")

        # Disable other modulation types.
        self.dev.cmd(f"MOD,{rf_channel},FREQ,OFF")
        self.dev.cmd(f"MOD,{rf_channel},PHAS,OFF")

        # Use modulation input 3 for RF channel 3 on this QRF.
        self.dev.cmd(f"MAPMOD,{rf_channel},{rf_channel}")

        # Imaging-specific power and gain.
        if self.device_name == "QRF_Blue":
            self.dev.cmd(f"POW,{rf_channel},15")
            self.dev.cmd(f"GAIN,{rf_channel},AMPL,40")

        # Enable AM and the RF output.
        self.dev.cmd(f"MOD,{rf_channel},AMPL,ON")
        self.dev.cmd(f"ON,{rf_channel},ALL")

        self.ModParameter[channel] = "AMPL"
        self.ModStatus[channel] = True
        self.PIDstatus[channel] = False

@runviewer_parser
class RunviewerClass(object):
    def __init__(self, path, device):
        self.path = path
        self.name = device.name
        self.device = device

    def get_traces(self, add_trace, clock=None):
        if clock is None:
            # we're the master pseudoclock, software triggered. So we don't have to worry about trigger delays, etc
            raise Exception('No clock passed to %s. The XRF021 must be clocked by another device.'%self.name)

        times, clock_value = clock[0], clock[1]

        clock_indices = np.where((clock_value[1:]-clock_value[:-1])==1)[0]+1
        # If initial clock value is 1, then this counts as a rising edge (clock should be 0 before experiment)
        # but this is not picked up by the above code. So we insert it!
        if clock_value[0] == 1:
            clock_indices = np.insert(clock_indices, 0, 0)
        clock_ticks = times[clock_indices]

        # get the data out of the H5 file
        data = {}
        with h5py.File(self.path, 'r') as f:
            if 'TABLE_DATA' in f['devices/%s'%self.name]:
                table_data = f['devices/%s/TABLE_DATA'%self.name][:]
                for i in range(MAX_NUM_CHANNELS):
                    for sub_chnl in ['freq', 'amp', 'phase','pid_setpoint']:
                        data['channel %d_%s'%(i,sub_chnl)] = table_data['%s%d'%(sub_chnl,i)][:]

            if 'STATIC_DATA' in f['devices/%s'%self.name]:
                static_data = f['devices/%s/STATIC_DATA'%self.name][:]
                for i in range(2,4):
                    for sub_chnl in ['freq', 'amp', 'phase','pid_setpoint']:
                        data['channel %d_%s'%(i,sub_chnl)] = np.empty((len(clock_ticks),))
                        data['channel %d_%s'%(i,sub_chnl)].fill(static_data['%s%d'%(sub_chnl,i)][0])


        for channel, channel_data in data.items():
            data[channel] = (clock_ticks, channel_data)

        for channel_name, channel in self.device.child_list.items():
            for subchnl_name, subchnl in channel.child_list.items():
                connection = '%s_%s'%(channel.parent_port, subchnl.parent_port)
                if connection in data:
                    add_trace(subchnl.name, data[connection], self.name, connection)

        return {}

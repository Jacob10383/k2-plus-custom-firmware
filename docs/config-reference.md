# Custom Config Reference

This lists the configuration sections and options added by this firmware.
Standard Klipper and Cartographer configuration remains in their own
documentation. Values shown are the shipped K2 Plus baseline or the source
default when the shipped config leaves an option unset. Where the K2 Pro ships
a different value, the comment ends with it.

## Changing settings

Make every printer config change in `overrides.cfg`. It loads last, so anything set
there wins over the shipped files, and `bootstrap --update configs` keeps it
while replacing the other shipped `.cfg` files. Add the section header and
only the options you change:

```ini
[box]
box_count: 2

[extended_zone_transform]
safe_x_max: 225.0
```

`overrides.cfg` also holds the `START_PRINT` defaults:

```ini
[gcode_macro _START_PRINT_VARS]
variable_heat_soak: 0                 # Heat soak before each print, minutes; the time Orca and Fluidd offer
variable_offset_ASA: 0                # Z offset for ASA prints, mm
variable_offset_DEFAULT: 0.00         # Z offset for other materials, mm
variable_prtouch_scrub: 0             # 1 scrubs the nozzle on the plate tab before probing
gcode:
```

Add `variable_offset_<MATERIAL>` for other materials, using the material name
the slicer sends.

## Print Options

Options Orca and Fluidd show when you start a print.

| Option | What it does |
| --- | --- |
| `soak`: Heat soak | Waits this long after the bed reaches temperature, up to 240 minutes. Offered at `heat_soak` from `_START_PRINT_VARS`. |
| `keep_heated`: Keep bed and chamber heated | Keeps the bed and chamber at their print temperatures after a print finishes, is cancelled or stops on an error, then turns them off after the chosen time. Off unless switched on; 30 minutes offered. Setting either heater to another temperature, or off, stops keeping it. |

To change an option, add a `[print_option <id>]` section to `overrides.cfg`
with only what differs:

```ini
[print_option keep_heated]
default: 60                 # Time offered, minutes
```

A section with a new id adds an option. Macros read its value for the print
from `printer.print_control.active.<id>`.

```ini
[print_option <id>]
enabled: True               # False removes the option
label:                      # Name shown when starting a print; required for a new option
section:                    # Heading the option is grouped under
hint:                       # Help text
type:                       # minutes or switch; required for a new option
default:                    # Value offered; switch: False, minutes: min
min: 0                      # minutes only; 1 when optional
max: 240                    # minutes only
step: 5                     # minutes only
optional: False             # minutes only; adds a switch that is off unless turned on
value_label:                # minutes only; shown next to the time once switched on
requires:                   # Printer object the option needs; hidden without it
```

## Line Purge

Settings for `LINE_PURGE` (see [Start G-code](setup.md#start-g-code)).

```ini
[line_purge]
purge_height: 0.6           # Nozzle Z while purging, mm
purge_margin: 35            # Gap between the objects and the purge line, mm
purge_amount: 25            # Line length and filament purged, mm
flow_rate: 12               # Purge speed; the line moves at flow_rate / 5 mm/s
tip_distance: 0             # Filament pushed before the line starts, mm
retract_length: 0.5         # Retract after the line, pushed back on the first printed move, mm
retract_speed: 35           # Retract and push-back speed, mm/s
```

## Serial RS-485 Bus

Shared serial bus used by CFS/box, motor control, and belt tension modules.

```ini
[serial_485 serial485]
serial: /dev/ttyS5          # RS-485 serial device
baud: 230400                # Bus speed
default_timeout: 1.0        # Normal command response timeout, seconds
read_timeout: 0.05          # Low-level serial read timeout, seconds
connect_settle: 0.05        # Delay after opening the serial device, seconds
write_timeout: 1.0          # Low-level serial write timeout, seconds
read_chunk: 4096            # Max bytes read at once
max_queued_frames: 64       # Max received frames buffered before dropping old ones
```

## CFS Box

Main CFS subsystem: address assignment, load/unload and tool changes, runout,
slot metadata, RFID, cutter motion, and nozzle cleaning. Wastebin, wiper and
cutter positions are printer coordinates: skew correction and G-code offsets
don't move them.

```ini
[box]
box_count: 4                # Discovery target, 1-4; lower values shorten startup
state_path: /mnt/UDISK/printer_data/filament_box.json # Persistent box data
purge_speed: 20             # Purge volumetric flow rate, mm3/s
hotend_feed_speed: 20       # Feed volumetric flow rate, mm3/s
hotend_feed_length: 63      # Printhead gears to hotend, mm
print_prime_speed: 10       # Print-start prime flow rate, mm3/s
print_prime_length: 20      # Print-start prime filament, mm
fallback_purge_length: 100  # Purge when no slicer matrix is available, mm
default_temp: 220           # Fallback nozzle temp when print data is unavailable
retract_length: 30          # Retract before cutting, mm
retract_velocity: 3000.0    # Retraction/snap/cut-assist feedrate, mm/min
external_feed_velocity: 600.0 # External/manual feedrate, mm/min
toolchange_z_hop: 2.0       # Z clearance for toolchange travel, mm
wastebin_pos_x: 133.0       # Wastebin X coordinate; K2 Pro: 124.0
wastebin_pos_y: 378.0       # Wastebin Y coordinate; also the scraper row and pad back edge; K2 Pro: 329.0
wastebin_approach_x: 160.0  # Staging X before climbing to the wastebin row; must be right of the flap
wastebin_approach_y: 350.0  # Staging Y before climbing to the wastebin row; must be in front of the flap; K2 Pro: 300.0
filament_retry_moves: Y350, X300, Y50, X50 # Moves before retrying a stalled load or blocked unload; K2 Pro: Y300, X250, Y50, X50
travel_velocity: 18000.0    # XY service-move feedrate, mm/min
z_velocity: 600.0           # Z service-move feedrate, mm/min
pre_cut_pos_x: 10.0         # X position used before/after the cut stroke
# cut_pos_x: <unset>        # Cutter X position; normally saved by calibration
cut_pos_y: 200.0            # Y position used for the cut sequence
cut_velocity: 30000.0       # Cut move feedrate, mm/min
cut_accel: 6000.0           # Toolhead accel for cutter strokes, mm/s2
pre_cut_cal_pos_x: -5.0     # Starting X position for cut-position calibration
check_cut_pos_x_max: -5.5   # Highest accepted X hit during cutter check/calibration; K2 Pro: -6.5
check_cut_pos_x_min: -9.5   # Lowest accepted X hit during cutter check/calibration; K2 Pro: -10
cut_sensor: normal          # Cutter sensor: normal, inverted (reversed polarity), or disabled (cut once, assume it worked)
clean_pad_left_x: 154.0     # Silicone pad left X edge; K2 Pro: 153
clean_pad_right_x: 166.0    # Silicone pad right X edge; K2 Pro: 163
clean_pad_front_y: 367.0    # Silicone pad front Y edge; K2 Pro: 320
clean_pad_passes: 1         # Complete silicone scrub passes
clean_velocity: 9000.0      # Flap strike, scraper, and pad feedrate, mm/min
snap_fan_speed: 1.0         # Part-fan speed during flush-clean-snap, 0-1
snap_fan_dwell_ms: 3000     # Part-fan dwell before snap retract, ms
clog_detection: True        # Pause when the extruder feeds but the CFS stops refilling
clog_extruder_length: 80    # Extruder feed with no CFS refill before pausing, mm; minimum 30
```

## External RFID Reader

```ini
[external_rfid_reader]
beep_enabled: true          # Enable the scan-success buzzer
```

## Spoolman Location

Writes each linked spool's CFS slot to its Spoolman location. Not enabled in
the shipped config; add it to `overrides.cfg`. Needs Spoolman connected in
Moonraker (see [Spoolman](cfs.md#spoolman)).

```ini
[spoolman_location]
location: Box {box} Slot {slot} # Location while the spool is in a slot
update_removed: True        # Change the location when the spool leaves the CFS
removed_location:           # Location after it leaves; empty clears it
```

## PR Touch

K2 load-cell probe and multi-sample Z-home settings.

```ini
[prtouch]
z_offset: 0                 # Probe offset
register_as_probe: True     # False keeps PRTouch as an alternate prtouch: chip
speed: 5                    # Probe speed, mm/s
lift_speed: 40              # Probe lift speed, mm/s; K2 Pro: 10
samples: 1                  # Standard probe samples
sample_retract_dist: 2.0    # Retract between samples, mm
samples_result: median      # Sample aggregation
samples_tolerance: 0.02     # Allowed sample spread, mm
samples_tolerance_retries: 3
no_trigger_retries: 1       # Retry attempts after a clean no-trigger probe
no_trigger_retry_max_distance: 10.0 # Maximum probe move length eligible for no-trigger retry, mm
home_xy: 175, 175           # XY point used by PRTOUCH_HOME; K2 Pro: 150, 150
home_samples: 3
home_max_samples: 10
home_max_noisy: 3
home_sample_range: 0.010    # Maximum accepted home spread, mm
home_travel_speed: 200      # XY travel speed, mm/s
home_z_hop: 2               # Lift between home samples, mm
thermal_expansion: 0.00083  # Nozzle/stack growth, mm/°C
scrub_x_start: 173          # Rear-tab wipe start X; K2 Pro: 145
scrub_x_end: 223            # Rear-tab wipe end X; K2 Pro: 195
scrub_y_min: 353            # Random wipe Y range, minimum; K2 Pro: 304.5
scrub_y_max: 356            # Random wipe Y range, maximum; K2 Pro: 307.5
scrub_detect_hold_ratio: 2.5
scrub_detect_deflection: 0.035
scrub_tab_depth: 0.15
scrub_no_tab_depth: 0.05
scrub_speed: 10
step_swap_pin: !PC7         # Stepper-MCU synchronization pin
pres_swap_pin: nozzle_mcu:PA15 # Nozzle-MCU pressure synchronization pin
pres_cfg_regs: 60           # CS1237 configuration byte
pres_acq_tkms: 0.78125      # Pressure acquisition interval, ms
pres_tri_hold: 4000, 10000, 500
pres_tri_fter: 5.0, 1.0, 0.8
pres_ded_tkms: 128
pres_idle_swap_state: 1
pres_release_timeout: 0.250 # Release acknowledgement timeout, seconds
pres_ack_timeout: 0.250     # Pressure acknowledgement timeout, seconds
pres_rearm_delay: 0.010     # Delay before rearming pressure detection, seconds
pres_cs0_pin: nozzle_mcu:PB13, nozzle_mcu:PB14
# pres_cs1_pin … pres_cs7_pin: additional pressure-sensor channels, unset by default
```

## Motor Control

Host-side motor controller for startup, pin setup, stall handling, firmware
parameter overrides, calibration, and motor fault reporting.

```ini
[motor_control]
motor_axes: x, y, z, z1     # Motion axes that have these motors; must include x and y; K2 Pro: x, y
cut_pos_offset: 0.4         # Added to measured cutter hit when saving cut_pos_x
mcu_temperature_sensors: x, y, z, z1, e # Motors shown as motor_<axis>_MCU temperature sensors; none disables; K2 Pro: x, y, e
suppressed_calibration_axes: none # Motors with no startup "not calibrated" warning; set by MOTOR_SUPPRESS_CALIBRATION_WARNING

x_param_stall_pos_err_rad: 0.007
y_param_stall_pos_err_rad: 0.007
x_protection_param_prt_track_err_time: 0.1
y_protection_param_prt_track_err_time: 0.1
z_protection_param_prt_track_err_time: 0.1   # Not on the K2 Pro
z1_protection_param_prt_track_err_time: 0.1  # Not on the K2 Pro
e_protection_param_prt_track_err_time: 0.1
```

Motor firmware overrides use `{axis}_{parameter}`, where axis is `e` or one
listed in `motor_axes` (`x`, `y`, `z`, `z1`; `x`, `y` on the K2 Pro). If an
override is omitted, the motor board's stored value is used. Every axis
accepts these parameter names:

??? abstract "Motor firmware parameter names"

    ```text
    controller_cur_filter_param_en
    controller_cur_filter_param_fc
    controller_cur_loop_pid_fal_param_a
    controller_cur_loop_pid_fal_param_en
    controller_cur_loop_pid_fal_param_zoom
    controller_cur_loop_pid_param_kc
    controller_cur_loop_pid_param_ki
    controller_cur_loop_pid_param_kp
    controller_fwc_param_I_max
    controller_fwc_param_en
    controller_fwc_param_wm_base
    controller_leso_param_b0k
    controller_leso_param_wd
    controller_leso_param_wp
    controller_leso_param_ws
    controller_leso_param_z3k
    controller_param_en_feedforward_idiq
    controller_param_en_feedforward_uduq
    controller_pos_loop_pid_param_kp
    controller_spd_loop_pid_fal_param_a
    controller_spd_loop_pid_fal_param_en
    controller_spd_loop_pid_fal_param_zoom
    controller_spd_loop_pid_param_kc
    controller_spd_loop_pid_param_ki
    controller_spd_loop_pid_param_kp
    motor_param_Ke
    motor_param_L
    motor_param_R
    param_elec_offset
    param_elec_offset_err_deg
    param_encoder_calibtate_official_ud_cal_set
    param_motion_dir
    param_phase_order_invert
    param_stall_cur_A
    param_stall_mode
    param_stall_pos_err_rad
    param_ud_cal_set
    protection_param_mcu_temp_max
    protection_param_power_voltage_min
    protection_param_protect_en
    protection_param_prt_continuous_clear_time_s
    protection_param_prt_continuous_cur_A
    protection_param_prt_continuous_time_s
    protection_param_prt_over_speed_rad_s
    protection_param_prt_over_speed_time_s
    protection_param_prt_peak_cur_A
    protection_param_prt_track_err_time
    protection_param_prt_track_max_err
    step_controller_param_subdivision
    zazen_param_zazen_en
    zazen_param_zazen_gain_cur_ki
    zazen_param_zazen_gain_cur_kp
    zazen_param_zazen_gain_spd_ki
    zazen_param_zazen_gain_spd_kp
    zazen_param_zazen_trigger_time_s
    ```

## Z Align

Lowers the bed onto its bottom switches before Z homing. The K2 Plus has two
Z motors, each with its own switch, and levels them against each other; the
K2 Pro has one Z motor and one switch.

```ini
[z_align]
endstop_pin_z: PA15, PA8   # Bottom switch pins, one per Z motor; K2 Pro: PA15
zd_up: 0                   # Direction level that moves Z away from the switches; K2 Pro: 1
zes_untrig: 1              # Logic level reported by an untriggered switch
quick_speed: 30            # Fast drop onto the switches, mm/s; K2 Pro: 6.2
slow_speed: 10             # Slow settle onto the switches, mm/s; K2 Pro: 6.2
rising_dist: 5             # Lift between the fast and slow passes, mm
filter_cnt: 10             # Consecutive switch samples required for a trigger
retries: 5                 # Alignment attempts before homing fails
retry_tolerance: 10        # Allowed mismatch between the two Z motors, in step-pin toggles; K2 Plus only
rise_distance: 340         # Rise after alignment, mm; K2 Pro: 290
rise_speed: 50             # Rise speed, mm/s; K2 Pro: 10
temp_rise_max_z_accel: 200 # Accel cap for that rise, mm/s2
safe_dist: 40              # Furthest one side drops after the other side's switch triggers, mm; K2 Pro: 25
timeout: 30                # Seconds allowed for one alignment attempt; K2 Pro: 60
zmax: 350                  # Z at the bottom switch, the printer's nominal height; K2 Pro: 300
```

After Z homes, the bottom switch is measured and Klipper's Z limit moves to
it, plus the travel `[stepper_z] position_max` allows past `zmax` (at most
2.5 mm; shipped `position_max` is 352.5, K2 Pro 302.5).

## Belt Tension Modules

Controls the X/Y automatic belt tensioner modules over the shared RS-485 bus.

```ini
[belt_mdl x]
target_tension: 140
tension_tolerance: 0.02
calibration_low_tension: 140
calibration_high_tension: 160
tighten_direction: 1
control_gain: 1.0
max_adjust_step: 12
max_adjustments: 200
settle_rounds: 2
settle_distance: 50        # compact symmetric sweep around (175,175)
settle_speed: 60
settle_margin: 5.0
relax_time: 0.25
move_seconds_per_unit: 0.007
post_move_settle: 0.15
adc_samples: 3
adc_sample_interval: 0.12
serial_timeout: 1.0

[belt_mdl y]
target_tension: 140
tension_tolerance: 0.02
calibration_low_tension: 140
calibration_high_tension: 160
tighten_direction: 1
control_gain: 1.0
max_adjust_step: 12
max_adjustments: 200
settle_rounds: 2
settle_distance: 50        # compact symmetric sweep around (175,175)
settle_speed: 60
settle_margin: 5.0
relax_time: 0.25
move_seconds_per_unit: 0.007
post_move_settle: 0.15
adc_samples: 3
adc_sample_interval: 0.12
serial_timeout: 1.0
```

## Extended Zone Transform

Routes moves safely into the K2 extended Y area before bed-mesh compensation.

```ini
[extended_zone_transform]
standard_y_max: 352.0      # Normal Y envelope; K2 Pro: 302.0
extended_y_max: 380.0      # Extended Y envelope; K2 Pro: 331.0
safe_x_min: 132.0          # Minimum X allowed while entering extended Y; K2 Pro: 123.0
safe_x_max: 230.0          # Maximum X allowed while entering extended Y; K2 Pro: 210.0
```

## Power-Loss Recovery

Maintains durable print checkpoints for manual recovery after a power loss.

```ini
[power_loss_recovery]
state_path: /mnt/UDISK/printer_data/power_loss_recovery # A/B journal directory
candidate_interval: 0.5     # Minimum seconds between in-memory candidates
checkpoint_interval: 10.0   # Minimum seconds between durable submissions
recovery_lift: 5.0          # Clearance above the printed part while recovering, mm; at least [z_align] rising_dist + 2 is used
recovery_travel_speed: 100.0 # XY recovery travel, mm/s
recovery_z_speed: 15        # Z recovery move speed, mm/s; K2 Pro: 10
nozzle_standby: 140.0       # Nozzle target during reference recovery
```

A print can be recovered only while the part plus that clearance reaches no
higher than the measured bottom switch. `maximum_recovery_z` from older configs is
ignored.

## Chamber Heater Circulation Fan

Runs the chamber circulation fan when the chamber heater is applying power, with
separate preheat and printing speeds.

```ini
[chamber_heater_circulation_fan chamber_heater_fan]
pin: !PB14                 # Fan output pin
enable_pin: PB2            # Fan enable pin
heater: chamber_heater     # Heater to watch
fluidd_alias: heater_fan chamber_heater_fan # Optional UI alias object
preheat_speed: 1.0         # Fan speed while heating before print starts, 0-1
printing_speed: 0.30       # Fan speed while printing, 0-1
```

## Fan Feedback

Monitors fan tach feedback and warns, pauses, or shuts down after confirmed fan
stall.

```ini
[fan_feedback]
fan_objects: heater_fan chamber_heater_fan, heater_fan heatbreak_fan, fan # Fans to monitor
shutdown_fans: heater_fan chamber_heater_fan # Fans that shut down the printer on confirmed stall
pause_fans: heater_fan heatbreak_fan, fan # Fans that pause the print on confirmed stall; warn when idle
warn_fans:               # Fans that only warn on stall
fan_names: chamber heater fan, heatbreak fan, part cooling fan # Display names, in fan_objects order
poll_interval: 1.0       # Tach poll interval, seconds
confirm_seconds: 20.0    # Stall duration before action, seconds
repeat_warn_seconds: 1800.0 # Repeat warning interval, seconds
```

## Temperature Fan Manual Floor

Adds a manual speed floor to an existing `temperature_fan` while keeping the
temperature fan as the owner of the physical pin.

```ini
[temperature_fan_manual_floor chamber_exhaust_fans]
temperature_fan: chamber_exhaust_fans # Wrapped temperature_fan object
status_key: manual_speed              # Extra status key exposed for manual speed
min_update_delta: 0.05                # Ignore smaller speed changes during delay
```

## LED Idle Manager

Keeps LEDs on during printing or after user activity, then turns them off after
an idle timeout.

```ini
[led_idle_manager]
pin: LED                  # Output pin object controlled by SET_PIN
timeout: 300              # Idle timeout before LEDs turn off, seconds
on_value: 1.0             # LED-on value, 0-1
off_value: 0.0            # LED-off value, 0-1
ignore_commands: M105,STATUS,GET_POSITION,M114,QUERY_ENDSTOPS # Commands ignored as activity
```

## PTC Power Limiter

Caps chamber-heater PWM against bed-heater load so the combined load stays under
the configured budget.

```ini
[ptc_power_limiter]
bed: heater_bed           # Bed heater object to read load from
chamber: heater_generic chamber_heater # Chamber heater object to limit
enabled: True             # Enable power limiting
bed_full_load: 1.0        # Load used when bed PWM is 100%
chamber_full_load: 0.35   # Load used when chamber PWM is 100%
max_combined_load: 1.1    # Total normalized load allowed
minimum_useful_chamber_power: 0.20 # Smaller chamber cap is rounded to zero
debug: False              # Log limiter decisions
```

## Force Stop Homing

Adds the UI/webhook path that can abort active homing or a drip move.

```ini
[force_stop_homing]
# config options: none
```

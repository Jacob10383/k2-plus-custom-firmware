# Command Reference

Commands added or overridden by this firmware are listed here. Standard
Klipper and Cartographer commands remain in their own documentation.

## Printing

| Command | Behavior |
| --- | --- |
| `PRINT_OPTIONS [<ID>=<value> ...]` | Sets [print options](config-reference.md#print-options) for the print started right after it, such as `SOAK=30 KEEP_HEATED=60`. Orca and Fluidd send it when you start a print. With no options, clears them. |
| `HEAT_SOAK [MINUTES=0]` | Waits `MINUTES`, at most 240, for the printer to heat soak. During a print, a heat soak chosen when it started replaces `MINUTES`. Fluidd can change or skip a running soak. |
| `PRINT_HEATERS_OFF [KEEP=0\|1]` | Turns off all heaters. `KEEP=1` leaves the bed and chamber on when **Keep bed and chamber heated** was chosen for the print, and turns them off after the chosen time. |
| `LINE_PURGE` | Draws a purge line next to the objects being printed, using the [line_purge](config-reference.md#line-purge) settings. Without labelled objects it purges at the front-left corner; turn on **Label objects** in the slicer. |

## Maintenance macros

| Command | Behavior |
| --- | --- |
| `LUBRICATE_RAILS [ITERATIONS=1] [SPEED=500]` | Homes and runs the full rail-lubrication motion pattern. |
| `BELT_TENSION [AXES=XY]` | Automatically tensions X, Y, or both to 140. |
| `BEDPID` | Calibrates the bed PID at 100°C and saves the result. |
| `NOZZLE_PID` | Calibrates the nozzle PID at 230°C and saves the result. |

## CFS and tool changes

| Command | Behavior |
| --- | --- |
| `T<n> [FLUSH=1]` | Changes to zero-based slot `<n>`. During a print, `<n>` is the file's tool number and changes to the slot chosen for it. `FLUSH=0` skips the purge. |
| `BOX_GO_TO_WASTEBIN` | Parks the printhead at the waste bin. |
| `NOZZLE_CLEAN [RETURN=0\|1]` | Runs the configured nozzle-cleaning sequence. `RETURN=1` moves back to where it started. |
| `BOX_LOAD [SLOT=0]` | Loads a physical zero-based CFS slot without the full tool-change policy. |
| `BOX_UNLOAD [MANUAL=0\|1]` | Fully unloads the active filament. `MANUAL=1` skips heating and cutting. On filament left over from a spool that ran out, it instead releases the filament for you to pull out by hand. |
| `BOX_CUT [FORCE=0\|1]` | Runs the cutter directly. |
| `BOX_PURGE [LENGTH=100]` | Purges up to 500 mm of the loaded filament at the waste bin. Works while idle or paused. |
| `BOX_BUFFER_RETRACT` | Runs the CFS buffer retract phase. |
| `BOX_DEBUG [RAW=0\|1]` | Prints complete Box, topology, slot, sensor, and RFID diagnostics. |

## RFID and slot metadata

| Command | Behavior |
| --- | --- |
| `RFID_READER_READ` | Reads the most recent record from the external RFID reader. |
| `_BOX_RFID_MAP_SET CODE= MATERIAL= BRAND= NAME= [TARGET_TEMP=]` | Saves an unknown-tag mapping. |
| `_BOX_RFID_MAP_DELETE CODE=` | Deletes an RFID mapping. |

## Probe commands

| Command | Behavior |
| --- | --- |
| `PROBE_STATUS` | Shows Cartographer status, mount preset, active probes, the print Z probe, and effective Y/mesh geometry. |
| `LIST_PROBES` | Lists the probes and shows which is the default. |
| `SET_PRINT_Z PROBE=load_cell\|cartographer_touch` | Chooses which probe sets the final print Z offset. |
| `Z_OFFSET_APPLY_PROBE` | Applies the current Z offset to the [print Z probe](calibration.md#cartographer). Fluidd's Save Z offset button uses this command. Run `SAVE_CONFIG` to keep the change. |
| `PRTOUCH_HOME [TRAVEL_SPEED=] [Z_HOP=] [PRINT_TEMP=]` | Runs a multi-sample PRTouch Z home; optional print temperature applies thermal compensation. |
| `PRTOUCH_SCAN_CALIBRATE [MODEL=default]` | Uses PRTouch to establish nozzle Z=0 for the Cartographer scan model. |
| `AXIS_TWIST_COMPENSATION_CALIBRATE PROBE=cartographer REFERENCE_PROBE=prtouch\|cartographer_touch` | Calibrates axis twist for Cartographer scans against PRTouch or Cartographer touch. Run `SAVE_CONFIG`, then regenerate the bed mesh. Replaces `PRTOUCH_AXIS_TWIST_COMPENSATION`. |
| `PRTOUCH_SCRUB` | Homes if needed, detects the rear tab, and wipes the nozzle across it. |

`PRTOUCH_HOME` and `PRTOUCH_SCAN_CALIBRATE` also accept `SAMPLES=`,
`MAX_SAMPLES=`, `MAX_NOISY=`, `SAMPLE_RANGE=`, `PROBE_SPEED=`, `LIFT_SPEED=`
and `SAMPLE_RETRACT_DIST=` to override the `[prtouch]` sampling settings for
one run.

## Motor control

| Command | Behavior |
| --- | --- |
| `CALIBRATE_CUT_POS` | Homes XY if needed, measures the cutter hit, and saves `cut_pos_x`. Unload the filament first. |
| `MOTOR_CALIBRATE AXIS=XYZZ1 [DETAIL=raw]` | Calibrates one or more kinematic motors after a positioning confirmation pass. |
| `MOTOR_CALIBRATE AXIS=E STAGE=encoder\|offset\|1\|2 [DETAIL=raw]` | Runs the selected extruder calibration stage. |
| `MOTOR_STATUS [VERBOSE=1]` | Reports motor startup, fault, calibration, and runtime state. |
| `MOTOR_CLEAR_ERROR` | Queries and attempts to clear active motor faults and warnings. |
| `MOTOR_QUERY_FAULTS` | Queries live fault, warning, and status codes for every motor. |
| `MOTOR_CFG_OVERRIDE_STATUS [AXIS=XYZZ1E] [DETAIL=raw]` | Compares active config overrides with current board values. |
| `MOTOR_RETRY_STARTUP` | Re-runs motor-control startup. |
| `MOTOR_SUPPRESS_CALIBRATION_WARNING AXIS=<axes> [ENABLE=0\|1]` | Stops the startup "not calibrated" warning for those motors, or brings it back with `ENABLE=0`. Saves to `[motor_control]`. |
| `MOTOR_CONTROL AXIS=<axis> [OP=query\|disable]` | Debug command: reports whether one motor's drive is on, or switches it off with `OP=disable`. Klipper still treats a switched-off motor as on and its axis as homed: run `M84`, then home, before moving it. |
| `MOTOR_READ_PARAM PARAM=<config-key>` | Reads a motor parameter's runtime and flash values. |
| `MOTOR_FLASH_PARAM PARAM=<config-key> [VALUE=] [COMMIT=1]` | Reads or changes a motor parameter; `COMMIT=1` writes motor-board flash. |

On the K2 Pro, `AXIS` takes only X, Y and E: its Z motor is not one of these
motors, so `MOTOR_CALIBRATE` takes `AXIS=XY`.

## Belt tension modules

Normal belt maintenance should use `BELT_TENSION`. These commands operate the
individual tension modules directly.

| Command | Behavior |
| --- | --- |
| `BELT_TENSION_STATUS [AXIS=X\|Y]` | Reports live position, ADC, calibration, and tension state. |
| `BELT_TENSION_SET AXIS=X\|Y [TENSION=]` | Settles and adjusts one belt to a target tension. |
| `BELT_TENSION_CALIBRATE AXIS=X\|Y POINT=LOW\|HIGH` | Captures the two strain-gauge calibration points. |
| `BELT_TENSION_MOVE_TO AXIS=X\|Y POSITION=` | Moves a tensioner to a raw stored position. |
| `BELT_TENSION_MOVE_BY AXIS=X\|Y DISTANCE= [UPDATE_POSITION=0\|1]` | Performs a raw relative tensioner move. |
| `BELT_TENSION_ZERO AXIS=X\|Y` | Overwrites the module's stored position with zero. |

## Power-loss recovery

| Command | Behavior |
| --- | --- |
| `PLR_STATUS` | Reports checkpoint and recovery state. |
| `PLR_RECOVER CONFIRM=1` | Validates and resumes the saved print checkpoint. |
| `PLR_DISCARD` | Deletes the saved recovery checkpoint. |

## Hardware and runtime utilities

| Command | Behavior |
| --- | --- |
| `SERIAL_STATUS` | Reports shared RS-485 transport counters and errors. |
| `FAN_FEEDBACK_STATUS` | Reports live fan tachometer feedback. |
| `SET_LED_IDLE_MANAGER [TIMEOUT=<seconds>] [ENABLE=0\|1]` | Sets how long the LEDs stay on when idle, or turns the idle timer on or off. Saved across restarts. |
| `LED_IDLE_MANAGER_ON` | Enables LED idle control for this session. |
| `LED_IDLE_MANAGER_OFF` | Disables LED idle control for this session. |
| `LED_IDLE_MANAGER_STATUS` | Reports LED idle-manager state. |
| `EXTENDED_ZONE_TRANSFORM_STATUS` | Reports rear-zone transform and Y-envelope state. |

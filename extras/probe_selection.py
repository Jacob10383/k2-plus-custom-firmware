# Copyright (C) 2026  36573259+Jacob10383@users.noreply.github.com
# This file may be distributed under the terms of the GNU GPLv3 license.
"""Selects the probe that sets the print Z."""

import os
import re
from dataclasses import replace

MOUNT_INCLUDE = re.compile(r'^\[include[ \t]+mounts/([^\]/]+)\.cfg[ \t]*\]', re.M)
PROBE_LABELS = {
    'prtouch': 'load cell',
    'load_cell_probe': 'load cell',
    'cartographer': 'Cartographer',
    'cartographer_touch': 'Cartographer Touch',
}


TOUCH = 'cartographer_touch'


def set_in_files(config, section, option):
    """True when the option comes from the config files, not SAVE_CONFIG."""
    saved = config.get_printer().lookup_object('configfile').autosave
    return (config.fileconfig.has_option(section, option)
            and not saved.fileconfig.has_option(section, option))


class ProbeSelection:
    def __init__(self, config):
        self.printer = config.get_printer()
        nozzle = 'load_cell_probe' if config.has_section('load_cell_probe') else 'prtouch'
        self.nozzle = nozzle
        self.locked = set_in_files(config, 'probe_selection', 'print_z')
        # overrides.cfg can still hold Cartographer settings while it is off.
        self.has_carto = config.getsection('cartographer').get('mcu', None, note_valid=False) is not None
        self.print_z = config.getchoice(
            'print_z', {'prtouch': nozzle, 'load_cell_probe': nozzle, TOUCH: TOUCH}, nozzle)
        if not self.has_carto:
            self.print_z = nozzle
        if (nozzle == 'load_cell_probe'
                and config.getsection('prtouch').get('probe', nozzle) != nozzle):
            raise config.error("[prtouch] probe must be load_cell_probe with [probe_selection]")
        self.mount = None
        geom = []
        if self.has_carto:
            cfg_file = self.printer.get_start_args().get('config_file')
            if cfg_file:
                try:
                    with open(os.path.join(os.path.dirname(cfg_file), 'cartographer.cfg'), encoding='utf-8') as f:
                        mounts = MOUNT_INCLUDE.findall(f.read())
                    if len(mounts) == 1:
                        self.mount = mounts[0]
                except OSError:
                    pass
            y_off = config.getsection('cartographer').getfloat('y_offset', None, note_valid=False)
            if y_off is not None:
                geom.append(f"y_offset={y_off:g}")
        if config.has_section('stepper_y'):
            y_end = config.getsection('stepper_y').getfloat('position_endstop', None, note_valid=False)
            if y_end is not None:
                geom.append(f"y_endstop={y_end:g}")
        if config.has_section('bed_mesh'):
            grid = config.getsection('bed_mesh')
            lo = grid.getfloatlist('mesh_min', None, count=2, note_valid=False)
            hi = grid.getfloatlist('mesh_max', None, count=2, note_valid=False)
            if lo and hi:
                geom.append(f"mesh={lo[0]:g},{lo[1]:g}..{hi[0]:g},{hi[1]:g}")
        self.has_z_tilt = config.has_section('z_tilt')
        self.geometry = ", ".join(geom)
        self.printer.register_event_handler('klippy:connect', self._connect)

    def _connect(self):
        gcode = self.printer.lookup_object('gcode')
        gcode.register_command(
            'PROBE_STATUS', self.cmd_PROBE_STATUS, desc=self.cmd_PROBE_STATUS_help)
        gcode.register_command(
            'SET_PRINT_Z', self.cmd_SET_PRINT_Z, desc=self.cmd_SET_PRINT_Z_help)
        if self.has_carto:
            gcode.register_mux_command(
                'Z_OFFSET_APPLY_PROBE', 'PROBE', TOUCH,
                self._apply_touch_offset)
        gcode.set_mux_default('Z_OFFSET_APPLY_PROBE', 'PROBE', self.print_z)

    def get_status(self, eventtime):
        return {'print_z': self.print_z, 'cartographer': self.has_carto, 'mount': self.mount,
                'touch_calibrated': self.touch_calibrated()}

    def touch_calibrated(self):
        # A config error can leave the Cartographer unloaded.
        carto = self.printer.lookup_object('cartographer', None)
        return self.has_carto and carto is not None and carto.touch_mode.has_model()

    cmd_SET_PRINT_Z_help = "Choose what sets the print Z: PROBE=load_cell or PROBE=cartographer_touch"

    def cmd_SET_PRINT_Z(self, gcmd):
        choice = gcmd.get('PROBE').lower()
        if choice not in ('load_cell', TOUCH):
            raise gcmd.error("PROBE must be load_cell or cartographer_touch")
        stats = self.printer.lookup_object('print_stats', None)
        if stats is not None and stats.state in ('printing', 'paused'):
            raise gcmd.error("Print Z can't change during a print")
        if choice == TOUCH and not self.has_carto:
            raise gcmd.error("No Cartographer is enabled")
        if self.locked:
            raise gcmd.error("print_z is set in overrides.cfg. Remove it there to change it here")
        configfile = self.printer.lookup_object('configfile')
        print_z = TOUCH if choice == TOUCH else self.nozzle
        # The load cell is the default, so only Touch is saved. SAVE_CONFIG
        # skips an empty block though, which would leave Touch in the file.
        configfile.remove_section('probe_selection')
        if print_z == TOUCH or not configfile.autosave.fileconfig.sections():
            configfile.set('probe_selection', 'print_z', print_z)
        gcmd.run_script('SAVE_CONFIG RESTART=0')
        self.print_z = print_z
        self.printer.lookup_object('gcode').set_mux_default(
            'Z_OFFSET_APPLY_PROBE', 'PROBE', self.print_z)
        # A live offset was tuned against the other probe.
        gcmd.run_script('SET_GCODE_OFFSET Z=0')
        gcmd.respond_info(f"Print Z: {PROBE_LABELS[self.print_z]}")

    cmd_PROBE_STATUS_help = "Report active probes, Cartographer mount, and mesh bounds"

    def cmd_PROBE_STATUS(self, gcmd):
        if self.has_carto:
            scanner = self.printer.lookup_object('cartographer')
            state = 'connected' if scanner.mcu.get_mcu_version() is not None else 'disconnected'
            lines = [f"Cartographer: enabled ({state})"]
            if self.mount:
                lines.append(f"Mount: {self.mount}")
        else:
            lines = ["Cartographer: disabled"]
        default = self.printer.lookup_object('probe_list').get_default_probe()
        active = default.probe_name if default is not None else 'none'
        label = "Homing / mesh / Z-tilt" if self.has_z_tilt else "Homing / mesh"
        lines.append(f"{label}: {PROBE_LABELS.get(active, active)}")
        lines.append(f"Print Z / Save Z offset: {PROBE_LABELS.get(self.print_z, self.print_z)}")
        if self.geometry:
            lines.append(f"Geometry: {self.geometry}")
        gcmd.respond_info("\n".join(lines))

    def _apply_touch_offset(self, gcmd):
        # The plugin's standard handler chooses the last mode that homed.
        # A later G28 Z must never redirect a Touch correction to Scan.
        scanner = self.printer.lookup_object('cartographer')
        offset = self.printer.lookup_object('gcode_move').get_status()['homing_origin'].z
        if not offset:
            gcmd.respond_info("Nothing to do: Z Offset is 0")
            return
        try:
            if scanner.mcu.get_mcu_version() is None:
                raise gcmd.error("Cartographer MCU is disconnected")
            model = scanner.touch_mode.get_model()
            new_offset = model.z_offset - offset
            if new_offset > 0.:
                gcmd.respond_info("Cartographer Touch offset limited to 0")
                new_offset = 0.
            scanner.config.save_touch_model(
                replace(model.config, z_offset=new_offset))
        except (RuntimeError, AttributeError, TypeError) as exc:
            raise gcmd.error("Cannot save Cartographer Touch offset: %s" % exc)
        gcmd.respond_info(
            "Cartographer Touch model %s: z_offset: %.3f\n"
            "Run SAVE_CONFIG to save the offset and restart." % (model.name, new_offset))


def load_config(config):
    return ProbeSelection(config)

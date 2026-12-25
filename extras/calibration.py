# Copyright (C) 2026  36573259+Jacob10383@users.noreply.github.com
# This file may be distributed under the terms of the GNU GPLv3 license.
"""Runs the cutter, probe, and input shaper calibrations."""

import logging

from .probe_selection import TOUCH, set_in_files

# In running order: the cutter wants a cold, empty nozzle, and the shaper needs
# Z homed, which takes a calibrated probe.
STEPS = ("cutter", "probe", "shaper")
PROBE_TRIES = 3
# As START_PRINT: soft enough to wipe clean, and Touch refuses above 150C.
PROBE_TEMP = 140.
SHIPPED_SHAPER = ("mzv", 50.)
RUN_COMMAND = "_CALIBRATION_RUN"


class Calibration:
    def __init__(self, config):
        self.printer = config.get_printer()
        self.reactor = self.printer.get_reactor()
        self.gcode = self.printer.lookup_object("gcode")
        # Steps whose result is set by hand; SAVE_CONFIG can't replace those.
        self.locked = []
        if set_in_files(config, "box", "cut_pos_x"):
            self.locked.append("cutter")
        shaper = config.getsection("input_shaper")
        for axis in "xy":
            values = (
                shaper.get("shaper_type_" + axis, "mzv", note_valid=False),
                shaper.getfloat("shaper_freq_" + axis, 50., note_valid=False))
            if (set_in_files(config, "input_shaper", "shaper_freq_" + axis)
                    and values != SHIPPED_SHAPER):
                self.locked.append("shaper")
                break
        self.state = "idle"
        self.step = self.message = self.error = ""
        self.steps = []
        self.finished = []
        self.cancel = [False]
        # Endpoints, because a G-code stop would wait for the run to finish.
        webhooks = self.printer.lookup_object("webhooks")
        webhooks.register_endpoint("calibration/start", self._handle_start)
        webhooks.register_endpoint("calibration/stop", self._handle_stop)
        self.gcode.register_command(RUN_COMMAND, self._run_steps)

    def _calibrated(self):
        done = {}
        box = self.printer.lookup_object("box", None)
        if box is not None:
            done["cutter"] = box.cut_x is not None
        # After a config error the objects behind these may not have loaded.
        selection = self.printer.lookup_object("probe_selection", None)
        carto = self.printer.lookup_object("cartographer", None)
        if selection is not None and selection.has_carto and carto is not None:
            done["probe"] = carto.scan_mode.has_model() and (
                selection.print_z != TOUCH or selection.touch_calibrated())
        saved = self.printer.lookup_object("configfile").autosave.fileconfig
        done["shaper"] = "shaper" in self.locked or all(
            saved.has_option("input_shaper", "shaper_freq_" + axis)
            for axis in "xy")
        return done

    def get_status(self, eventtime):
        return {
            "state": self.state,
            "step": self.step,
            "message": self.message,
            "error": self.error,
            "steps": self.steps,
            "finished": self.finished,
            "calibrated": self._calibrated(),
            "locked": self.locked,
        }

    def _handle_start(self, web_request):
        """steps: any of STEPS. The probe step includes Touch while it sets
        the print Z."""
        wanted = web_request.get("steps")
        available = self._calibrated()
        if (not isinstance(wanted, list) or not wanted
                or any(step not in available for step in wanted)):
            raise web_request.error("Unknown calibration")
        if self.state in ("running", "stopping"):
            raise web_request.error("Calibration is already running")
        stats = self.printer.lookup_object("print_stats", None)
        if stats is not None and stats.state in ("printing", "paused"):
            raise web_request.error("Finish or cancel the print first")
        if self.gcode.get_mutex().test():
            raise web_request.error("The printer is busy. Try again in a moment")
        for step in wanted:
            if step in self.locked:
                raise web_request.error(
                    "The %s values are set in overrides.cfg. Remove them there "
                    "to calibrate here" % (
                        "cutter" if step == "cutter" else "input shaper",))
        if ("cutter" in wanted and self.printer.lookup_object(
                "box").get_filament_sensor_state()[0]):
            raise web_request.error("Unload the filament first")
        self.steps = [step for step in STEPS if step in wanted]
        self.finished = []
        self.cancel = [False]
        self.step = self.steps[0]
        self.message = self.error = ""
        self.state = "running"
        self.reactor.register_callback(self._run)

    def _handle_stop(self, web_request):
        self.stop()

    def stop(self):
        if self.state != "running":
            return
        self.state = "stopping"
        self.message = "Stopping"
        self.cancel[0] = True
        self.reactor.register_callback(self._stop_homing)

    def _stop_homing(self, eventtime):
        # A homing or probing move only ends early when it is aborted, and the
        # stop can land between two of them.
        homing = self.printer.lookup_object("homing")
        while self.state == "stopping":
            if (homing.has_active_homing_session()
                    or homing.active_hmove is not None):
                homing.request_homing_abort("Calibration stopped")
            eventtime = self.reactor.pause(eventtime + .1)

    def _run(self, eventtime):
        try:
            self.gcode.run_script(RUN_COMMAND, cancel_flag=self.cancel)
        except Exception as err:
            logging.exception("calibration: run failed")
            self.state = "failed"
            self.error = str(err)

    def _run_steps(self, gcmd):
        if self.state != "running":
            raise gcmd.error("Start the calibration from Fluidd")
        try:
            for step in self.steps:
                self.step = step
                getattr(self, "_run_" + step)(gcmd)
                self.finished = self.finished + [step]
                self._check_stop(gcmd)
            self.state = "done"
            self.step = ""
        except self.printer.command_error as err:
            # A run stopped while its last step ended has nothing left to do.
            if self.finished == self.steps:
                self.state = "done"
            elif self.cancel[0]:
                self.state = "stopped"
            else:
                self.state = "failed"
                self.error = str(err)
        finally:
            self.message = ""
            homing = self.printer.lookup_object("homing")
            if homing.is_homing_session_aborted():
                homing.end_homing_session()

    def _check_stop(self, gcmd):
        if self.cancel[0]:
            raise gcmd.error("Calibration stopped")

    def _say(self, message):
        if not self.cancel[0]:
            self.message = message

    def _run_cutter(self, gcmd):
        self._say("Calibrating the cutter")
        gcmd.run_script("CALIBRATE_CUT_POS")

    def _run_probe(self, gcmd):
        selection = self.printer.lookup_object("probe_selection")
        try:
            self._heat_nozzle(gcmd)
            self._retry(gcmd, "Calibrating Cartographer scan", self._scan)
            if selection.print_z == TOUCH:
                self._retry(
                    gcmd, "Calibrating Cartographer Touch", self._touch)
        finally:
            gcmd.run_script("M104 S0")

    def _heat_nozzle(self, gcmd):
        heater = self.printer.lookup_object("heaters").lookup_heater("extruder")
        self._say("Heating the nozzle")
        gcmd.run_script("M104 S%d" % (PROBE_TEMP,))

        def waiting(eventtime):
            self._check_stop(gcmd)
            return abs(heater.get_temp(eventtime)[0] - PROBE_TEMP) > 2.

        # Also ends on a shutdown, which would otherwise leave RESTART waiting
        # for the G-code lock this run holds.
        gcmd.wait_while(waiting, interval=.5)

    def _retry(self, gcmd, message, func):
        for attempt in range(PROBE_TRIES):
            self._check_stop(gcmd)
            self._say(message if not attempt else "%s, try %d of %d" % (
                message, attempt + 1, PROBE_TRIES))
            try:
                return func(gcmd, attempt)
            except self.printer.command_error:
                if self.cancel[0] or attempt == PROBE_TRIES - 1:
                    raise

    def _scan(self, gcmd, attempt):
        # Homes every axis that isn't and wipes the nozzle; a retry starts
        # from nothing.
        if attempt:
            self.printer.lookup_object(
                "toolhead").get_kinematics().clear_homing_state("xyz")
        gcmd.run_script("PRTOUCH_SCAN_CALIBRATE")

    def _touch(self, gcmd, attempt):
        touch = self.printer.lookup_object("cartographer").touch_mode
        before = touch.get_model() if touch.has_model() else None
        if attempt:
            gcmd.run_script("G28\nNOZZLE_CLEAN")
        gcmd.run_script(
            "CARTOGRAPHER_TOUCH_CALIBRATE MAX=%d" % (5000 + 2500 * attempt,))
        # It only logs a message when it finds no threshold.
        if not touch.has_model() or touch.get_model() is before:
            raise gcmd.error(
                "Cartographer Touch could not find a reliable threshold")
        gcmd.run_script("SAVE_CONFIG RESTART=0")

    def _run_shaper(self, gcmd):
        self._say("Homing")
        gcmd.run_script("HOME_IF_NEEDED")
        for axis in "XY":
            self._check_stop(gcmd)
            self._say("Testing %s" % (axis,))
            gcmd.run_script("SHAPER_CALIBRATE AXIS=" + axis)
        gcmd.run_script("SAVE_CONFIG RESTART=0")


def load_config(config):
    return Calibration(config)

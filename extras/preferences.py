# Copyright (C) 2026  36573259+Jacob10383@users.noreply.github.com
# This file may be distributed under the terms of the GNU GPLv3 license.
"""Settings saved outside printer.cfg."""

import json
import logging
import os

PATH = "/mnt/UDISK/printer_data/preferences.json"


class Preferences:
    def __init__(self, config):
        self.printer = config.get_printer()
        self.path = PATH
        self.data = self._load()

    def _load(self):
        # A bad file must not stop Klipper.
        try:
            with open(self.path, encoding="utf-8") as stream:
                data = json.load(stream)
        except FileNotFoundError:
            return {}
        except (OSError, ValueError):
            logging.exception("preferences: unable to read %s", self.path)
            return {}
        if not isinstance(data, dict):
            logging.warning("preferences: %s is not a JSON object", self.path)
            return {}
        return data

    def get(self, section):
        values = self.data.get(section)
        return dict(values) if isinstance(values, dict) else {}

    def update(self, section, **values):
        data = {**self.data, section: {**self.get(section), **values}}
        temporary = self.path + ".tmp"
        try:
            with open(temporary, "w", encoding="utf-8") as stream:
                json.dump(data, stream, indent=2, sort_keys=True)
                stream.write("\n")
            os.replace(temporary, self.path)
        except OSError as exc:
            raise self.printer.command_error(
                "Unable to save the setting: %s" % (exc,))
        self.data = data


def load_config(config):
    return Preferences(config)

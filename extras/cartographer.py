# Copyright (C) 2026  36573259+Jacob10383@users.noreply.github.com
# This file may be distributed under the terms of the GNU GPLv3 license.
"""Loads the Cartographer plugin. With the Cartographer turned off, settings
left in overrides.cfg are ignored instead of stopping Kalico."""


def _enabled(config):
    return config.getsection('cartographer').get(
        'mcu', None, note_valid=False) is not None


def _ignore(config):
    for option in config.get_prefix_options(''):
        config.get(option)


def load_config(config):
    if not _enabled(config):
        return _ignore(config)
    from cartographer.extra import load_config as load_plugin
    return load_plugin(config)


def load_config_prefix(config):
    if not _enabled(config):
        _ignore(config)

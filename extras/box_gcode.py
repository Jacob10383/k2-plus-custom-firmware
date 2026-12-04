# Copyright (C) 2026  36573259+Jacob10383@users.noreply.github.com
# This file may be distributed under the terms of the GNU GPLv3 license.
"""Read Orca's tool usage, filament, temperatures, purges and retracts."""

import math
import os
import re


def read_metadata(path):
    limit = 1024 * 1024
    with open(path, "rb") as stream:
        offset = max(0, os.fstat(stream.fileno()).st_size - limit)
        stream.seek(offset)
        footer = stream.read(limit)
    if offset:
        # Ignore a partial line at the beginning of the read.
        footer = footer.partition(b"\n")[2]
    fields = dict(re.findall(
        r"^;[ \t]*(filament used \[mm\]|filament_colour|filament_type|filament_settings_id|"
        r"flush_volumes_matrix|nozzle_temperature|nozzle_temperature_initial_layer|"
        r"retract_length_toolchange|retraction_length|filament_retract_length_toolchange|"
        r"filament_retraction_length|single_extruder_multi_material|"
        r"use_firmware_retraction|enable_prime_tower|wipe_tower_type)"
        r"[ \t]*=[ \t]*([^\r\n]*)", footer.decode("utf-8", errors="replace"), re.M))

    def numbers(key):
        try:
            values = [float(value) for value in fields.get(key, "").split(",")]
        except ValueError:
            return None
        return values if all(math.isfinite(value) and value >= 0 for value in values) else None

    profiles = {key: [value.strip().strip('"') for value in fields.get(key, "").split(";")]
                for key in ("filament_colour", "filament_type", "filament_settings_id")}

    def profile(key, tool):
        values = profiles[key]
        return values[tool] if tool < len(values) else ""

    lengths = numbers("filament used [mm]") or []
    if len(lengths) > 256:
        lengths = []
    tools = [{"tool": tool,
              "color": profile("filament_colour", tool),
              "material": profile("filament_type", tool),
              "name": profile("filament_settings_id", tool)}
             for tool, length in enumerate(lengths) if length > 0]
    volumes = numbers("flush_volumes_matrix") or []
    size = math.isqrt(len(volumes))
    matrix = ([volumes[i * size:(i + 1) * size] for i in range(size)]
              if size and size * size == len(volumes) else None)
    return {"tools": tools, "matrix": matrix,
            "temp_print": numbers("nozzle_temperature"),
            "temp_initial_layer": numbers("nozzle_temperature_initial_layer"),
            "toolchange_retract": _toolchange_retracts(fields, numbers, len(lengths))}


def _toolchange_retracts(fields, numbers, tools):
    """Per tool, what Orca retracts before a T; None when unknown."""
    flag = lambda key: fields.get(key, "").strip()
    if (flag("single_extruder_multi_material") != "1"
            or flag("use_firmware_retraction") != "0"):
        # Other printers, other slicers, or G10/G11 lengths from Klipper.
        return None
    toolchange = numbers("retract_length_toolchange")
    normal = numbers("retraction_length")
    if not toolchange or not normal:
        return None

    def per_tool(key, default, count):
        values = []
        for value in fields.get(key, "").split(","):
            try:
                number = float(value)
            except ValueError:
                number = default  # "nil": the printer's value
            values.append(number if math.isfinite(number) and number >= 0
                          else default)
        return (values + [default] * count)[:count]

    # Orca leaves out an override that is nil for every filament.
    count = max([tools] + [len(fields.get(key, "").split(",")) for key in (
        "filament_retract_length_toolchange", "filament_retraction_length")])
    tool_toolchange = per_tool(
        "filament_retract_length_toolchange", toolchange[0], count)
    tool_normal = per_tool("filament_retraction_length", normal[0], count)
    # Only a type1 tower skips the normal retract.
    if flag("enable_prime_tower") == "1" and flag("wipe_tower_type") == "type1":
        return tool_toolchange
    return [max(pair) for pair in zip(tool_toolchange, tool_normal)]

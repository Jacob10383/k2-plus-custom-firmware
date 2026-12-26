# Copyright (C) 2026  36573259+Jacob10383@users.noreply.github.com
# This file may be distributed under the terms of the GNU GPLv3 license.
"""Typed request and response handling for the Creality CFS RS-485 protocol.

The decoders enforce firmware-backed envelopes, status sets, and payload
shapes; the driver classes expose those commands as small typed responses.
"""

import logging
import math
import struct
from contextlib import contextmanager
from dataclasses import dataclass

from extras.serial_485 import build_485_body, check_485_frame_crc


DEFAULT_TIMEOUT = 1.0
POLL_TIMEOUT = 0.1
RFID_FORCE_SLOT_TIMEOUT = 190.0
BROADCAST_ADDRESS = 0xFE
GENERAL_BROADCAST_ADDRESS = 0xFF
UNIID_LENGTH = 12

CMD_RFID_RECORDS = 0x02
CMD_RFID_REMAINING = 0x03
CMD_TRACKING = 0x04
CMD_BUFFER = 0x05
CMD_SLOT_MASK = 0x08
CMD_BOX_STATE = 0x0A
CMD_RFID_CONTROL = 0x0D
CMD_ENCODER = 0x0E
CMD_PRELOAD_HOLD = 0x0F
CMD_LOAD = 0x10
CMD_UNLOAD = 0x11
CMD_VERSION = 0x14
CMD_DRY_SET = 0x18
CMD_DRY_QUERY = 0x19

AUTO_ASSIGN = 0xA0
AUTO_DISCOVER = 0xA1
AUTO_QUERY = 0xA2
LOADER_TO_APP = 0x0B

DEVICE_TYPE_CFS = 0x01
DEVICE_TYPE_CFS2 = 0x0A
CFS_DEVICE_TYPES = frozenset((DEVICE_TYPE_CFS, DEVICE_TYPE_CFS2))
DEVICE_TYPE_NAMES = {
    DEVICE_TYPE_CFS: "cfs",
    DEVICE_TYPE_CFS2: "cfs2",
}

MODE_APP = 0
MODE_LOADER = 1

STATUS_OK = 0x00
STATUS_INVALID_PARAM = 0x01
STATUS_BAD_CRC = 0x02
STATUS_BUSY = 0x03
STATUS_STAGE0_SENSOR_TIMEOUT = 0x05
STATUS_BUFFER_FILL_TIMEOUT = 0x06 #no callers
STATUS_OTHER_SLOT_IN_HUB = 0x07
STATUS_SLOT_EMPTY = 0x08
STATUS_STAGE0_ODOMETER_TIMEOUT = 0x09
STATUS_FEED_TIMEOUT = 0x0A
STATUS_OVERTRAVEL = 0x0B
STATUS_ODOMETER_STALLED = 0x0C
STATUS_BUFFER_NOT_FULL = 0x0D
STATUS_STAGE7_NO_MOTION = 0x0E
STATUS_UNLOAD_BUFFER_TIMEOUT = 0x13
STATUS_UNLOAD_HUB_PE_TIMEOUT = 0x14
STATUS_UNLOAD_NO_FILAMENT = 0x16
STATUS_UNLOAD_INLET_CLEAR = 0x17
STATUS_UNLOAD_ALL_EMPTY = 0x18
STATUS_UNLOAD_MOTOR_BLOCKED = 0x19
STATUS_UNLOAD_ODOMETER_TIMEOUT = 0x1A
STATUS_FORCED_PRELOAD_TIMEOUT = 0x23
STATUS_SLOT_EVENT = 0x30
STATUS_RUNOUT = 0x50
STATUS_BUFFER_REFILL_STALLED = 0x51
STATUS_BUFFER_REFILL_NO_MOTION = 0x52

DRY_SIDE_LEFT = 0x01
DRY_SIDE_RIGHT = 0x02
DRY_SIDE_BOTH = 0x03

DRY_MODE_OFF = 0
DRY_MODE_DRY = 1
DRY_MODE_DEHUMIDIFY = 2
DRY_MODE_UPDATE = 3
DRY_MODE_NAMES = {
    DRY_MODE_OFF: "off",
    DRY_MODE_DRY: "dry",
    DRY_MODE_DEHUMIDIFY: "dehumidify",
}

DRY_TEMP_MIN = 30
DRY_TEMP_MAX = 85
DRY_HUMIDITY_MIN = 20
DRY_HUMIDITY_MAX = 60
DRY_TIME_MAX = 5760
DRY_DEHUMIDIFY_TIME_MIN = 10

DRY_FAULT_PTC = 0x01
DRY_FAULT_FAN = 0x02
DRY_FAULT_NTC = 0x04
DRY_FAULT_SENSOR = 0x08
DRY_FAULT_OVER_TEMP = 0x10
DRY_FAULT_TEMP_RISE = 0x20
DRY_FAULT_NAMES = (
    (DRY_FAULT_PTC, "ptc"),
    (DRY_FAULT_FAN, "fan"),
    (DRY_FAULT_NTC, "ntc"),
    (DRY_FAULT_SENSOR, "sensor"),
    (DRY_FAULT_OVER_TEMP, "over_temp"),
    (DRY_FAULT_TEMP_RISE, "temp_rise"),
)

BOX_STATE_IDLE = 0
BOX_STATE_PRELOAD = 1
BOX_STATE_PRINT = 2
BOX_STATE_RELOAD = 3
BOX_STATE_ERROR = 4
BOX_STATE_TEST = 5

WIRE_ERROR_STATUSES = frozenset((STATUS_INVALID_PARAM, STATUS_BAD_CRC))
QUERY_STATUSES = frozenset((STATUS_OK, STATUS_INVALID_PARAM, STATUS_BAD_CRC))
COMMAND_STATUSES = QUERY_STATUSES | frozenset((STATUS_BUSY,))
# CFS 2 appends 1-byte [box_state] on BUSY (0x03) replies; CFS 1 sends 0 bytes.
COMMAND_STATUS_PAYLOAD_LENGTHS = {STATUS_BUSY: (0, 1)}
LOAD_STAGE_STATUSES = {
    0: COMMAND_STATUSES | frozenset((
        STATUS_STAGE0_SENSOR_TIMEOUT, STATUS_OTHER_SLOT_IN_HUB,
        STATUS_SLOT_EMPTY, STATUS_STAGE0_ODOMETER_TIMEOUT,
        STATUS_UNLOAD_HUB_PE_TIMEOUT, STATUS_UNLOAD_INLET_CLEAR,
        STATUS_UNLOAD_MOTOR_BLOCKED, STATUS_UNLOAD_ODOMETER_TIMEOUT,
    )),
    4: COMMAND_STATUSES,
    5: QUERY_STATUSES | frozenset((
        STATUS_FEED_TIMEOUT, STATUS_OVERTRAVEL, STATUS_ODOMETER_STALLED,
    )),
    6: QUERY_STATUSES | frozenset((
        STATUS_BUFFER_NOT_FULL, STATUS_BUFFER_FILL_TIMEOUT,
    )),
    7: COMMAND_STATUSES | frozenset((STATUS_STAGE7_NO_MOTION,)),
}
LOAD_STAGE_PAYLOAD_LENGTHS = {
    0: (0, 1), 4: (0,), 5: (4,), 6: (0,), 7: (0,),
}
LOAD_STAGE_STATUS_PAYLOAD_LENGTHS = {
    0: {
        STATUS_INVALID_PARAM: (0, 1),
        STATUS_BAD_CRC: (0,),
        STATUS_BUSY: (0, 1),
    },
    4: COMMAND_STATUS_PAYLOAD_LENGTHS,
    7: COMMAND_STATUS_PAYLOAD_LENGTHS,
}
UNLOAD_PHASE_STATUSES = {
    0: COMMAND_STATUSES | frozenset((
        STATUS_UNLOAD_BUFFER_TIMEOUT, STATUS_UNLOAD_NO_FILAMENT,
        STATUS_UNLOAD_ALL_EMPTY,
    )),
    1: COMMAND_STATUSES | frozenset((
        STATUS_UNLOAD_HUB_PE_TIMEOUT, STATUS_UNLOAD_NO_FILAMENT,
        STATUS_UNLOAD_INLET_CLEAR, STATUS_UNLOAD_ALL_EMPTY,
        STATUS_UNLOAD_MOTOR_BLOCKED, STATUS_UNLOAD_ODOMETER_TIMEOUT,
    )),
}
RFID_FORCE_STATUSES = UNLOAD_PHASE_STATUSES[1]
CFS2_RFID_FORCE_STATUSES = RFID_FORCE_STATUSES | frozenset((
    STATUS_STAGE0_SENSOR_TIMEOUT, STATUS_FEED_TIMEOUT,
    STATUS_FORCED_PRELOAD_TIMEOUT,
))

RFID_SLOT_NAMES = ("A", "B", "C", "D")
RFID_FALLBACK_RECORDS = frozenset(("", "busy", "none", "unknown"))
RFID_RECORD_FIELDS = (
    ("month", 0x00, 1), ("day", 0x01, 2), ("year", 0x03, 2),
    ("supplier", 0x05, 4), ("batch", 0x09, 2), ("mat_id", 0x0B, 6),
    ("color", 0x11, 7), ("len", 0x18, 4), ("number", 0x1C, 6),
    ("reserve", 0x22, 6),
)

STATUS_NAMES = {
    STATUS_OK: "OK",
    STATUS_INVALID_PARAM: "INVALID_PARAM",
    STATUS_BAD_CRC: "BAD_CRC",
    STATUS_BUSY: "BUSY",
    STATUS_STAGE0_SENSOR_TIMEOUT: "STAGE0_SENSOR_TIMEOUT",
    STATUS_BUFFER_FILL_TIMEOUT: "BUFFER_FILL_TIMEOUT",
    STATUS_OTHER_SLOT_IN_HUB: "OTHER_SLOT_IN_HUB",
    STATUS_SLOT_EMPTY: "SLOT_EMPTY",
    STATUS_STAGE0_ODOMETER_TIMEOUT: "STAGE0_ODOMETER_TIMEOUT",
    STATUS_FEED_TIMEOUT: "FEED_TIMEOUT",
    STATUS_OVERTRAVEL: "OVERTRAVEL",
    STATUS_ODOMETER_STALLED: "ODOMETER_STALLED",
    STATUS_BUFFER_NOT_FULL: "BUFFER_NOT_FULL",
    STATUS_STAGE7_NO_MOTION: "STAGE7_NO_MOTION",
    STATUS_UNLOAD_BUFFER_TIMEOUT: "UNLOAD_BUFFER_TIMEOUT",
    STATUS_UNLOAD_HUB_PE_TIMEOUT: "UNLOAD_HUB_PE_TIMEOUT",
    STATUS_UNLOAD_NO_FILAMENT: "UNLOAD_NO_FILAMENT",
    STATUS_UNLOAD_INLET_CLEAR: "UNLOAD_INLET_CLEAR",
    STATUS_UNLOAD_ALL_EMPTY: "UNLOAD_ALL_EMPTY",
    STATUS_UNLOAD_MOTOR_BLOCKED: "UNLOAD_MOTOR_BLOCKED",
    STATUS_UNLOAD_ODOMETER_TIMEOUT: "UNLOAD_ODOMETER_TIMEOUT",
    STATUS_FORCED_PRELOAD_TIMEOUT: "FORCED_PRELOAD_TIMEOUT",
    STATUS_SLOT_EVENT: "SLOT_EVENT",
    STATUS_RUNOUT: "RUNOUT",
    STATUS_BUFFER_REFILL_STALLED: "BUFFER_REFILL_STALLED",
    STATUS_BUFFER_REFILL_NO_MOTION: "BUFFER_REFILL_NO_MOTION",
}
STATE_NAMES = {
    BOX_STATE_IDLE: "IDLE",
    BOX_STATE_PRELOAD: "PRELOAD",
    BOX_STATE_PRINT: "PRINT",
    BOX_STATE_RELOAD: "RELOAD",
    BOX_STATE_ERROR: "ERROR",
    BOX_STATE_TEST: "TEST",
}


def device_type_name(value):
    return DEVICE_TYPE_NAMES.get(value)


def dryer_mode_name(value):
    return DRY_MODE_NAMES.get(value, "unknown")


def dryer_fault_names(mask):
    if not mask:
        return ()
    return tuple(name for bit, name in DRY_FAULT_NAMES if mask & bit)


def status_name(value):
    return "NO_RESPONSE" if value is None else STATUS_NAMES.get(value, "UNKNOWN")


def state_name(value):
    return "NO_RESPONSE" if value is None else STATE_NAMES.get(value, "UNKNOWN")


# (title, message) shown to users. Identifiers stay in STATUS_NAMES. Fluidd
# shows the title above the message; the console prints only the message, so
# each message's first sentence must identify its status on its own.
STATUS_TEXT = {
    STATUS_INVALID_PARAM: (
        "Invalid command",
        "The box rejected a command from the printer. This is a firmware "
        "bug, please report it."),
    STATUS_BAD_CRC: (
        "Communication errors",
        "The box keeps receiving corrupted messages. Check its cable."),
    STATUS_BUSY: (
        "Box busy",
        "The box is still finishing another operation. Try again in a "
        "moment."),
    STATUS_STAGE0_SENSOR_TIMEOUT: (
        "Filament didn't reach the hub",
        "The box fed for 7 seconds but the hub never detected filament. "
        "Check for a tangled spool or filament caught before the hub."),
    STATUS_OTHER_SLOT_IN_HUB: (
        "Another slot is in the hub",
        "Another slot still has filament at the hub. Unload or clear it "
        "before loading this slot."),
    STATUS_SLOT_EMPTY: (
        "Slot is empty",
        "The slot doesn't detect any filament."),
    STATUS_STAGE0_ODOMETER_TIMEOUT: (
        "Filament isn't clearing the hub",
        "The filament moved less than 20 mm in 2 seconds after reaching the "
        "hub. Check for a tangled spool or grinded filament."),
    STATUS_FEED_TIMEOUT: (
        "Feed timed out",
        "The filament never reached the printhead. Check for resistance in "
        "the PTFE tube."),
    STATUS_OVERTRAVEL: (
        "Filament didn't arrive",
        "The box fed 3 m of filament without the printhead detecting it. "
        "Check for a disconnected PTFE tube."),
    STATUS_ODOMETER_STALLED: (
        "Filament stopped moving",
        "The filament stopped moving on its way to the printhead. Check for "
        "a tight bend or snag in the PTFE tube where the tip stopped."),
    STATUS_BUFFER_NOT_FULL: (
        "Buffer didn't fill",
        "The filament reached the printhead, but the buffer didn't fill "
        "within 3 seconds. Check that the buffer slides freely."),
    STATUS_UNLOAD_BUFFER_TIMEOUT: (
        "Buffer didn't release",
        "The box pulled back for 5 seconds but the buffer never emptied. "
        "Check for a stuck buffer or a jam between it and the box."),
    STATUS_UNLOAD_HUB_PE_TIMEOUT: (
        "Filament stuck in the hub",
        "The box pulled back, but the hub still detects filament. Check for "
        "a jam or a broken piece at the hub."),
    STATUS_UNLOAD_NO_FILAMENT: (
        "Nothing to unload",
        "The slot doesn't detect any filament, so it cannot be unloaded."),
    STATUS_UNLOAD_INLET_CLEAR: (
        "Slot inlet already empty",
        "The slot's sensor no longer detects filament, so the box couldn't "
        "pull it back. The filament may have broken between the slot and "
        "the hub."),
    STATUS_UNLOAD_MOTOR_BLOCKED: (
        "Box motor stalled",
        "A box motor stalled for 10 seconds while pulling filament back. "
        "Check for a jam."),
    STATUS_UNLOAD_ODOMETER_TIMEOUT: (
        "Retract timed out",
        "The box pulled back for 40 seconds but the filament never cleared "
        "the hub."),
    STATUS_FORCED_PRELOAD_TIMEOUT: (
        "RFID scan timed out",
        "The box did not finish scanning the spool in time. Try again."),
    STATUS_RUNOUT: (
        "Spool ran out",
        "The box no longer detects filament in this slot. The spool is empty "
        "or the filament snapped."),
    STATUS_BUFFER_REFILL_STALLED: (
        "Buffer isn't refilling",
        "The box keeps feeding but the buffer never fills back up. Check for "
        "a disconnected PTFE tube."),
    STATUS_BUFFER_REFILL_NO_MOTION: (
        "Buffer refill didn't move",
        "The box tried to refill the buffer but the filament barely moved. "
        "Check for a tangled spool or obstruction between box and buffer."),
}


def status_text(value):
    """(title, message). A UI shows the title as a headline with the message
    under it; the console prints only the message."""
    if value is None:
        return "No response", "The box didn't respond."
    return STATUS_TEXT.get(
        value, ("Unknown status", "The box reported an unknown status."))


# Shared buffer sensor bits: neither asserted is mid-travel; both is a fault.
BUFFER_FULL = 1
BUFFER_STATE_NAMES = {0: "middle", BUFFER_FULL: "full", 2: "empty", 3: "fault"}


def buffer_state_name(value):
    return BUFFER_STATE_NAMES.get(value)


def status_detail(value):
    """The console text for a status: its message, without the title."""
    _title, message = status_text(value)
    if value is not None and value not in STATUS_TEXT:
        # Nothing else in the line identifies a status without its own text.
        return "%s [0x%02X]" % (message, value)
    return message


def status_line(address, value, note=None):
    return "Box %d%s: %s" % (
        address, " (%s)" % note if note else "", status_detail(value))


SLOTS_PER_BOX = 4


def slot_label(slot, external_slot):
    """User-facing slot name. T numbers are reserved for tool commands."""
    if slot == external_slot:
        return "External spool"
    if isinstance(slot, int) and slot >= 0:
        return "Box %d, slot %d" % (slot // SLOTS_PER_BOX + 1, slot % SLOTS_PER_BOX + 1)
    return "unknown slot"


def format_failed(prefix, detail):
    return "%s failed: %s" % (prefix, detail)


def _klog(msg, *args, level=logging.info):
    level("box_protocol: " + msg, *args)

class ProtocolError(ValueError):
    """The peer response violates its firmware wire contract."""


@dataclass(frozen=True)
class Reply:
    address: int
    command: int
    status: int
    payload: bytes
    raw: bytes


@dataclass(frozen=True)
class ScalarReply(Reply):
    value: object


@dataclass(frozen=True)
class DryerZoneState:
    temp_c: int
    humidity_pct: int
    fault_mask: int
    exhaust_fan: bool


@dataclass(frozen=True)
class BoxDryerState:
    ac_connected: bool
    mcu_temp_c: int
    left: DryerZoneState
    right: DryerZoneState


@dataclass(frozen=True)
class DryerQueryReply(Reply):
    side_mask: object
    mode: object
    target_temp_c: object
    target_humidity_pct: object
    minutes: object


@dataclass(frozen=True)
class BoxStateReply(Reply):
    temp_c: object
    humidity_pct: object
    box_state: object
    downstream_mask: object
    slot_events: object
    dryer: object = None


@dataclass(frozen=True)
class RfidRecordsReply(Reply):
    records: dict
    fields: dict


@dataclass(frozen=True)
class RfidRemainingReply(Reply):
    values: dict


@dataclass(frozen=True)
class AutoAddressReply:
    uniid: bytes
    mode: int
    device_type: int = DEVICE_TYPE_CFS


def _protocol_error(message, reply=None, context=None):
    if reply is not None:
        context_text = "" if context is None else " context=%s" % context
        _klog(
            'rejected response%s address=%d command=0x%02x status=0x%02x payload_len=%d payload=%s frame=%s error=%s',
            context_text, reply.address, reply.command, reply.status,
            len(reply.payload), reply.payload.hex(), reply.raw.hex(), message,
            level=logging.warning)
        message = "%s (cmd=0x%02x status=0x%02x)" % (
            message, reply.command, reply.status)
    raise ProtocolError(message)


def _byte(value, name):
    if type(value) is not int or not 0 <= value <= 0xFF:
        raise ValueError("%s must be a byte" % name)
    return value


def _box_address(address):
    _byte(address, "address")
    if not 1 <= address <= 4:
        raise ValueError("box address must be 1..4")
    return address


def _slot_mask(slot):
    if type(slot) is not int or not 0 <= slot <= 3:
        raise ValueError("slot must be 0..3")
    return 1 << slot


def _rfid_mask(mask):
    if type(mask) is not int or not 0 <= mask <= 0x0F:
        raise ValueError("RFID mask must be 0x00..0x0f")
    return mask


def _uniid(value):
    try:
        value = bytes(value)
    except (TypeError, ValueError):
        raise ValueError("UniID must be 12 bytes")
    if len(value) != UNIID_LENGTH or not any(value):
        raise ValueError("UniID must be 12 nonzero bytes")
    return value


def decode_reply(frame, expected_address, expected_command, context=None):
    """Validate the common response envelope and return its decoded fields."""
    expected_address = _byte(expected_address, "expected address")
    expected_command = _byte(expected_command, "expected command")
    try:
        raw = bytes(frame)
    except (TypeError, ValueError):
        _klog(
            'rejected response envelope expected_address=%d expected_command=0x%02x context=%s frame=%r error=response is not bytes',
            expected_address, expected_command, context or "none", frame,
            level=logging.warning)
        raise ProtocolError("response is not bytes")
    error = None
    if len(raw) < 6:
        error = "response is shorter than the six-byte envelope"
    elif raw[0] != 0xF7:
        error = "response header is not 0xf7"
    elif len(raw) != raw[2] + 3:
        error = "response length byte does not match frame length"
    elif raw[1] != expected_address:
        error = "response came from unexpected address"
    elif raw[4] != expected_command:
        error = "response command does not match request"
    elif not check_485_frame_crc(raw)[0]:
        error = "response CRC is invalid"
    if error is not None:
        _klog(
            'rejected response envelope expected_address=%d expected_command=0x%02x context=%s frame=%s error=%s',
            expected_address, expected_command, context or "none", raw.hex(),
            error, level=logging.warning)
        raise ProtocolError(error)
    return Reply(raw[1], raw[4], raw[3], raw[5:-1], raw)


def _validate(
        reply, statuses, payload_lengths, context=None,
        payload_lengths_by_status=None):
    if reply.status not in statuses:
        _protocol_error(
            "status is not valid for this command", reply, context)
    payload_lengths_by_status = payload_lengths_by_status or {}
    expected = payload_lengths_by_status.get(reply.status)
    if expected is None:
        expected = (
            (0,) if reply.status in WIRE_ERROR_STATUSES
            else payload_lengths)
    if len(reply.payload) not in expected:
        _protocol_error(
            "payload length is not valid for this status", reply, context)
    return reply


def _command_reply(frame, address, command, statuses, context=None):
    return _validate(
        decode_reply(frame, address, command, context), statuses, (0,),
        context, COMMAND_STATUS_PAYLOAD_LENGTHS,
    )


def _stage_reply(reply, stage):
    if stage not in LOAD_STAGE_STATUSES:
        raise ValueError("supported load stages are 0, 4, 5, 6, and 7")
    return _validate(
        reply, LOAD_STAGE_STATUSES[stage], LOAD_STAGE_PAYLOAD_LENGTHS[stage],
        "load_stage=%d" % stage,
        LOAD_STAGE_STATUS_PAYLOAD_LENGTHS.get(stage),
    )


def stage_odometer(reply):
    """The odometer in mm from a stage 5 reply while the hub feeds, or None."""
    payload = getattr(reply, "payload", None)
    if (reply is None or reply.status != STATUS_OK
            or payload is None or len(payload) != 4):
        return None
    value = struct.unpack(">f", bytes(payload))[0]
    return value if math.isfinite(value) else None


def decode_stage_reply(frame, address, stage):
    return _stage_reply(decode_reply(
        frame, address, CMD_LOAD, "load_stage=%d" % stage), stage)


def decode_unload_reply(frame, address, phase):
    if phase not in UNLOAD_PHASE_STATUSES:
        raise ValueError("unload phase must be 0 or 1")
    return _command_reply(
        frame, address, CMD_UNLOAD, UNLOAD_PHASE_STATUSES[phase],
        "unload_phase=%d" % phase,
    )


def _cfs2_summary_env(left, right):
    """The hotter and the damper chamber, for the single temp/RH fields."""
    healthy = [
        zone for zone in (left, right)
        if not (zone.fault_mask & DRY_FAULT_SENSOR)
    ]
    if not healthy:
        return None, None
    return (max(zone.temp_c for zone in healthy),
            max(zone.humidity_pct for zone in healthy))


def decode_box_state(frame, address):
    reply = decode_reply(frame, address, CMD_BOX_STATE)
    empty = (None, None, None, None)
    status = reply.status
    dryer = None
    if reply.status in WIRE_ERROR_STATUSES:
        if reply.payload:
            _protocol_error("wire-error box-state response has a payload", reply)
        values = empty
        events = None
    elif reply.status == STATUS_SLOT_EVENT and len(reply.payload) == 4:
        if any(event not in range(4) for event in reply.payload):
            _protocol_error("slot-event response has an unknown event code", reply)
        values = empty
        events = tuple(reply.payload)
    elif len(reply.payload) in (6, 13):
        state = reply.payload[3]
        if state not in range(6):
            _protocol_error("unknown box-state value", reply)
        if reply.payload[4] & 0xF0 or reply.payload[5] & 0xF0:
            _protocol_error("slot mask has bits outside the four firmware slots", reply)
        if state == BOX_STATE_PRINT:
            if reply.status not in (STATUS_OK, STATUS_RUNOUT):
                _protocol_error("print-state response has an invalid status", reply)
        elif state != BOX_STATE_ERROR and reply.status != STATUS_OK:
            _protocol_error("non-error box state has a nonzero status", reply)
        if len(reply.payload) == 13:
            # CFS 2 puts MCU die temp in [0] and 0 in [1]; real chamber
            # readings live in [7..8] (left) and [10..11] (right).
            flags = reply.payload[6]
            left_c, right_c = struct.unpack(
                "bb", bytes((reply.payload[7], reply.payload[10])))
            left = DryerZoneState(
                left_c, reply.payload[8], reply.payload[9],
                bool(flags & 0x04),
            )
            right = DryerZoneState(
                right_c, reply.payload[11], reply.payload[12],
                bool(flags & 0x08),
            )
            dryer = BoxDryerState(
                bool(flags & 0x01),
                struct.unpack("b", reply.payload[:1])[0],
                left, right,
            )
            temp_c, humidity_pct = _cfs2_summary_env(left, right)
            if state == BOX_STATE_ERROR and reply.status == STATUS_RUNOUT:
                # A CFS 2 latches an error on runout but keeps feeding the
                # tail, which a CFS 1 reports as printing.
                state = BOX_STATE_PRINT
            elif status == STATUS_FEED_TIMEOUT:
                # Here only a failed buffer fill, which a CFS 1 reports so.
                status = STATUS_BUFFER_NOT_FULL
        else:
            temp_c = struct.unpack("b", reply.payload[:1])[0]
            humidity_pct = reply.payload[1]
        values = (temp_c, humidity_pct, state, reply.payload[4])
        events = None
    else:
        _protocol_error("box-state payload has the wrong shape", reply)
    return BoxStateReply(
        reply.address, reply.command, status, reply.payload, reply.raw,
        *values, events, dryer,
    )


def decode_dry_query(frame, address):
    reply = _validate(
        decode_reply(frame, address, CMD_DRY_QUERY),
        QUERY_STATUSES, (6,),
    )
    if reply.status != STATUS_OK:
        return DryerQueryReply(
            reply.address, reply.command, reply.status, reply.payload,
            reply.raw, None, None, None, None, None,
        )
    side_mask, mode, target_temp, target_hum = reply.payload[:4]
    minutes = (reply.payload[4] << 8) | reply.payload[5]
    return DryerQueryReply(
        reply.address, reply.command, reply.status, reply.payload, reply.raw,
        side_mask, mode, target_temp, target_hum, minutes,
    )


def stalled_motors(reply):
    """Motors stopped by a 10 s stall: bits 0-3 slots, bit 4 hub."""
    payload = getattr(reply, "payload", None) or b""
    if (getattr(reply, "slot_events", None) is None and len(payload) == 6
            and payload[2] & 0x80):
        return payload[2] & 0x1F
    return 0


def stalled_motor_names(address, mask):
    parts = ["hub"] if mask & 0x10 else []
    parts += ["slot %d" % (local + 1) for local in range(SLOTS_PER_BOX)
              if mask & (1 << local)]
    if not parts:
        return None
    return "Box %d's %s motor%s" % (
        address, " and ".join(parts), "s" if len(parts) > 1 else "")


def motor_stall_detail(address, mask):
    names = stalled_motor_names(address, mask)
    if names is None:
        return status_detail(STATUS_UNLOAD_MOTOR_BLOCKED)
    if names.endswith("motors"):
        # The 10 s is how long any of them was stalled, not each one.
        return ("%s stalled while pulling filament back. Check for a jam."
                % names)
    return ("%s stalled for 10 seconds while pulling filament back. Check "
            "for a jam." % names)


def _record_fields(record):
    if record.strip().lower() in RFID_FALLBACK_RECORDS or len(record) != 0x28:
        return {}
    return {
        name: record[offset:offset + length]
        for name, offset, length in RFID_RECORD_FIELDS
    }


def decode_rfid_records(frame, address):
    reply = _validate(
        decode_reply(frame, address, CMD_RFID_RECORDS),
        QUERY_STATUSES, range(0xFD),
    )
    if reply.status != STATUS_OK:
        return RfidRecordsReply(
            reply.address, reply.command, reply.status, reply.payload, reply.raw,
            {}, {},
        )
    try:
        text = reply.payload.decode("ascii")
    except UnicodeDecodeError:
        _protocol_error("RFID record payload is not ASCII", reply)
    records = {}
    fields = {}
    for entry in text.split(";"):
        if not entry:
            continue
        if ":" not in entry:
            _protocol_error("RFID record entry has no slot separator", reply)
        slot, record = entry.split(":", 1)
        if slot not in RFID_SLOT_NAMES or slot in records:
            _protocol_error("RFID record has an invalid or duplicate slot", reply)
        record = record.strip("\x00")
        records[slot] = record
        parsed = _record_fields(record)
        if parsed:
            fields[slot] = parsed
    return RfidRecordsReply(
        reply.address, reply.command, reply.status, reply.payload, reply.raw,
        records, fields,
    )


def decode_rfid_remaining(frame, address):
    reply = _validate(
        decode_reply(frame, address, CMD_RFID_REMAINING),
        QUERY_STATUSES, (4,),
    )
    values = {}
    if reply.status == STATUS_OK:
        values = dict(zip(RFID_SLOT_NAMES, reply.payload))
    return RfidRemainingReply(
        reply.address, reply.command, reply.status, reply.payload, reply.raw,
        values,
    )


def decode_auto_reply(frame, command, expected_address, expected_uniid=None):
    """Strictly decode the common A0/A1/A2 identity response."""
    if command not in (AUTO_ASSIGN, AUTO_DISCOVER, AUTO_QUERY):
        raise ValueError("auto-address command must be A0, A1, or A2")
    reply = decode_reply(frame, expected_address, command)
    if reply.status != STATUS_OK or len(reply.payload) != 14:
        _protocol_error("auto-address response has invalid outer status or shape", reply)
    device_type, mode = reply.payload[:2]
    if device_type not in CFS_DEVICE_TYPES:
        _protocol_error("auto-address response device type is not CFS", reply)
    if mode not in (MODE_APP, MODE_LOADER):
        _protocol_error("auto-address response mode is invalid", reply)
    uniid = reply.payload[2:]
    if not any(uniid):
        _protocol_error("auto-address UniID is zero", reply)
    if expected_uniid is not None and uniid != _uniid(expected_uniid):
        _protocol_error("auto-address UniID does not match", reply)
    return AutoAddressReply(uniid, mode, device_type)


class BoxDriver:
    """Transport-backed, policy-free protocol client for one box."""

    def __init__(self, serial, address, on_bad_crc=None,
                 device_type=DEVICE_TYPE_CFS):
        self.serial = serial
        self.address = _box_address(address)
        self.device_type = device_type
        # Called with the address for every reply rejecting a corrupted frame.
        self.on_bad_crc = on_bad_crc

    def _exchange(self, command, payload=(), timeout=DEFAULT_TIMEOUT):
        request = build_485_body(
            self.address, command, payload, header_byte=0xFF)
        frame = self.serial.cmd_send_data_with_response(request, timeout)
        if frame and self.on_bad_crc is not None:
            try:
                status = decode_reply(frame, self.address, command).status
            except ValueError:
                status = None  # The caller's own decode reports it.
            if status == STATUS_BAD_CRC:
                self.on_bad_crc(self.address)
        return frame

    def load_stage(self, slot, stage, timeout=DEFAULT_TIMEOUT):
        if stage not in LOAD_STAGE_STATUSES:
            raise ValueError("supported load stages are 0, 4, 5, 6, and 7")
        argument = 3 if stage == 7 else 0
        frame = self._exchange(
            CMD_LOAD, (_slot_mask(slot), stage, argument), timeout)
        if not frame:
            return None
        return decode_stage_reply(frame, self.address, stage)

    @contextmanager
    def load_session(self):
        with self.serial.request_session() as transport:
            yield BoxDriver(
                transport, self.address, self.on_bad_crc, self.device_type)

    def unload_buffer(self, slot, timeout=DEFAULT_TIMEOUT):
        # A CFS 2 needs the slot. A CFS 1 always gets 0, every occupied lane.
        mask = (_slot_mask(slot) if self.device_type == DEVICE_TYPE_CFS2
                else 0)
        frame = self._exchange(CMD_UNLOAD, (mask, 0), timeout)
        return None if not frame else decode_unload_reply(
            frame, self.address, 0)

    def unload_path(self, slot, timeout=DEFAULT_TIMEOUT):
        frame = self._exchange(CMD_UNLOAD, (_slot_mask(slot), 1), timeout)
        return None if not frame else decode_unload_reply(
            frame, self.address, 1)

    def set_tracking(self, slot, timeout=DEFAULT_TIMEOUT):
        payload = (0, 1) if slot is None else (_slot_mask(slot), 0)
        frame = self._exchange(CMD_TRACKING, payload, timeout)
        if not frame:
            return None
        return _command_reply(
            frame, self.address, CMD_TRACKING, COMMAND_STATUSES,
        )

    def _query_byte(self, command, payload, timeout):
        frame = self._exchange(command, payload, timeout)
        if not frame:
            return None
        reply = _validate(
            decode_reply(frame, self.address, command),
            QUERY_STATUSES, (1,),
        )
        value = reply.payload[0] if reply.status == STATUS_OK else None
        return ScalarReply(
            reply.address, reply.command, reply.status, reply.payload,
            reply.raw, value,
        )

    def query_slot_mask(self, timeout=DEFAULT_TIMEOUT):
        reply = self._query_byte(CMD_SLOT_MASK, (0,), timeout)
        if reply is not None and reply.value is not None and reply.value & 0xF0:
            _protocol_error("slot mask has bits outside the four firmware slots", reply)
        return reply

    def query_hub_mask(self, timeout=DEFAULT_TIMEOUT):
        reply = self._query_byte(CMD_SLOT_MASK, (1,), timeout)
        if reply is not None and reply.value is not None and reply.value & 0xF0:
            _protocol_error("hub mask has bits outside the four firmware slots", reply)
        return reply

    def query_buffer(self, timeout=DEFAULT_TIMEOUT):
        return self._query_byte(CMD_BUFFER, (), timeout)

    def query_box_state(self, timeout=POLL_TIMEOUT):
        frame = self._exchange(CMD_BOX_STATE, (), timeout)
        return None if not frame else decode_box_state(frame, self.address)

    def query_encoder(self, timeout=POLL_TIMEOUT):
        frame = self._exchange(CMD_ENCODER, (1,), timeout)
        if not frame:
            return None
        reply = _validate(
            decode_reply(frame, self.address, CMD_ENCODER),
            QUERY_STATUSES, (4,),
        )
        value = None
        if reply.status == STATUS_OK:
            value = struct.unpack(">f", reply.payload)[0]
        return ScalarReply(
            reply.address, reply.command, reply.status, reply.payload,
            reply.raw, value,
        )

    def query_rfid_records(self, mask=0x0F, timeout=DEFAULT_TIMEOUT):
        frame = self._exchange(CMD_RFID_RECORDS, (_rfid_mask(mask),), timeout)
        return None if not frame else decode_rfid_records(frame, self.address)

    def query_rfid_remaining(self, mask=0x0F, timeout=DEFAULT_TIMEOUT):
        frame = self._exchange(
            CMD_RFID_REMAINING, (_rfid_mask(mask),), timeout)
        return None if not frame else decode_rfid_remaining(
            frame, self.address)

    def set_rfid_insert_reading(self, enabled, timeout=DEFAULT_TIMEOUT):
        if type(enabled) is not bool:
            raise ValueError("enabled must be bool")
        frame = self._exchange(
            CMD_RFID_CONTROL, (0, int(enabled)), timeout)
        if not frame:
            return None
        return _command_reply(
            frame, self.address, CMD_RFID_CONTROL,
            QUERY_STATUSES,
        )

    def force_rfid_read(self, mask=0x0F, timeout=None):
        mask = _rfid_mask(mask)
        if timeout is None:
            selected = bin(mask).count("1")
            timeout = (RFID_FORCE_SLOT_TIMEOUT * selected
                       if selected else DEFAULT_TIMEOUT)
        frame = self._exchange(CMD_RFID_CONTROL, (mask, 2), timeout)
        if not frame:
            return None
        return _command_reply(
            frame, self.address, CMD_RFID_CONTROL,
            CFS2_RFID_FORCE_STATUSES if self.device_type == DEVICE_TYPE_CFS2
            else RFID_FORCE_STATUSES)

    def set_preload_hold(self, hold, timeout=DEFAULT_TIMEOUT):
        """CFS 2: keep inserted spools queued instead of preloading them."""
        frame = self._exchange(CMD_PRELOAD_HOLD, (int(hold),), timeout)
        if not frame:
            return None
        return _command_reply(
            frame, self.address, CMD_PRELOAD_HOLD, QUERY_STATUSES)

    def query_version(self, timeout=DEFAULT_TIMEOUT):
        """CFS 2 firmware version, such as "236"; a serial number follows it."""
        frame = self._exchange(CMD_VERSION, (), timeout)
        if not frame:
            return None
        reply = _validate(
            decode_reply(frame, self.address, CMD_VERSION),
            QUERY_STATUSES, range(3, 201))
        value = (reply.payload[:3].decode("ascii", "replace")
                 if reply.status == STATUS_OK else None)
        return ScalarReply(
            reply.address, reply.command, reply.status, reply.payload,
            reply.raw, value)

    def set_dry_mode(
            self, side_mask, mode, temp_c=0, humidity_pct=0, minutes=0,
            timeout=DEFAULT_TIMEOUT):
        payload = (side_mask, mode, temp_c, humidity_pct) + divmod(minutes, 256)
        frame = self._exchange(CMD_DRY_SET, payload, timeout)
        if not frame:
            return None
        return _command_reply(frame, self.address, CMD_DRY_SET, QUERY_STATUSES)

    def query_dry_mode(self, side_mask, timeout=DEFAULT_TIMEOUT):
        frame = self._exchange(CMD_DRY_QUERY, (side_mask,), timeout)
        return None if not frame else decode_dry_query(frame, self.address)


AUTO_DISCOVER_TIMEOUT = 1.1
AUTO_QUERY_TIMEOUT = 0.1
AUTO_ASSIGN_TIMEOUT = 0.5
# A CFS 2 stops listening for up to a second before it answers each discovery,
# and may have two to answer first.
CFS2_ASSIGN_TIMEOUT = 2.2


class AutoAddressClient:
    """Decoded A0/A1/A2 client; address policy and persistence live elsewhere."""

    def __init__(self, serial):
        self.serial = serial

    def _exchange(self, request_address, command, payload, timeout):
        request = build_485_body(
            request_address, command, payload, header_byte=0x00)
        return self.serial.cmd_send_data_with_response(request, timeout)

    def discover(self, timeout=AUTO_DISCOVER_TIMEOUT):
        frame = self._exchange(
            BROADCAST_ADDRESS, AUTO_DISCOVER,
            (BROADCAST_ADDRESS, BROADCAST_ADDRESS), timeout)
        return None if not frame else decode_auto_reply(
            frame, AUTO_DISCOVER, BROADCAST_ADDRESS)

    def query(self, address, timeout=AUTO_QUERY_TIMEOUT):
        address = _box_address(address)
        frame = self._exchange(address, AUTO_QUERY, (), timeout)
        return None if not frame else decode_auto_reply(
            frame, AUTO_QUERY, address)

    def assign(self, uniid, address, device_type):
        address = _box_address(address)
        uniid = _uniid(uniid)
        frame = self._exchange(
            BROADCAST_ADDRESS, AUTO_ASSIGN, (address,) + tuple(uniid),
            CFS2_ASSIGN_TIMEOUT if device_type == DEVICE_TYPE_CFS2
            else AUTO_ASSIGN_TIMEOUT)
        return None if not frame else decode_auto_reply(
            frame, AUTO_ASSIGN, address, expected_uniid=uniid)

    def start_app(self, timeout=0.05):
        return self._exchange(
            GENERAL_BROADCAST_ADDRESS, LOADER_TO_APP, (1,), timeout)

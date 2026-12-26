# Copyright (C) 2026  36573259+Jacob10383@users.noreply.github.com
# This file may be distributed under the terms of the GNU GPLv3 license.
"""CFS discovery and stable, capacity-aware address assignment."""

import logging
from dataclasses import dataclass


ADDRESS_WEDGE_WARNING = (
    "If a CFS shows ID '0' after address assignment, it is wedged and requires "
    "a power cycle.")
MAX_ADDRESSES = 4
LOADER_TO_APP_SETTLE = 2.0
# A box the updater has just started can still be in its loader's 3 s
# start_app wait (~3.2 s until app answers); three retries put the last A1
# transmit past that window (~3.5-3.7 s) before calling a missing box gone.
KNOWN_BOX_DISCOVERY_RETRIES = 3


def _klog(msg, *args, level=logging.info):
    level("box_addr: " + msg, *args)


@dataclass(frozen=True)
class AutoAddressResult:
    """Reachable and persisted identities plus nonfatal enumeration errors."""

    online: dict
    device_types: dict
    known: dict
    errors: tuple


class AutoAddressManager:
    """Discover boxes while treating offline identities as soft reservations."""

    def __init__(self, target_count, known_ids=None):
        self.target_count = target_count
        self._known_input = dict(known_ids or {})

    def enumerate(self, client, pause=None):
        """Find the requested number of boxes without deriving topology from it."""
        errors = []
        known = dict(self._known_input)
        _klog(
            'enumeration start target=%d known=%s', self.target_count,
            {address: uniid.hex() for address, uniid in sorted(known.items())}, level=logging.info)
        for uniid, addresses in self._known_addresses_by_id(known).items():
            if len(addresses) > 1:
                errors.append(
                    "box %s has multiple persisted addresses: %s"
                    % (uniid.hex(), ",".join(str(item) for item in addresses)))
        online = {}
        device_types = {}
        occupied = set()
        started_from_loader = set()

        for address in range(1, MAX_ADDRESSES + 1):
            if len(online) >= self.target_count:
                break
            reply = self._call(errors, "query address %d" % address,
                               client.query, address)
            if reply is None and address in known:
                # A1 can't find a box that still has its address
                reply = self._call(errors, "query address %d again" % address,
                                   client.query, address)
            if reply is None:
                _klog(
                    'A2 query address=%d response=none', address, level=logging.info)
                continue
            uniid = reply.uniid
            _klog(
                'A2 query address=%d uid=%s', address, uniid.hex(), level=logging.info)
            if reply.mode:
                # A loader's address is the updater's temporary one, not the
                # box's; discovery below gives the started app its own.
                _klog(
                    'A2 address=%d uid=%s is in loader mode; starting app',
                    address, uniid.hex(), level=logging.info)
                self._call(
                    errors, "start app for box %s" % uniid.hex(),
                    client.start_app)
                started_from_loader.add(uniid)
                if pause is not None:
                    pause(LOADER_TO_APP_SETTLE)
                continue
            occupied.add(address)
            self._remember(known, address, uniid)
            online[address] = uniid
            device_types[address] = reply.device_type

        # Discovery returns one unaddressed box at a time. Each successful
        # assignment removes it from discovery, so target_count remains a
        # strict performance bound even if a faulty client repeats a response.
        seen_discoveries = set()
        retries = KNOWN_BOX_DISCOVERY_RETRIES
        while len(online) < self.target_count:
            reply = self._call(errors, "discover", client.discover)
            if reply is None:
                _klog('A1 discovery response=none', level=logging.info)
                missing = (
                    (set(known.values()) | started_from_loader)
                    - set(online.values()))
                if missing and retries:
                    retries -= 1
                    continue
                break
            uniid = reply.uniid
            _klog('A1 discovered uid=%s', uniid.hex(), level=logging.info)
            if uniid in seen_discoveries:
                errors.append("discover repeated box %s" % uniid.hex())
                break
            seen_discoveries.add(uniid)

            preferred = sorted(
                address for address, saved in known.items()
                if saved == uniid and address not in occupied)
            target = (
                preferred[0] if preferred
                else self._first_free_address(occupied))
            if target is None:
                errors.append("all four CFS addresses are online")
                break

            _klog(
                'A0 assign uid=%s address=%d source=%s', uniid.hex(), target,
                "persisted" if preferred else "first-free", level=logging.info)
            verified = self._assign(client, errors, reply, target, pause)
            if verified is None:
                break

            _klog(
                'A0 verified uid=%s address=%d', uniid.hex(), target, level=logging.info)
            self._remember(known, target, uniid)
            online[target] = uniid
            device_types[target] = verified.device_type
            occupied.add(target)

        for uniid in started_from_loader - set(online.values()):
            errors.append("box %s stayed in its loader" % uniid.hex())
        result = AutoAddressResult(
            online=dict(sorted(online.items())),
            known=dict(sorted(known.items())),
            errors=tuple(errors),
            device_types=dict(sorted(device_types.items())),
        )
        _klog(
            'enumeration complete online=%s known=%s errors=%s', {address: uniid.hex()
             for address, uniid in result.online.items()},
            {address: uniid.hex()
             for address, uniid in result.known.items()},
            list(result.errors) or "none", level=logging.info)
        return result

    def reclaim(self, client, lost, pause=None):
        """Give a box that lost power since enumeration its address back.

        lost maps each offline address to the UniID it had. A power-cycled
        CFS comes back without an address and answers discovery. Only a box
        in lost gets an address, and only its own; any other box is left for
        the next enumeration. Returns the reclaimed address or None, and the
        errors met on the way.
        """
        errors = []
        reply = self._call(errors, "discover", client.discover)
        if reply is None:
            return None, errors
        uniid = reply.uniid
        address = next(
            (address for address, saved in sorted(lost.items())
             if saved == uniid), None)
        if address is None:
            errors.append(
                "box %s answered discovery but was not online at startup"
                % uniid.hex())
            return None, errors
        if self._assign(client, errors, reply, address, pause) is None:
            return None, errors
        _klog('reclaimed uid=%s address=%d', uniid.hex(), address)
        return address, errors

    def _assign(self, client, errors, discovered, address, pause):
        """Give a discovered box its address and verify it took.

        A box still in its loader is assigned and started first. Errors go
        to errors; returns the reply of the box now at address, or None.
        """
        uniid = discovered.uniid
        if discovered.mode:
            _klog(
                'loader mode uid=%s; assign then start app', uniid.hex(),
                level=logging.info)
            self._call(
                errors, "assign loader box %s to address %d"
                % (uniid.hex(), address),
                client.assign, uniid, address, discovered.device_type)
            self._call(
                errors, "start app for box %s" % uniid.hex(),
                client.start_app)
            if pause is not None:
                pause(LOADER_TO_APP_SETTLE)
        assigned = self._call(
            errors, "assign box %s to address %d" % (uniid.hex(), address),
            client.assign, uniid, address, discovered.device_type)
        verified = self._call(
            errors, "verify address %d" % address, client.query, address)
        if verified is None:
            # The box takes the address before it replies, so only silence
            # here means the A0 failed.
            if assigned is None:
                errors.append(
                    "assign address %d returned no valid response" % address)
                errors.append(ADDRESS_WEDGE_WARNING)
            else:
                errors.append(
                    "address %d verification gave no response" % address)
        elif verified.uniid != uniid:
            errors.append(
                "address %d verification returned the wrong box identity"
                % address)
        elif verified.mode:
            errors.append(
                "address %d verification returned loader mode" % address)
        else:
            return verified
        return None

    @staticmethod
    def _known_addresses_by_id(known):
        result = {}
        for address, uniid in known.items():
            result.setdefault(uniid, []).append(address)
        return result

    @staticmethod
    def _remember(known, address, uniid):
        for previous, saved in list(known.items()):
            if saved == uniid and previous != address:
                del known[previous]
        known[address] = uniid

    @staticmethod
    def _first_free_address(occupied):
        for address in range(1, MAX_ADDRESSES + 1):
            if address not in occupied:
                return address
        return None

    @staticmethod
    def _call(errors, label, method, *args):
        try:
            return method(*args)
        except Exception as exc:
            errors.append("%s failed: %s" % (label, exc))
            return None

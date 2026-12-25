# CFS and RFID

## CFS Fluidd widget

The CFS is controlled through Fluidd's **Filament Box** widget. Open the
widget settings with the cog to change runout swapping, unloading after a
print, and RFID reading options.

!!! note "Touchscreen"
    **[HelixScreen](https://github.com/prestonbrown/helixscreen)** is a
    third-party project with active CFS support for this firmware, though
    **Fluidd** is still the reference if the two ever disagree. For screen-only
    issues, open an [issue on GitHub](https://github.com/prestonbrown/helixscreen/issues)
    or drop by their [Discord](https://discord.gg/RZCT2StKhr); they're quick to
    help.

## Runout

When a spool runs out, the print continues with the filament left in the tube,
then switches to another slot with the same material and color (or pauses if
none matches or runout swapping is off).

If the print ends before the leftover is used up, it stays loaded for the next
print on that slot; switching slots purges it into the waste bin. To pull it
out by hand instead, run `BOX_UNLOAD MANUAL=1`.

## Spoolman

To link Spoolman spools to CFS slots, uncomment `[spoolman]` in
`moonraker.conf` and set `server:` to your Spoolman address. Then open a slot
in Filament Box, choose **Select spool**, and save it.

To also set each linked spool's Spoolman location to its CFS slot, add
`[spoolman_location]` to `overrides.cfg`. See
[Spoolman Location](config-reference.md#spoolman-location).

## RFID

The printer reads RFID tags to fill Filament Box slot details (material, color,
brand, name, and remaining filament). It does not write tags.

- **CFS slots:** Open **Filament Box → settings** (the cog) for the two RFID
  options (both off by default):
  - **Read RFID on insertion** — reads a spool's tag once when inserted
    (filament must be unloaded).
  - **Read RFID after Klipper starts** — re-reads occupied slots that the CFS
    has no tag record for (e.g. after a power cycle). Saved slot details
    survive power cycles in Klipper; only RFID remaining % is lost, so getting
    that back is the only reason to enable this.
- **External reader:** Tap a spool against the printer's standalone reader to
  fill the **External** slot.

### Resolution

Tags are 40-character Creality records (see
[this tag writer](https://github.com/DnG-Crafts/K2-RFID) for an example).
Resolution uses `filamentId`, `color`, and `reserve`:

| date | vendor | batch | **filamentId** | **color** | length | serial | **reserve** |
| :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| 5 | 4 | 2 | 6 | 7 | 4 | 6 | 6 |
| `AB124` | `0276` | `A2` | `101001` | `#FFFFFF` | `0165` | `000001` | `000000` |

- **Spoolman ID:** Write a zero-padded Spoolman spool ID greater than `1` in
  `reserve` (e.g. `000091`). `filamentId` and `color` are ignored (`000000`
  and `000001` are treated as unset, since stock Creality tags often use `1`).
- **Catalog:** Leave `reserve` as `000000` and set `filamentId` + `color`
  (`#RRGGBB`). A 6-character `filamentId` whose last five characters match a
  catalog code still resolves (`101001` → `01001`).

### Catalog

This firmware uses the same material codes Creality uses:

??? abstract "Creality RFID material codes"

    | Code | Brand | Name | Material | Default °C |
    | --- | --- | --- | --- | --- |
    | `01001` | Creality | Hyper PLA | PLA | 215 |
    | `01002` | Creality | Hyper L-W PLA | PLA | 235 |
    | `01004` | Creality | Hyper Stardust | PLA | 215 |
    | `01601` | Creality | Soleyin Ultra PLA | PLA | 215 |
    | `02001` | Creality | Hyper PLA-CF | PLA-CF | 215 |
    | `03001` | Creality | Hyper ABS | ABS | 260 |
    | `04001` | Creality | CR-PLA | PLA | 215 |
    | `05001` | Creality | CR-Silk | PLA | 215 |
    | `06001` | Creality | CR-PETG | PETG | 245 |
    | `06002` | Creality | Hyper PETG | PETG | 245 |
    | `06003` | Creality | Hyper PETG-CF | PETG-CF | 250 |
    | `07001` | Creality | CR-ABS | ABS | 260 |
    | `07002` | Creality | Hyper PC | PC | 260 |
    | `08001` | Creality | Ender-PLA | PLA | 215 |
    | `09001` | Creality | EN-PLA+ | PLA | 215 |
    | `09002` | Creality | ENDER FAST PLA | PLA | 215 |
    | `10001` | Creality | HP-TPU | TPU | 215 |
    | `11001` | Creality | CR-Nylon | PA | 260 |
    | `12002` | Creality | Hyper PPA-CF | PA-CF | 300 |
    | `12003` | Creality | Hyper PAHT-CF | PA-CF | 300 |
    | `12004` | Creality | Hyper PA612-CF | PA612-CF | 305 |
    | `12005` | Creality | Hyper PA6-CF | PA6-CF | 305 |
    | `13001` | Creality | CR-PLA Carbon | PLA | 215 |
    | `14001` | Creality | CR-PLA Matte | PLA | 215 |
    | `15001` | Creality | CR-PLA Fluo | PLA | 215 |
    | `16001` | Creality | CR-TPU | TPU | 225 |
    | `17001` | Creality | CR-Wood | PLA | 215 |
    | `18001` | Creality | HP Ultra PLA | PLA | 215 |
    | `19001` | Creality | HP-ASA | ASA | 260 |
    | `29001` | Creality | Hyper Marble | PLA | 215 |
    | `E1001` | eSUN | PLA+ | PLA | 220 |
    | `00035` | eSUN | PLA-LW | PLA | 230 |
    | `P1001` | Polymaker | Panchroma PLA Satin | PLA | 210 |
    | `P1002` | Polymaker | PolySonic PLA Pro | PLA | 210 |
    | `P1003` | Polymaker | Panchroma PLA Matte | PLA | 210 |
    | `00001` | Generic | Generic PLA | PLA | 215 |
    | `00002` | Generic | Generic PLA-Silk | PLA | 215 |
    | `00003` | Generic | Generic PETG | PETG | 245 |
    | `00004` | Generic | Generic ABS | ABS | 260 |
    | `00005` | Generic | Generic TPU | TPU | 225 |
    | `00006` | Generic | Generic PLA-CF | PLA-CF | 215 |
    | `00007` | Generic | Generic ASA | ASA | 260 |
    | `00008` | Generic | Generic PA | PA | 250 |
    | `00009` | Generic | Generic PA-CF | PA-CF | 280 |
    | `00010` | Generic | Generic BVOH | BVOH | 210 |
    | `00011` | Generic | Generic PVA | PVA | 220 |
    | `00012` | Generic | Generic HIPS | HIPS | 235 |
    | `00013` | Generic | Generic PET-CF | PET-CF | 300 |
    | `00014` | Generic | Generic PETG-CF | PETG-CF | 250 |
    | `00015` | Generic | Generic PA6-CF | PA6-CF | 290 |
    | `00016` | Generic | Generic PAHT-CF | PAHT-CF | 310 |
    | `00017` | Generic | Generic PPS | PPS | 335 |
    | `00018` | Generic | Generic PPS-CF | PPS-CF | 325 |
    | `00019` | Generic | Generic PP | PP | 235 |
    | `00020` | Generic | Generic PET | PET | 260 |
    | `00021` | Generic | Generic PC | PC | 260 |
    | `00022` | Generic | Generic PA612-CF | PA-CF | 290 |
    | `00023` | Generic | Generic Support for PA | PA | 280 |
    | `00024` | Generic | Generic Support for PLA | PLA | 215 |
    | `00025` | Generic | Generic PA12-CF | PA-CF | 290 |
    | `00026` | Generic | Generic TPU 64D | TPU | 225 |
    | `00027` | Generic | Generic PETG-GF | PETG-GF | 260 |
    | `00031` | Generic | Generic PP-CF | PP-CF | 245 |
    | `00032` | Generic | Generic PCTG | PCTG | 260 |
    | `00033` | Generic | Generic ASA-CF | ASA-CF | 265 |
    | `00034` | Generic | Generic PA6-GF | PA-GF | 270 |

If the code is not in that table, the slot is left as-is. The console prints
something like:

```text
Unknown RFID tag in T0: CODE=ZZ9999
Map it with: _BOX_RFID_MAP_SET CODE=ZZ9999 MATERIAL=PLA BRAND="Brand" NAME="Name" TARGET_TEMP=220
```

Edit the material, brand, name, and temperature, then run it. The mapping is
saved and applied to the slot that just scanned. Later scans of that code
reuse it. Color stays whatever is on the tag.

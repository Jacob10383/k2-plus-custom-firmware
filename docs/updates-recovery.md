# Updates & Recovery

## Updates

Update **Firmware Image and Kernel**, **Kalico**, and **Printer configs** from
**Settings → Software Updates** in Fluidd.

- **Firmware Image and Kernel** updates the kernel and OS image in place and
  restarts the printer when finished. Your setup, configs, and print files stay
  intact.
- **Kalico** updates Klipper (including its K2 extras) and updates shipped
  configs when they change, asking first if you edited any of them.
- **Printer configs** appears when your installed configs are behind your
  current Kalico version.

Config updates install the latest
[K2 Plus](https://github.com/Jacob10383/kalico/tree/main/config/k2) or
[K2 Pro](https://github.com/Jacob10383/kalico/tree/main/config/k2-pro) configs,
keep `overrides.cfg`, `moonraker.conf`, `SAVE_CONFIG`, your Cartographer setup,
and files you added, and back up replaced files to
`printer_data/config/config_backups/`. Put
[custom settings](config-reference.md#changing-settings) in `overrides.cfg`.

You can also run updates over SSH:

```sh
bootstrap --update                       # update bootstrap
bootstrap --update bootstrap firmware    # update kernel and OS
bootstrap --update bootstrap configs     # update printer configs
```

## Switch between custom and stock firmware

```sh
swap           # switch to the other firmware and reboot
swap status    # show which firmware is active
```

!!! warning
    Factory resetting Creality firmware deletes this firmware and its files.

## Power-loss recovery

After a power cut, leave the part on the bed and open Fluidd. Select
**Resume print** or **Discard**. Starting another print discards it.

## Recovery

Use the smallest reset that fixes the problem:

| Problem | Fix |
| --- | --- |
| Broken printer configuration | `bootstrap --replace configs` |
| Broken Kalico, Moonraker, or Python environment | `bootstrap --replace <target>` |
| System files edited or deleted over SSH | [Reset system files](#reinstall-from-stock) |
| Start completely fresh | [Fresh install](#reinstall-from-stock) |

### Replace a component

```sh
bootstrap --replace <target>
```

Targets: `configs`, `klipper`, `moonraker`, `klippy-env`, `moonraker-env`,
`fluidd`, `mainsail`, `helixscreen`.

- `bootstrap --replace configs` moves your existing configs to
  `printer_data/config/config_backups/` and installs fresh ones. Afterwards,
  [pick your Cartographer mount](calibration.md#change-add-or-remove-a-cartographer)
  if you have one, and calibrate again.
- `bootstrap --replace` with no target replaces everything except HelixScreen.
- Add `--branch <name>` with `klipper` to switch Kalico branches.

### Reinstall from stock

1. Run `swap` to reboot into Creality firmware.
2. SSH in and run the [install command](install.md).
3. Choose an option when prompted, then power cycle when instructed:
   - **1 Reinstall, keep my setup**: keeps everything, including changes outside
     `/mnt/UDISK`.
   - **2 Reinstall, reset system files**: deletes changes made outside
     `/mnt/UDISK` (edited system files, system Python packages) while keeping
     Kalico, Moonraker, Fluidd, Mainsail, configs, and print files. No need to
     re-run `bootstrap`, though root password resets to `creality_2024`, Wi-Fi
     is re-copied from Creality, and timezone needs `bootstrap --set-timezone`.
   - **3 Fresh install** (or pass `--fresh` to skip the menu): erases
     everything from this firmware with no backup, then continue from
     [First boot](install.md#first-boot). Creality firmware and its files are
     not touched.

## Other bootstrap commands

| Command | Behavior |
| --- | --- |
| `bootstrap` | Run first-time setup over SSH instead of in the browser. With a Cartographer, add `--mount` and your mount: `stranula`, `jimmyv`, `jimmyv-3do` or `other`. |
| `bootstrap --cartographer` | Show Cartographer status and mount preset. |
| `bootstrap --cartographer enable` or `disable` | Turn the Cartographer on or off over SSH instead of [in Fluidd](calibration.md#change-add-or-remove-a-cartographer). Add `--mount` to change mounts. |
| `bootstrap --set-timezone` | Detect timezone from public IP and apply it. |
| `bootstrap --add-webcam` | Register the front and Creality nozzle cameras in Fluidd and Mainsail. |

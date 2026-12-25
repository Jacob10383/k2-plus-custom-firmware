# Calibration

## Before your first print

Open Fluidd, make sure the build plate is on and empty, and select **Calibrate**
on the **Calibration** card.

It calibrates the cutter, the probe if you have a Cartographer, and input
shaping.

The card is also on the **Tune** page, where you can redo any step later.

### Cartographer

If you picked **Something else** as your mount during setup,
[add its values](#other-mounts) first.

The load cell sets print Z by default. To use Cartographer Touch instead, select
it next to **Set print Z with** before calibrating.

## Change, add or remove a Cartographer

On the **Tune** page, select **Change** or **Set up** next to **Cartographer**
and pick your mount. To remove a Cartographer, pick **No Cartographer**.

If you swapped the actual mount, calibrate the probe again before homing.

Add or remove the Y-endstop spacer to match your mount:

| Mount | Y-endstop spacer |
| --- | --- |
| Stranula | 5.8 mm |
| JimmyV | None |
| JimmyV (3DO camera) | None |
| Other | Yours |

### Other mounts

Add your mount's values to `overrides.cfg` before homing:

```ini
[cartographer]
x_offset: 0       # Coil center relative to the nozzle, in mm.
y_offset: 12

[bed_mesh]        # Area the coil can reach.
mesh_min: 10, 10
mesh_max: 340, 340   # 290, 290 on a K2 Pro
```

If you fitted a Y-endstop spacer, also add this, using your own value for both
lines:

```ini
[stepper_y]
position_endstop: -0.4
position_min: -0.4
```

The value is the spacer's thickness minus 6.2 on a K2 Plus, or minus 6.5 on a
K2 Pro. For example, a 5.8 mm spacer on a K2 Plus is `-0.4`.

## Maintenance

### Motor calibration

The firmware will tell you when a motor is uncalibrated and needs
`MOTOR_CALIBRATE`. It is also worth trying when troubleshooting print or motor
issues.

For X, Y, Z or Z1 (X or Y on a K2 Pro):

```gcode
MOTOR_CALIBRATE AXIS=X
```

The first run does not calibrate anything. It disables the motors and asks you
to place the printhead near the middle and the bed at the bottom. Move them
there by hand, then run the same command again.

Extruder calibration is two-stage and must be run with filament unloaded:

```gcode
MOTOR_CALIBRATE AXIS=E STAGE=encoder
# Power cycle the printer.
MOTOR_CALIBRATE AXIS=E STAGE=offset
```

### Belt tension

Automatic tensioning is normal belt maintenance:

```gcode
BELT_TENSION
```

Use `BELT_TENSION AXES=X` or `BELT_TENSION AXES=Y` to tension one axis.

#### Belt tension sensor recalibration

Do **not** run this as routine setup. It **will** redefine what your tensioners
treat as "normal" tension. It is only for incorrect tension readings or
specific troubleshooting, and requires the [printed calibration jig](https://www.crealitycloud.com/model-detail/belt-tensioning-module-calibration-tool). Normal
automatic belt tensioning does not require it.

Home and park the carriage where the middle of the selected belt is accessible,
then capture the normal and jig loads:

```gcode
BELT_TENSION_CALIBRATE AXIS=X POINT=LOW
# Install the jig.
BELT_TENSION_CALIBRATE AXIS=X POINT=HIGH
# Remove the jig, then home before moving the printer.
```

Repeat for `AXIS=Y`.

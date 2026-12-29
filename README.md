# Express Accessories

Packages for the [VESC Express](https://github.com/vedderb/vesc_express).

This code used to live in [techfoundrynz/vesc_pkg](https://github.com/techfoundrynz/vesc_pkg), a fork of the original [vedderb/vesc_pkg](https://github.com/vedderb/vesc_pkg). Its history was kept, and older pull requests are still there.

| Folder | What it is |
| --- | --- |
| [`float_accessories`](float_accessories/README.md) | Float Accessories: lights, BMS, Pubmote and GNSS |
| [`lib_esp_led_strip`](lib_esp_led_strip/README.md) | LED strip library, also in [vesc_pkg](https://github.com/vedderb/vesc_pkg) |
| `c_libs` | Native library build files, from [vesc_pkg](https://github.com/vedderb/vesc_pkg) |

**This branch is frozen.** It has the last version with its native libraries in C. New work goes into `main`, which has them in Rust.

## Install

Download a package from [Releases](https://github.com/techfoundrynz/express_accessories/releases). For Float Accessories, use the one for your chip.

## Build

Clone with `--recurse-submodules`. You need:

- Espressif's `xtensa-esp-elf` and `riscv32-esp-elf` GCC
- VESC Tool 8.00

```sh
make VESC_TOOL=/path/to/vesc_tool
```

## Test

The tests need GCC, Node.js and [vesc_express](https://github.com/vedderb/vesc_express) cloned next to this repo.

```sh
make test
```

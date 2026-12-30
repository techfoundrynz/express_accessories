# Express Accessories

Packages for the [VESC Express](https://github.com/vedderb/vesc_express).

This code used to live in [techfoundrynz/vesc_pkg](https://github.com/techfoundrynz/vesc_pkg), a fork of the original [vedderb/vesc_pkg](https://github.com/vedderb/vesc_pkg). Its history was kept, and older pull requests are still there.

| Folder | What it is |
| --- | --- |
| [`float_accessories`](float_accessories/README.md) | Float Accessories: lights, BMS, Pubmote and GNSS |
| [`lib_esp_led_strip_rs`](lib_esp_led_strip_rs/README.md) | LED strip library in Rust, used by Float Accessories |
| [`lib_esp_led_strip`](lib_esp_led_strip/README.md) | LED strip library in C, also in [vesc_pkg](https://github.com/vedderb/vesc_pkg) |
| [`lib_ble_client`](lib_ble_client/README.md) | Shares the Bluetooth client between scripts, used by Float Accessories |
| [`lib_pubmote`](lib_pubmote/README.md) | Receiver for the Pubmote remote, used by Float Accessories |
| [`lib_sdlog`](lib_sdlog/README.md) | Logs values to the SD card, used by Float Accessories |
| [`lib_ssbms`](lib_ssbms/README.md) | Reads an SSBMS / XJBMS over UART or Bluetooth, used by Float Accessories |
| `c_libs` | Native library build files, from [vesc_pkg](https://github.com/vedderb/vesc_pkg) plus Rust support |

The `legacy-c` branch has the last version with its native libraries in C. It is frozen.

## Install

Download a package from [Releases](https://github.com/techfoundrynz/express_accessories/releases). For Float Accessories, use the one for your chip.

## Build

Clone with `--recurse-submodules`. You need:

- Espressif's `xtensa-esp-elf` and `riscv32-esp-elf` GCC
- Espressif's Rust toolchain (`cargo install espup`, then `espup install`)
- VESC Tool 8.00

```sh
make VESC_TOOL=/path/to/vesc_tool
```

## Test

The tests need GCC, Rust, Node.js and [vesc_express](https://github.com/vedderb/vesc_express) cloned next to this repo.

```sh
make test
```

## Release

Change the `version` file in a package's folder and push to `main`. When CI passes, it publishes a prerelease of that package. Folders without a `version` file are not packages: other packages import their files. Once it's tested, untick "Set as a pre-release" on GitHub.

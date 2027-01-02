# Float Accessories

<H3>About</H3>

A VESC Express package for BMS, Pubmote, GNSS and LED control, with optional Refloat integration for one-wheeled balance vehicles.

<H3>Credits</H3>

Special Thanks: Benjamin Vedder, surfdado, NuRxG, Siwoz, lolwheel (OWIE), ThankTheMaker (rESCue), 4_fools (avaspark), auden_builds (pubmote)
gr33tz: outlandnish, exphat, datboig42069
Beta Testers: Pickles

<H3>Support Future Work</H3>

Support me on Patreon: <a href='https://patreon.com/SylerTheCreator'>https://patreon.com/SylerTheCreator</a>

Buy me a coffee: <a href='https://venmo.com/sylerclayton'>https://venmo.com/sylerclayton</a>

My Blog: <a href='https://sylerclayton.com'>https://sylerclayton.com</a>

<H3>Release Notes</H3>

<ul>
  <li>Native libraries are bundled for ESP32, ESP32-C3, ESP32-C6, ESP32-S3 and ESP32-S31 only, to leave flash for the startup image. Other chips report an unsupported-target error.</li>
  <li>New LED backend</li>
  <li>SSBMS support over UART (115200 baud, configurable RX/TX pins) or BLE (VESC Express LispBM BLE client; set the Express Bluetooth LispBM role to Client): read-only cell, temperature and charging telemetry, estimated SoC, and VESC BMS CAN reporting.</li>
  <li>Standalone mode runs local lighting and accessories without Refloat discovery, telemetry polling or remote-control forwarding.</li>
  <li>Tones: a horn and a startup tone from the motor in Refloat mode (ESC firmware 6.05 or newer), with presets and MIDI import. The library is kept by VESC Tool on your device; the board stores the two chosen tones. The horn sounds while a button of the remote is held, also with UART remotes that send their buttons to the ESC.</li>
  <li>Board lock on the Control tab, in Refloat mode, after you turn it on in the Settings tab. It turns Refloat off and watches the board: the motor sounds a falling tone for locked and a rising one for unlocked, small movements give a short warning from the motor, bigger ones or a third warning an alarm until the board was still for 30 seconds, both with flashing lights. Switching the board off and on ends neither the lock nor an alarm. Sensitivity and volume are in the Configure tab. The sounds need ESC firmware 6.05 or newer. The wheel still turns freely and the board is silent while it is off, so this does not replace a real lock. To unlock without this page, turn off "Disable Package" in Refloat.</li>
  <li>GNSS receiver support (u-blox or NMEA over UART) - feeds the SD log position and the CAN GNSS broadcast</li>
  <li>Diagnostics card on the Config tab: per-area verbose logging plus a one-shot system report. The flag is held in RAM only, so it never persists and resets on reboot.</li>
</ul>

<H3>Updates</H3>

To install another version, tap the status at the top right of the package page and choose Updates. The list comes from GitHub, and nothing is requested before you open it. Before the install, the page tells you whether that version keeps your settings.

On Android, this needs VESC Tool 8.00 from 28 December 2026 or newer.

<H3>Building</H3>

- `make`: universal package (`float_accessories.vescpkg`) plus separate ESP32, C3, C6, S3 and S31 packages.
- `make float_accessories.vescpkg`: universal package only.
- `make PACKAGE_TARGET=esp32`: ESP32 (classic) package.
- `make PACKAGE_TARGET=esp32c3`: C3 package.
- `make PACKAGE_TARGET=esp32c6`: C6 package.
- `make PACKAGE_TARGET=esp32s3`: S3 package.
- `make PACKAGE_TARGET=esp32s31`: S31 package.

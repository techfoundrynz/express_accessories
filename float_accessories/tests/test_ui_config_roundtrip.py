"""Round-trip preservation of all config parameters, color helpers, and LED Try."""
import json
from pathlib import Path
import random
import re
import shutil
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "conf"))
import gen_conf
from test_boot_ui import function

QML = (ROOT / "ui.qml.in").read_text(encoding="utf-8")

EXTRACTED_FUNCS = (
    "computeUnsavedLedHardware",
    "valuesEqual",
    "markDirty",
    "markControlLive",
    "paramVal",
    "rgbToHsv",
    "hsvToRgbInt",
    "formatRgbHex",
    "syncColorPicker",
    "ledTryStateName",
    "sceneName",
    "copyRidingTo",
    "buildLedTryCmd",
    "sendLedTryNow",
    "scheduleLedTryUpdate",
    "stopLedTry",
    "applyConfigFromParams",
    "syncGnssBaudControl",
    "hbSlotsToArray",
    "hbArrayToSlots",
    "frontHbSlots",
    "rearHbSlots",
    "commitFrontHbSlots",
    "commitRearHbSlots",
    "syncHbControls",
    "packHbPos",
    "unpackHbPos",
    "matchStripPreset",
    "updateFrontLEDSettings",
    "updateRearLEDSettings",
    "writeConfigToParams",
    "performSaveConfig",
    "configSaveConfirmed",
    "saveConfirmed",
    "configSaveTimedOut",
    "unpackUint32ToBytes",
)


def extract_array_prop(source, prop_decl, const_name):
    start = source.index(prop_decl)
    lb = source.index("[", start)
    depth, end = 1, lb + 1
    while depth:
        depth += (source[end] == "[") - (source[end] == "]")
        end += 1
    return f"const {const_name} = " + source[lb:end] + ";\n"


def sample_config(mode, rng=None):
    cfg = {}
    for name, _ln, kind, default, _desc in gen_conf.PARAMS:
        k = kind[0]
        if mode == "default":
            cfg[name] = bool(default) if k == gen_conf.B else default
        elif mode == "min":
            if k == gen_conf.B:
                cfg[name] = False
            elif k == gen_conf.E:
                cfg[name] = 0
            elif k == gen_conf.I:
                cfg[name] = kind[1]
            elif k == gen_conf.F:
                cfg[name] = float(kind[1])
        elif mode == "max":
            if k == gen_conf.B:
                cfg[name] = True
            elif k == gen_conf.E:
                cfg[name] = len(kind[1]) - 1
            elif k == gen_conf.I:
                cfg[name] = kind[2]
            elif k == gen_conf.F:
                cfg[name] = float(kind[2])
        elif mode == "random":
            if k == gen_conf.B:
                cfg[name] = bool(rng.randint(0, 1))
            elif k == gen_conf.E:
                cfg[name] = rng.randint(0, len(kind[1]) - 1)
            elif k == gen_conf.I:
                cfg[name] = rng.randint(kind[1], kind[2])
            elif k == gen_conf.F:
                lo, hi = float(kind[1]), float(kind[2])
                cfg[name] = round(lo + rng.random() * (hi - lo), 4)
    return cfg


def build_node_harness():
    widgets_bool = [
        "ledEnabled", "bmsEnabled", "pubmoteEnabled", "ledOn", "ledHighbeamOn",
        "ledMallGrabEnabled", "ledBrakeLightEnabled", "ledStatusReversed",
        "ledFrontReversed", "ledRearReversed", "ledFootpadReversed",
        "bmsOverrideSOC", "bmsRS485Chip", "bmsChargeOnly", "ledShowBatteryCharging",
        "floatPkgSoc", "voltageCurveSoc", "logEnabled", "logAppendGnss",
        "humidityEnabled", "gnssEnabled", "lockEnabled",
    ]
    widgets_combo = [
        "bmsBackend", "hornButton", "ledModeStatus", "ledBrakeLightStyle",
        "ledStatusType", "ledStatusWhiteOutput", "ledStatusTiming", "ledStatusStripType",
        "ledFrontType", "ledFrontWhiteOutput", "ledFrontTiming", "ledFrontStripType", "ledFrontHighbeamMode",
        "ledRearType", "ledRearWhiteOutput", "ledRearTiming", "ledRearStripType", "ledRearHighbeamMode",
        "ledButtonStripType", "ledButtonTiming",
        "ledFootpadType", "ledFootpadWhiteOutput", "ledFootpadTiming", "ledFootpadStripType",
        "integrationSelector", "lockSensitivity", "lockVolume", "bmsType", "cellType", "gnssType", "gnssBaudCombo",
    ]
    widgets_num = [
        "ssbmsUartRxPin", "ssbmsUartTxPin", 
        "ledBrakeLightMinAmps", "ledBrakeLightHardAmps", "idleTimeout", "idleTimeoutShutoff",
        "ledBrightnessSlider", "ledBrightnessHighbeamSlider", "ledBrightnessIdleSlider",
        "ledBrightnessStatusSlider", "ledStatusPin", "ledStatusNum",
        "ledFrontPin", "ledFrontNum", "ledRearPin", "ledRearNum",
        "ledButtonPin", "ledFootpadPin", "ledFootpadNum",
        "bmsRs485DIPin", "bmsRs485ROPin", "bmsRs485DEREPin", "bmsWakeupPin",
        "ledLoopDelay", "bmsLoopDelay", "pubmoteLoopDelay", "canLoopFreq",
        "ledDimOnHighbeamRatioSlider", "ledFrontHighbeamPin", "ledRearHighbeamPin",
        "bmsBuffSize", "ledMaxBrightnessSlider", "logRate",
        "humiditySdaPin", "humiditySlcPin", "gnssRxPin", "gnssTxPin",
        "gnssUartNum", "gnssRateMs",
        "ledFrontHighbeamMin", "ledFrontHighbeamMax",
        "ledRearHighbeamMin", "ledRearHighbeamMax",
    ]
    slots = [
        "ledFrontHbPos0", "ledFrontHbPos1", "ledFrontHbPos2", "ledFrontHbPos3",
        "ledRearHbPos0", "ledRearHbPos1", "ledRearHbPos2", "ledRearHbPos3",
    ]

    lines = [
        "const assert = require('assert');",
        "let fakeNow = 10000;",
        "Date.now = () => fakeNow;",
        "let loadingConfig = false, loadedParams = {}, dirtyParams = {}, dirtyCount = 0, readConfig = false;",
        "let savingParams = null, pinConfigError = '', faConfigIndex = 1, ssbmsBleSelected = false;",
        "let configsSent = 0, toasts = 0, dialogs = 0;",
        "const mCommands = { customConfigSet() { configsSent++; } };",
        "const VescIf = { emitMessageDialog() { dialogs++; } };",
        "const saveTimeoutTimer = { running: false, restart() { this.running = true; }, stop() { this.running = false; } };",
        "let toneEdits = {}, savingTones = {}, tonesSent = [];",
        "function sendTone(...args) { tonesSent.push(args); }",
        "Object.defineProperty(globalThis, 'unsavedCount', { get: () => dirtyCount + Object.keys(toneEdits).length });",
        "Object.defineProperty(globalThis, 'saving', { get: () => !!savingParams || Object.keys(savingTones).length > 0 });",
        "function requireCustomConf() { return true; }",
        "function showSaveToast() { toasts++; }",
        "let savedLedEnabled = false, hasUnsavedLedHardwareChanges = false;",
        "let statusTimeout = false;",
        "let ledTryState = 0, ledTryActive = false, ledTryBrake = false, ledTrySecondsLeft = 0, ledTryLastSentMs = 0, ledTryPending = false;",
        "Object.defineProperty(globalThis, 'ledTryCanStart', { get() { return !statusTimeout && savedLedEnabled && !hasUnsavedLedHardwareChanges; } });",
        "Object.defineProperty(globalThis, 'ledTryDisabledReason', { get() {",
        "  return statusTimeout ? 'Connect to the board to try effects.'",
        "    : hasUnsavedLedHardwareChanges ? 'Save first to try'",
        "    : !savedLedEnabled ? 'Enable LEDs in Settings and save to try.' : '';",
        "} });",
        "const sentCodes = [];",
        "function sendCode(s) { sentCodes.push(s); }",
        "const ledTryThrottleTimer = { running: false, interval: 200, start() { this.running = true; }, stop() { this.running = false; }, fire() { if (!this.running) return; this.running = false; if (ledTryPending && ledTryActive) sendLedTryNow(); } };",
        "const ledTryCountdownTimer = { running: false, restart() { this.running = true; }, stop() { this.running = false; }, tick() { if (!this.running) return; if (!ledTryActive) { this.stop(); return; } if (ledTrySecondsLeft > 1) { ledTrySecondsLeft--; } else { stopLedTry(false); } } };",
        "let acceptTOS = false, ssbmsBleAddressA = 0, ssbmsBleAddressB = 0;",
        "let frontHbMode = 0, frontHbPos = [], frontHbMin = 0, frontHbMax = 1;",
        "let rearHbMode = 0, rearHbPos = [], rearHbMin = 0, rearHbMax = 1;",
        "let isPubmoteBle = false, isPubmotePaired = false, pubmoteMacDisplay = '';",
        "const gnssBaudOptions = [4800, 9600, 19200, 38400, 57600, 115200, 230400, 460800, 921600];",
        "let gnssBaudValue = 9600;",
        "let store = {};",
        "function resolveCustomConf() { return true; }",
        "const mCustomConf = {",
        "  hasParam(k) { return Object.prototype.hasOwnProperty.call(store, k); },",
        "  getParamBool(k) { return !!store[k]; },",
        "  getParamInt(k) { return store[k]; },",
        "  getParamDouble(k) { return store[k]; },",
        "  getParamEnum(k) { return store[k]; },",
        "  updateParamBool(k, v) { store[k] = !!v; },",
        "  updateParamInt(k, v) { store[k] = v; },",
        "  updateParamDouble(k, v) { store[k] = v; },",
        "  updateParamEnum(k, v) { store[k] = v; },",
        "};",
        "const light = () => ({ currentIndex: 0, colorValue: 0, hue: 0, sat: 0 });",
        "const scene = suffix => ({ suffix, front: light(), rear: light(), speed: 0 });",
        "const ledRiding = scene(''), ledIdle = scene('_idle'), ledStartup = scene('_startup');",
        "const ledFootpad = light(), ledButton = light();",
        "const ledScenes = [ledRiding, ledIdle, ledStartup];",
    ]
    for w in widgets_bool:
        lines.append(f"const {w} = {{ checked: false }};")
    for w in widgets_combo:
        lines.append(
            f"const {w} = {{ _idx: 0, editText: '', model: [], get currentIndex() {{ return this._idx; }},"
            f" set currentIndex(v) {{ this._idx = v; this.value = v; }}, value: 0 }};"
        )
    for w in widgets_num:
        lines.append(f"const {w} = {{ value: 0 }};")
    for s in slots:
        lines.append(f"const {s} = {{ text: '' }};")

    lines.append(extract_array_prop(QML, "readonly property var ledHardwareParamKeys: [", "ledHardwareParamKeys"))
    lines.append(extract_array_prop(QML, "readonly property var ledPatterns: [", "ledPatterns"))
    lines.append(extract_array_prop(QML, "property var stripPresets: [", "stripPresets"))
    for name in EXTRACTED_FUNCS:
        lines.append(function(QML, name))
    return "\n".join(lines) + "\n"


class UiConfigRoundtripTests(unittest.TestCase):
    def run_node(self, script):
        node = shutil.which("node") or shutil.which("node.exe")
        if not node and Path("/mnt/c/Program Files/nodejs/node.exe").exists():
            node = "/mnt/c/Program Files/nodejs/node.exe"
        if not node:
            self.skipTest("Requires Node.js")
        result = subprocess.run([node, "-"], input=script.encode("utf-8"), capture_output=True, timeout=60)
        self.assertEqual(result.returncode, 0, (result.stdout + result.stderr).decode("utf-8", errors="replace"))

    def test_load_save_preserves_all_params_defaults_extreme_and_random(self):
        rng = random.Random(20261231)
        datasets = [
            ("default", sample_config("default")),
            ("min", sample_config("min")),
            ("max", sample_config("max")),
        ] + [(f"random_{i}", sample_config("random", rng)) for i in range(10)]

        # Non-step valid values plus darker, off-preset, and black stored RGB colors
        tricky = sample_config("default")
        tricky["led_effect_speed"] = 113
        tricky["led_color_front"] = 0x408020  # darker green (V = 0.5)
        tricky["led_color_rear"] = 0x000000   # black (board displays as white, must not be rewritten)
        tricky["led_color_idle_rear"] = 0x123456 # arbitrary off-preset dark color
        tricky["led_brake_light_min_amps"] = -4.3
        tricky["log_rate"] = 12.75
        tricky["led_brightness"] = 0.333
        tricky["led_max_brightness"] = 0.777
        tricky["led_front_highbeam_min"] = 0.625
        tricky["led_front_highbeam_max"] = 0.875
        tricky["led_front_highbeam_pos"] = -65025
        tricky["led_button_timing"] = 3
        tricky["gnss_baud"] = 100000
        tricky["bms_rs485_chip"] = 3
        tricky["soc_type"] = 4
        tricky["cell_type"] = 9
        tricky["can_id"] = 42
        tricky["pubmote_secret_code"] = 987654321
        datasets.append(("tricky_valid", tricky))

        script = build_node_harness() + f"const datasets = {json.dumps(datasets)};\n" + """
for (const [label, initial] of datasets) {
    store = Object.assign({}, initial);
    applyConfigFromParams();
    assert.equal(dirtyCount, 0, label + ': dirtyCount after load');
    writeConfigToParams();
    const keys = Object.keys(initial);
    for (const k of keys) {
        assert.deepStrictEqual(store[k], initial[k], label + ' drifted on ' + k + ': got ' + store[k] + ', want ' + initial[k]);
    }
}

// Verify color conversion helpers preserve RGBW pure white at S=0% and round-trip full-strength hues
assert.equal(hsvToRgbInt(0, 0), 0xFFFFFF);
assert.equal(hsvToRgbInt(210, 0), 0xFFFFFF);
assert.equal(hsvToRgbInt(0, 100), 0xFF0000);
assert.equal(hsvToRgbInt(120, 100), 0x00FF00);
assert.equal(hsvToRgbInt(240, 100), 0x0000FF);
assert.equal(formatRgbHex(0x0040FF), '#0040FF');
assert.equal(formatRgbHex(0), '#000000');
const darkHsv = rgbToHsv(0x408020);
assert.equal(darkHsv.s, 75);
"""
        self.run_node(script)

    def test_changing_each_control_changes_only_its_param(self):
        base = sample_config("default")
        base["led_front_timing"] = 1
        base["led_rear_timing"] = 1
        base["led_status_timing"] = 1
        base["led_footpad_timing"] = 1
        base["led_button_timing"] = 1
        base["led_front_highbeam_mode"] = 2
        base["led_rear_highbeam_mode"] = 2
        base["led_front_num"] = 15
        base["led_rear_num"] = 14

        cases = [
            # Control tab live controls
            ("led_on", "ledOn.checked = false; markControlLive('led_on', false);", False),
            ("led_highbeam_on", "ledHighbeamOn.checked = false; markControlLive('led_highbeam_on', false);", False),
            ("led_brightness", "ledBrightnessSlider.value = 0.45; markControlLive('led_brightness', 0.45);", 0.45),
            ("led_brightness_idle", "ledBrightnessIdleSlider.value = 0.25; markControlLive('led_brightness_idle', 0.25);", 0.25),
            ("led_brightness_status", "ledBrightnessStatusSlider.value = 0.75; markControlLive('led_brightness_status', 0.75);", 0.75),
            ("led_brightness_highbeam", "ledBrightnessHighbeamSlider.value = 0.65; markControlLive('led_brightness_highbeam', 0.65);", 0.65),
            # Settings tab features & integration & SoC
            ("led_enabled", "ledEnabled.checked = true; markDirty('led_enabled', true);", True),
            ("pubmote_enabled", "pubmoteEnabled.checked = true; markDirty('pubmote_enabled', true);", True),
            ("bms_enabled", "bmsEnabled.checked = true; markDirty('bms_enabled', true);", True),
            ("log_enabled", "logEnabled.checked = true; markDirty('log_enabled', true);", True),
            ("humidity_enabled", "humidityEnabled.checked = true; markDirty('humidity_enabled', true);", True),
            ("gnss_enabled", "gnssEnabled.checked = true; markDirty('gnss_enabled', true);", True),
            ("lock_enabled", "lockEnabled.checked = true; markDirty('lock_enabled', true);", True),
            ("lock_sensitivity", "lockSensitivity.currentIndex = 2; markDirty('lock_sensitivity', 2);", 2),
            ("lock_volume", "lockVolume.currentIndex = 0; markDirty('lock_volume', 0);", 0),
            ("integration", "integrationSelector.currentIndex = 0; markDirty('integration', 0);", 0),
            ("can_loop_delay", "canLoopFreq.value = 50; markDirty('can_loop_delay', 50);", 50),
            ("soc_type", "voltageCurveSoc.checked = true; floatPkgSoc.checked = false; markDirty('soc_type', 1);", 1),
            ("cell_type", "cellType.currentIndex = 4; markDirty('cell_type', 4);", 4),
            # Lights Effects, Custom Colors & Behavior
            ("led_mode", "ledRiding.front.currentIndex = 3; markDirty('led_mode', 3);", 3),
            ("led_mode_rear", "ledRiding.rear.currentIndex = 12; markDirty('led_mode_rear', 12);", 12),
            ("led_color_front", "ledRiding.front.colorValue = 65535; markDirty('led_color_front', 65535);", 65535),
            ("led_color_rear", "ledRiding.rear.colorValue = 16738816; markDirty('led_color_rear', 16738816);", 16738816),
            ("led_effect_speed", "ledRiding.speed = 145; markDirty('led_effect_speed', 145);", 145),
            ("led_mode_idle", "ledIdle.front.currentIndex = 3; markDirty('led_mode_idle', 3);", 3),
            ("led_mode_idle_rear", "ledIdle.rear.currentIndex = 12; markDirty('led_mode_idle_rear', 12);", 12),
            ("led_color_idle_front", "ledIdle.front.colorValue = 65535; markDirty('led_color_idle_front', 65535);", 65535),
            ("led_color_idle_rear", "ledIdle.rear.colorValue = 16738816; markDirty('led_color_idle_rear', 16738816);", 16738816),
            ("led_effect_speed_idle", "ledIdle.speed = 145; markDirty('led_effect_speed_idle', 145);", 145),
            ("led_mode_startup", "ledStartup.front.currentIndex = 3; markDirty('led_mode_startup', 3);", 3),
            ("led_mode_startup_rear", "ledStartup.rear.currentIndex = 12; markDirty('led_mode_startup_rear', 12);", 12),
            ("led_color_startup_front", "ledStartup.front.colorValue = 65535; markDirty('led_color_startup_front', 65535);", 65535),
            ("led_color_startup_rear", "ledStartup.rear.colorValue = 16738816; markDirty('led_color_startup_rear', 16738816);", 16738816),
            ("led_effect_speed_startup", "ledStartup.speed = 145; markDirty('led_effect_speed_startup', 145);", 145),
            ("led_mode_footpad", "ledFootpad.currentIndex = 2; markDirty('led_mode_footpad', 2);", 2),
            ("led_color_footpad", "ledFootpad.colorValue = 255; markDirty('led_color_footpad', 255);", 255),
            ("led_mode_button", "ledButton.currentIndex = 1; markDirty('led_mode_button', 1);", 1),
            ("led_color_button", "ledButton.colorValue = 255; markDirty('led_color_button', 255);", 255),
            ("led_mode_status", "ledModeStatus.currentIndex = 1; markDirty('led_mode_status', 1);", 1),
            ("led_max_brightness", "ledMaxBrightnessSlider.value = 0.72; markDirty('led_max_brightness', 0.72);", 0.72),
            ("led_dim_on_highbeam_ratio", "ledDimOnHighbeamRatioSlider.value = 0.35; markDirty('led_dim_on_highbeam_ratio', 0.35);", 0.35),
            ("led_brake_light_enabled", "ledBrakeLightEnabled.checked = false; markDirty('led_brake_light_enabled', false);", False),
            ("led_brake_light_style", "ledBrakeLightStyle.currentIndex = 3; markDirty('led_brake_light_style', 3);", 3),
            ("led_brake_light_hard_amps", "ledBrakeLightHardAmps.value = -40; markDirty('led_brake_light_hard_amps', -40);", -40),
            ("led_brake_light_min_amps", "ledBrakeLightMinAmps.value = -8.5; markDirty('led_brake_light_min_amps', -8.5);", -8.5),
            ("led_mall_grab_enabled", "ledMallGrabEnabled.checked = false; markDirty('led_mall_grab_enabled', false);", False),
            ("led_show_battery_charging", "ledShowBatteryCharging.checked = false; markDirty('led_show_battery_charging', false);", False),
            ("idle_timeout", "idleTimeout.value = 15; markDirty('idle_timeout', 15);", 15),
            ("idle_timeout_shutoff", "idleTimeoutShutoff.value = 1800; markDirty('idle_timeout_shutoff', 1800);", 1800),
            ("led_loop_delay", "ledLoopDelay.value = 40; markDirty('led_loop_delay', 40);", 40),
            # Strips: Front
            ("led_front_pin", "ledFrontPin.value = 12; markDirty('led_front_pin', 12);", 12),
            ("led_front_num", "ledFrontNum.value = 24; markDirty('led_front_num', 24);", 24),
            ("led_front_type", "ledFrontType.currentIndex = 3; markDirty('led_front_type', 3);", 3),
            ("led_front_white_output", "ledFrontWhiteOutput.currentIndex = 1; markDirty('led_front_white_output', 1);", 1),
            ("led_front_reversed", "ledFrontReversed.checked = false; markDirty('led_front_reversed', false);", False),
            ("led_front_timing", "ledFrontTiming.currentIndex = 2; markDirty('led_front_timing', 3);", 3),
            ("led_front_highbeam_mode", "frontHbMode = 1; markDirty('led_front_highbeam_mode', 1);", 1),
            ("led_front_highbeam_pin", "ledFrontHighbeamPin.value = 14; markDirty('led_front_highbeam_pin', 14);", 14),
            ("led_front_highbeam_pos", "ledFrontHbPos0.text='2'; ledFrontHbPos1.text='7'; ledFrontHbPos2.text=''; ledFrontHbPos3.text=''; commitFrontHbSlots();", -63742),
            ("led_front_highbeam_min", "frontHbMin = 0.4; markDirty('led_front_highbeam_min', 0.4);", 0.4),
            ("led_front_highbeam_max", "frontHbMax = 0.9; markDirty('led_front_highbeam_max', 0.9);", 0.9),
            # Strips: Rear
            ("led_rear_pin", "ledRearPin.value = 13; markDirty('led_rear_pin', 13);", 13),
            ("led_rear_num", "ledRearNum.value = 22; markDirty('led_rear_num', 22);", 22),
            ("led_rear_type", "ledRearType.currentIndex = 1; markDirty('led_rear_type', 1);", 1),
            ("led_rear_white_output", "ledRearWhiteOutput.currentIndex = 2; markDirty('led_rear_white_output', 2);", 2),
            ("led_rear_reversed", "ledRearReversed.checked = false; markDirty('led_rear_reversed', false);", False),
            ("led_rear_timing", "ledRearTiming.currentIndex = 3; markDirty('led_rear_timing', 4);", 4),
            ("led_rear_highbeam_mode", "rearHbMode = 1; markDirty('led_rear_highbeam_mode', 1);", 1),
            ("led_rear_highbeam_pin", "ledRearHighbeamPin.value = 15; markDirty('led_rear_highbeam_pin', 15);", 15),
            ("led_rear_highbeam_pos", "ledRearHbPos0.text='1'; ledRearHbPos1.text='5'; ledRearHbPos2.text=''; ledRearHbPos3.text=''; commitRearHbSlots();", -64255),
            ("led_rear_highbeam_min", "rearHbMin = 0.3; markDirty('led_rear_highbeam_min', 0.3);", 0.3),
            ("led_rear_highbeam_max", "rearHbMax = 0.85; markDirty('led_rear_highbeam_max', 0.85);", 0.85),
            # Strips: Status, Footpad, Button
            ("led_status_pin", "ledStatusPin.value = 5; markDirty('led_status_pin', 5);", 5),
            ("led_status_num", "ledStatusNum.value = 12; markDirty('led_status_num', 12);", 12),
            ("led_status_type", "ledStatusType.currentIndex = 2; markDirty('led_status_type', 2);", 2),
            ("led_status_white_output", "ledStatusWhiteOutput.currentIndex = 1; markDirty('led_status_white_output', 1);", 1),
            ("led_status_reversed", "ledStatusReversed.checked = false; markDirty('led_status_reversed', false);", False),
            ("led_status_timing", "ledStatusTiming.currentIndex = 1; markDirty('led_status_timing', 2);", 2),
            ("led_footpad_pin", "ledFootpadPin.value = 18; markDirty('led_footpad_pin', 18);", 18),
            ("led_footpad_num", "ledFootpadNum.value = 16; markDirty('led_footpad_num', 16);", 16),
            ("led_footpad_type", "ledFootpadType.currentIndex = 3; markDirty('led_footpad_type', 3);", 3),
            ("led_footpad_white_output", "ledFootpadWhiteOutput.currentIndex = 2; markDirty('led_footpad_white_output', 2);", 2),
            ("led_footpad_reversed", "ledFootpadReversed.checked = true; markDirty('led_footpad_reversed', true);", True),
            ("led_footpad_timing", "ledFootpadTiming.currentIndex = 4; markDirty('led_footpad_timing', 5);", 5),
            ("led_button_pin", "ledButtonPin.value = 19; markDirty('led_button_pin', 19);", 19),
            ("led_button_timing", "ledButtonTiming.currentIndex = 2; markDirty('led_button_timing', 3);", 3),
            # Pubmote, BMS, Logging, Humidity, GNSS
            ("pubmote_loop_delay", "pubmoteLoopDelay.value = 60; markDirty('pubmote_loop_delay', 60);", 60),
            ("bms_backend", "bmsBackend.currentIndex = 3; markDirty('bms_backend', 3);", 3),
            ("ssbms_uart_rx_pin", "ssbmsUartRxPin.value = 4; markDirty('ssbms_uart_rx_pin', 4);", 4),
            ("ssbms_uart_tx_pin", "ssbmsUartTxPin.value = 5; markDirty('ssbms_uart_tx_pin', 5);", 5),
            ("bms_type", "bmsType.currentIndex = 2; markDirty('bms_type', 2);", 2),
            ("bms_rs485_chip", "bmsRS485Chip.checked = false; markDirty('bms_rs485_chip', 0);", 0),
            ("bms_rs485_ro_pin", "bmsRs485ROPin.value = 6; markDirty('bms_rs485_ro_pin', 6);", 6),
            ("bms_rs485_di_pin", "bmsRs485DIPin.value = 7; markDirty('bms_rs485_di_pin', 7);", 7),
            ("bms_rs485_dere_pin", "bmsRs485DEREPin.value = 9; markDirty('bms_rs485_dere_pin', 9);", 9),
            ("bms_wakeup_pin", "bmsWakeupPin.value = 10; markDirty('bms_wakeup_pin', 10);", 10),
            ("bms_override_soc", "bmsOverrideSOC.checked = true; markDirty('bms_override_soc', 1);", 1),
            ("bms_charge_only", "bmsChargeOnly.checked = true; markDirty('bms_charge_only', true);", True),
            ("bms_buff_size", "bmsBuffSize.value = 256; markDirty('bms_buff_size', 256);", 256),
            ("bms_loop_delay", "bmsLoopDelay.value = 20; markDirty('bms_loop_delay', 20);", 20),
            ("log_rate", "logRate.value = 0.5; markDirty('log_rate', 0.5);", 0.5),
            ("log_append_gnss", "logAppendGnss.checked = true; markDirty('log_append_gnss', true);", True),
            ("humidity_sda_pin", "humiditySdaPin.value = 20; markDirty('humidity_sda_pin', 20);", 20),
            ("humidity_slc_pin", "humiditySlcPin.value = 21; markDirty('humidity_slc_pin', 21);", 21),
            ("gnss_type", "gnssType.currentIndex = 1; markDirty('gnss_type', 1);", 1),
            ("gnss_rx_pin", "gnssRxPin.value = 14; markDirty('gnss_rx_pin', 14);", 14),
            ("gnss_tx_pin", "gnssTxPin.value = 15; markDirty('gnss_tx_pin', 15);", 15),
            ("gnss_uart_num", "gnssUartNum.value = 2; markDirty('gnss_uart_num', 2);", 2),
            ("gnss_rate_ms", "gnssRateMs.value = 1000; markDirty('gnss_rate_ms', 1000);", 1000),
            ("gnss_baud", "gnssBaudValue = 115200; markDirty('gnss_baud', 115200);", 115200),
        ]

        script = build_node_harness() + f"const base = {json.dumps(base)};\nconst cases = {json.dumps(cases)};\n" + """
for (const [key, code, expected] of cases) {
    store = Object.assign({}, base);
    applyConfigFromParams();
    eval(code);
    writeConfigToParams();
    for (const k of Object.keys(base)) {
        if (k === key) {
            assert.deepStrictEqual(store[k], expected, 'Changed ' + key + ' expected ' + expected + ', got ' + store[k]);
        } else {
            assert.deepStrictEqual(store[k], base[k], 'Changing ' + key + ' unexpectedly changed ' + k + ': ' + base[k] + ' -> ' + store[k]);
        }
    }
}

// Preset selection changes only the concrete strip hardware fields of that strip.
store = Object.assign({}, base);
applyConfigFromParams();
ledFrontStripType.currentIndex = 4; // JetFleet H4
updateFrontLEDSettings();
writeConfigToParams();
const expectedJetFleet = {
    led_front_num: 17, led_front_type: 0, led_front_highbeam_mode: 2,
    led_front_highbeam_pos: 319686659, led_front_highbeam_min: 0.6, led_front_highbeam_max: 0.8
};
for (const k of Object.keys(base)) {
    if (Object.prototype.hasOwnProperty.call(expectedJetFleet, k)) {
        assert.deepStrictEqual(store[k], expectedJetFleet[k], 'Preset field ' + k);
    } else {
        assert.deepStrictEqual(store[k], base[k], 'Preset unexpectedly changed ' + k);
    }
}
"""
        self.run_node(script)

    def test_led_try_command_throttle_stop_timeout_disconnect_and_gating(self):
        base = sample_config("default")
        base["led_enabled"] = True
        base["led_mode"] = 0
        base["led_mode_rear"] = 7
        base["led_mode_idle"] = 9
        base["led_mode_idle_rear"] = 9

        script = build_node_harness() + f"const base = {json.dumps(base)};\n" + """
const PFX = String.fromCharCode(102) + String.fromCharCode(1);
store = Object.assign({}, base);
applyConfigFromParams();
const snapBefore = Object.assign({}, store);

// 1. Exact decimal command format for Riding
ledTryState = 0;
assert.equal(ledTryCanStart, true);
assert.equal(sendLedTryNow(), true);
assert.equal(sentCodes.length, 1);
assert.equal(sentCodes[0], PFX + '(led-try 0 16777215 7 16711680 100 0 5 16777215 5 16777215 0)');
assert.equal(ledTryActive, true);
assert.equal(ledTrySecondsLeft, 10);
assert.equal(dirtyCount, 0, 'Try must never mark settings dirty');
assert.deepStrictEqual(store, snapBefore, 'Try must never write to config');

// 2. Resend throttle (~5/sec max, 200ms) + trailing flush + 10s countdown reset
ledTryCountdownTimer.tick();
ledTryCountdownTimer.tick();
assert.equal(ledTrySecondsLeft, 8);

fakeNow += 50; // within 200ms window
assert.equal(sceneName(ledScenes[0]), 'Solid / Rave');
ledRiding.speed = 135;
scheduleLedTryUpdate();
assert.equal(sentCodes.length, 1, 'throttled inside 200ms');
assert.equal(ledTryThrottleTimer.running, true);
assert.equal(ledTryThrottleTimer.interval, 150);

fakeNow += 60; // still within 200ms window, update front color
ledRiding.front.colorValue = 0x00FFFF; // 65535
scheduleLedTryUpdate();
assert.equal(sentCodes.length, 1, 'still throttled inside 200ms');

fakeNow += 90; // 200ms elapsed -> timer fires trailing flush with latest values
ledTryThrottleTimer.fire();
assert.equal(sentCodes.length, 2);
assert.equal(sentCodes[1], PFX + '(led-try 0 65535 7 16711680 135 0 5 16777215 5 16777215 0)');
assert.equal(ledTrySecondsLeft, 10, 'resend resets 10s countdown');

// 3. Switch to Idle state (Knight Rider = 9) after >= 200ms sends immediately
fakeNow += 250;
ledTryState = 1;
assert.equal(sceneName(ledScenes[1]), 'Knight Rider');
ledIdle.front.colorValue = 0x0040FF; // 16639
scheduleLedTryUpdate();
assert.equal(sentCodes.length, 3);
assert.equal(sentCodes[2], PFX + '(led-try 9 16639 9 16711680 100 0 5 16777215 5 16777215 0)');
ledTryBrake = true; ledBrakeLightStyle.currentIndex = 2;
assert.equal(buildLedTryCmd(), '(led-try 0 65535 7 16711680 135 1 5 16777215 5 16777215 2)');

// 4. Stop sends exact stop command and clears active state
stopLedTry(true);
assert.equal(sentCodes.length, 4);
assert.equal(sentCodes[3], PFX + '(led-try -1 0 0 0 0 0 0 0 0 0 0)');
assert.equal(ledTryActive, false);
assert.equal(ledTrySecondsLeft, 0);

// 5. End of 10 seconds resets button without sending stop
fakeNow += 300;
assert.equal(sendLedTryNow(), true);
assert.equal(sentCodes.length, 5);
for (let s = 0; s < 9; s++) {
    ledTryCountdownTimer.tick();
    assert.equal(ledTryActive, true);
    assert.equal(ledTrySecondsLeft, 9 - s);
}
ledTryCountdownTimer.tick(); // 10th second -> ends
assert.equal(ledTryActive, false);
assert.equal(ledTrySecondsLeft, 0);
assert.equal(sentCodes.length, 5, 'natural 10s end must not send stop');

// 6. Disconnect resets button without sending anything
fakeNow += 300;
assert.equal(sendLedTryNow(), true);
assert.equal(sentCodes.length, 6);
statusTimeout = true;
stopLedTry(false);
assert.equal(ledTryActive, false);
assert.equal(ledTrySecondsLeft, 0);
assert.equal(sentCodes.length, 6, 'disconnect must not send stop');
assert.equal(ledTryCanStart, false);
assert.match(ledTryDisabledReason, /Connect/i);

// 7. Gating: unsaved effect settings still allow Try; unsaved strip/enable changes say 'Save first to try'
statusTimeout = false;
markDirty('led_color_front', 0x00FF00);
assert.equal(ledTryCanStart, true, 'unsaved color/effect edits must allow Try');

markDirty('led_front_pin', 12);
assert.equal(ledTryCanStart, false);
assert.equal(ledTryDisabledReason, 'Save first to try');

// Saved LEDs disabled -> disabled with clear reason; toggling led_enabled unsaved -> 'Save first to try'
store = Object.assign({}, base, { led_enabled: false });
applyConfigFromParams();
assert.equal(ledTryCanStart, false);
assert.match(ledTryDisabledReason, /Enable LEDs/i);
markDirty('led_enabled', true);
assert.equal(ledTryCanStart, false);
assert.equal(ledTryDisabledReason, 'Save first to try');
"""
        self.run_node(script)

        # Verify disconnect handler and page close hooks exist in ui.qml.in
        self.assertIn("if (ledTryActive) stopLedTry(false)", QML)
        self.assertIn("Component.onDestruction", QML)
        self.assertIn("if (ledTryActive) stopLedTry(true)", QML)

    def test_copy_from_riding(self):
        self.run_node(build_node_harness() + f"const base = {json.dumps(sample_config('default'))};\n" + """
store = Object.assign({}, base, { led_mode: 3, led_mode_rear: 9, led_color_front: 0x123456, led_color_rear: 255,
                                  led_effect_speed: 60 });
applyConfigFromParams();
copyRidingTo(ledIdle);
const before = Object.assign({}, store);
writeConfigToParams();
assert.deepStrictEqual(store, Object.assign(before, { led_mode_idle: 3, led_mode_idle_rear: 9, led_color_idle_front: 0x123456,
    led_color_idle_rear: 255, led_effect_speed_idle: 60 }));
assert.equal(dirtyCount, 5);
""")

    def test_page_lists_the_patterns_of_the_board(self):
        lights = (ROOT / "fa_led/src/lights.rs").read_text(encoding="utf-8")
        count = int(re.search(r"PATTERNS: \[Show; (\d+)\]", lights)[1])
        self.assertEqual(len(gen_conf.LED_PATTERNS), count)
        self.run_node(build_node_harness() + f"assert.equal(ledPatterns.length, {count});")

    def test_save_counts_only_when_the_board_confirms_it(self):
        self.run_node(build_node_harness() + f"const base = {json.dumps(sample_config('default'))};\n" + """
store = Object.assign({}, base, { led_effect_speed: 100, led_mode_status: 0 });
applyConfigFromParams();
ledRiding.speed = 50; markDirty('led_effect_speed', 50);
ledModeStatus.currentIndex = 1; markDirty('led_mode_status', 1);

// No answer: nothing is lost and nothing counts as saved
performSaveConfig();
assert.deepEqual([configsSent, toasts, dirtyCount, saveTimeoutTimer.running], [1, 0, 2, true]);
configSaveTimedOut();
assert.deepEqual([toasts, dialogs, dirtyCount, savingParams], [0, 1, 2, null]);
configSaveConfirmed(); // too late, or for another save
assert.deepEqual([toasts, dirtyCount], [0, 2]);

// Confirmed; set back to the old value meanwhile, which is a new change
performSaveConfig();
assert.equal(store.led_effect_speed, 50);
ledRiding.speed = 100; markDirty('led_effect_speed', 100);
configSaveConfirmed();
assert.deepEqual([toasts, dirtyCount, saveTimeoutTimer.running], [1, 1, false]);
assert.deepEqual([loadedParams.led_effect_speed, loadedParams.led_mode_status], [50, 1]);
performSaveConfig();
configSaveConfirmed();
assert.deepEqual([store.led_effect_speed, dirtyCount], [100, 0]);

// Tones alone do not write the config, also not when its pins are wrong
configsSent = toasts = dialogs = 0;
const horn = { name: 'a', events: [0, 63, 60], volume: 3 };
toneEdits = { 0: horn, 1: null };
pinConfigError = 'wrong';
performSaveConfig();
assert.deepEqual([configsSent, tonesSent, saving], [0, [[1, 0, horn, 3], [1, 1, null, 0]], true]);
configSaveTimedOut();
assert.deepEqual([dialogs, unsavedCount, saving], [1, 2, false]);

// Both: it is saved when both are confirmed
pinConfigError = '';
markDirty('led_effect_speed', 50);
performSaveConfig();
assert.equal(configsSent, 1);
configSaveConfirmed();
assert.deepEqual([toasts, saving], [0, true]);
toneEdits = {}; savingTones = {};
saveConfirmed();
assert.deepEqual([toasts, saveTimeoutTimer.running, unsavedCount], [1, false, 0]);

// Discard, or a new config from the board
toneEdits = { 1: null };
applyConfigFromParams();
assert.equal(unsavedCount, 0);
""")
        self.assertIn("function onCustomConfigAckReceived(confId) { configSaveConfirmed() }", QML)

    def test_save_requires_tos_acceptance_before_writing(self):
        self.assertIn("pendingSaveAfterTos = true", QML)
        self.assertIn("termsPopup.open()", QML)
        self.assertIn("if (pendingSaveAfterTos)", QML)
        self.assertIn("pendingSaveAfterTos = false", QML)
        save_block = QML[QML.index("id: saveConfigBtn"):QML.index("id: optionsButton")]
        self.assertIn("if (owBmsEnabled && !acceptTOS)", save_block)
        self.assertIn("return", save_block)


if __name__ == "__main__":
    unittest.main()

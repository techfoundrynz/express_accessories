"""The Updates dialog: which package it takes, what it refuses, and where it writes."""
import hashlib
import json
from pathlib import Path
import shutil
import struct
import subprocess
import unittest
import zlib

from test_boot_ui import function

ROOT = Path(__file__).resolve().parents[1]
QML = (ROOT / "ui.qml.in").read_text(encoding="utf-8")
FUNCTIONS = ("compareVersions", "choosePackage", "parseReleases", "sha256", "inflateStart", "settingsFormat",
             "checkPackage", "updateGet", "stopUpdateRequest", "loadReleases", "downloadUpdate", "updateProblem",
             "updateWarning", "startUpdate", "askChip", "applyChip")

SETUP = '''
const assert = require('assert');
const EXPRESS = 'ee', OTHER_EXPRESS = 'ef', MOTOR = '11';
function signal() {
    const slots = [];
    return { connect(f) { slots.push(f); }, disconnect(f) { slots.splice(slots.indexOf(f), 1); },
             emit(...a) { slots.slice().forEach((f) => f(...a)); }, slots };
}
// What each device received. The Express is CAN device 36 of the motor controller.
let written, local, connected, fwRx, lastDevice, ignoring, sendCan, canId, dialogs;
const devices = { local() { return local; }, can(id) { return id === 36 ? EXPRESS : null; } };
const target = () => !connected ? null : sendCan ? devices.can(canId) : devices.local();
const params = (id) => ({ hwTypeStr: () => id && id !== MOTOR ? 'Custom Module' : 'VESC', uuid: id || '' });
const mCommands = {
    lispSendReplCmd(text) { asked.push(text); },
    eraseQmluiResReceived: signal(), writeQmluiResReceived: signal(), lispEraseCodeRx: signal(), lispWriteCodeRx: signal(),
    getSendCan: () => sendCan, getCanSendId: () => canId,
    setSendCan(on, id) { sendCan = on; if (id >= 0) canId = id; },
};
const VescIf = {
    portConnectedChanged: signal(), isPortConnected: () => connected, fwRx: () => fwRx,
    getLastFwRxParams: () => params(lastDevice), isIgnoringCanChanges: () => ignoring,
    ignoreCanChange(on) { ignoring = on; }, emitMessageDialog(title, text, good) { dialogs.push([text, good]); },
};
let liveDevice = () => target();
const Utility = { uuid2Str: (uuid) => uuid, getFwVersionBlocking: () => params(liveDevice()) };

// CodeLoader sends every block to the device that is selected at that moment, and
// other events run while it waits for each answer.
let during, progressName, imports;
function makeLoader() {
    return {
        lispUploadProgress: signal(), [progressName]: signal(), aborted: false,
        setVesc(vesc) { assert.equal(vesc, VescIf); }, abortDownloadUpload() { this.aborted = true; },
        installVescPackage(data) {
            const blocks = [['eraseQmluiResReceived'], ['writeQmluiResReceived'], ['lispEraseCodeRx']]
                .concat(Array(6).fill(['lispWriteCodeRx']));
            for (let i = 0; i < blocks.length && !this.aborted; i++) {
                const to = target();
                written.push(to);
                during(i);
                if (!connected || !to) return false;
                mCommands[blocks[i]].emit(true, 0);
                this[progressName].emit(i + 1, blocks.length);
            }
            return !this.aborted;
        },
    };
}
let runners = [];
const Qt = { platform: { os: 'windows' }, createQmlObject(source, parent) {
    if (!imports) throw new Error('module "Vedder.vesc.codeloader" is not installed');
    assert.equal(parent, VescIf);  // Not the page, which can be closed meanwhile
    const runner = { triggered: signal(), progress: 0, loader: makeLoader(), started: 0, destroyed: false,
        guard: { triggered: signal(), start() { this.on = true; }, stop() { this.on = false; } },
        start() { this.started++; }, destroy() { this.destroyed = true; installer = null; } };
    runners.push(runner);
    return runner;
} };

// Requests are answered by hand
let requests = [];
class XMLHttpRequest {
    constructor() { this.readyState = 0; this.status = 0; requests.push(this); }
    open(method, url) { assert.equal(method, 'GET'); this.url = url; }
    send(body) { assert.equal(body, undefined); this.sent = true; }  // Nothing about the user or the board
    setRequestHeader() { assert.fail('No extra headers'); }
    getResponseHeader(name) { return (this.headers || {})[name] || ''; }
    abort() { this.aborted = true; this.answer(0); }
    answer(status, body, headers) {
        Object.assign(this, { status, headers, readyState: 4, responseText: body, response: body });
        this.onreadystatechange();
    }
}
XMLHttpRequest.DONE = 4;
const updateTimeout = { restart() { this.running = true; }, stop() { this.running = false; } };

const container = {}, releasesUrl = 'https://github.com/techfoundrynz/express_accessories/releases';
let installedVersion = '4.5.0', aboutMd = 'Settings format: cd643667', pageDevice, updateChip, askedChip, asked, statusTimeout, gnssFix, gnssSpeed;
let updateList, updatePick, updateData, updateFormat, updateBusy, updateError, updateRequest, installer;
function reset() {
    written = []; local = EXPRESS; connected = fwRx = true; lastDevice = pageDevice = EXPRESS; ignoring = false;
    sendCan = false; canId = -1; dialogs = []; during = () => {}; progressName = 'pkgInstallProgress'; imports = true;
    liveDevice = () => target(); runners = []; requests = [];
    updateChip = 'esp32s3'; askedChip = ''; asked = []; statusTimeout = gnssFix = false; gnssSpeed = 0;
    updateList = []; updatePick = updateData = updateRequest = installer = null; updateFormat = updateBusy = updateError = '';
}
reset();
'''


def package(name="Float Accessories", version="4.6.0", about="- Settings format: cd643667\n", magic=b"VESC Packet", level=9):
    raw = magic + b"\0"
    fields = [("name", name), ("description_md", f"# About\n{'text ' * 900}\n- Version: {version}\n{about}"),
              ("lispData", "(print 1)" * 9000)]
    for key, value in fields:
        raw += key.encode() + b"\0" + struct.pack(">I", len(value)) + value.encode()
    return struct.pack(">I", len(raw)) + zlib.compress(raw, level)


def release(tag, *names, data=b"", **extra):
    digest = "sha256:" + hashlib.sha256(data).hexdigest()
    return {"tag_name": tag, "draft": False, "prerelease": True, "created_at": "2026-12-29T09:53:20Z", "body": "- Notes\r\n",
            "assets": [{"name": name, "size": len(data), "digest": digest, "browser_download_url": "https://github.com/" + name}
                       for name in names]} | extra


def packages(version, chips=("esp32", "esp32c3", "esp32c6", "esp32s3", "esp32s31")):
    return [f"float_accessories-{version}.vescpkg"] + [f"float_accessories_{chip}-{version}.vescpkg" for chip in chips]


class UpdateUiTests(unittest.TestCase):
    def run_js(self, program, **data):
        node = shutil.which("node") or shutil.which("node.exe")
        if not node:
            self.skipTest("Requires Node.js")
        values = "".join(f"const {name} = {json.dumps(value)};\n" for name, value in data.items())
        source = SETUP + "\n".join(function(QML, name) for name in FUNCTIONS) + "\n" + values + program
        result = subprocess.run([node, "-"], input=source.encode(), capture_output=True, timeout=60)
        self.assertEqual(result.returncode, 0, (result.stdout + result.stderr).decode(errors="replace"))

    def test_list_has_only_our_releases_newest_first(self):
        releases = [release("float_accessories-v4.9.0", *packages("4.9.0")), release("esp_led_strip-v9.0.0", "x"),
                    release("float_accessories-v4.10.0", *packages("4.10.0"), prerelease=False, body=None),
                    release("float_accessories-v5.0.0", *packages("5.0.0"), draft=True),
                    release("float_accessories-v4.1.0", *packages("4.1.0", ())), release("float_accessories-vnext", "x")]
        self.run_js('''
const list = parseReleases(text);
assert.deepEqual(list.map((r) => r.version), ['4.10.0', '4.9.0', '4.1.0']);
assert.deepEqual(list.map((r) => r.prerelease), [false, true, true]);
assert.deepEqual([list[0].notes, list[1].notes, list[1].date], ['', '- Notes', '2026-12-29']);
''', text=json.dumps(releases))

    def test_choice_of_package(self):
        names = lambda *args: [{"name": name} for name in packages(*args)]
        self.run_js('''
const pick = (assets, version, chip) => (choosePackage(assets, version, chip) || { name: null }).name;
assert.equal(pick(current, '4.6.0', 'esp32s3'), 'float_accessories_esp32s3-4.6.0.vescpkg');
assert.equal(pick(current, '4.6.0', 'esp32'), 'float_accessories_esp32-4.6.0.vescpkg');
// Not the universal one while the chip is unknown, as it can be too large
assert.equal(pick(current, '4.6.0', ''), null);
assert.equal(pick(old, '4.1.0', ''), null);
assert.equal(pick(current, '4.6.0', 'esp32p4'), null);
// Before there was one for each chip
assert.equal(pick(old, '4.1.0', 'esp32c3'), 'float_accessories-4.1.0.vescpkg');
assert.equal(pick(old, '4.1.0', 'esp32'), null);
assert.equal(pick(old, '4.1.0', 'esp32s31'), null);
assert.equal(pick([], '4.1.0', ''), null);
''', current=names("4.6.0"), old=names("4.1.0", ()))

    def test_chip_is_asked_when_the_package_does_not_run(self):
        self.run_js('''
askChip();
assert.deepEqual(asked, ["(str-merge \\"fa-chip \\" (sysinfo 'hw-target))"]);
applyChip('> "ESP32S3"');
applyChip('In: (str-merge "fa-chip " (sysinfo (quote hw-target)))');  // An error message
assert.equal(askedChip, '');
applyChip('> "fa-chip esp32s3"');
assert.equal(askedChip, 'esp32s3');
asked = []; lastDevice = MOTOR;
askChip();
assert.deepEqual(asked, []);  // Another device is selected
''')
        self.assertIn('readonly property string updateChip: gpioTarget || askedChip', QML)
        self.assertIn("running: updateDialog.visible && !updateChip && !installer", QML)

    def test_download_is_checked(self):
        cases = {"good": package(), "stored": package(level=0), "other": package(name="Refloat"),
                 "version": package(version="4.5.9"), "magic": package(magic=b"Something"),
                 "text": b"<html>Not found</html>" * 9, "nothing": b""}
        self.run_js('''
for (const [name, [hex, digest]] of Object.entries(cases)) {
    const bytes = new Uint8Array(Buffer.from(hex, 'hex'));
    assert.equal(sha256(bytes), digest, name);
    const check = (asset) => checkPackage(bytes, Object.assign({ size: bytes.length, digest: 'sha256:' + digest }, asset), '4.6.0');
    if (name === 'good' || name === 'stored') {
        assert.equal(check({}), 'cd643667');
        assert.equal(check({ digest: null }), 'cd643667');  // GitHub has none for old files
        assert.throws(() => check({ size: bytes.length + 1 }), /incomplete/);
        assert.throws(() => check({ digest: 'sha256:' + '0'.repeat(64) }), /damaged/);
        assert.throws(() => checkPackage(bytes.slice(0, 40), { size: 40 }, '4.6.0'), /not Float Accessories/);
    } else {
        assert.throws(() => check({}), /not Float Accessories 4\\.6\\.0/, name);
    }
}
''', cases={name: [data.hex(), hashlib.sha256(data).hexdigest()] for name, data in cases.items()})

    def test_hash_and_inflate_edge_cases(self):
        texts = [bytes(range(256)) * 3, b"a" * 5000, b"", b"abcabcabd" * 700]
        cases = []
        for text in texts:
            for size in (0, 55, 56, 63, 64, 65, len(text)):
                part = text[:size]
                for strategy in (zlib.Z_DEFAULT_STRATEGY, zlib.Z_FIXED, zlib.Z_HUFFMAN_ONLY):
                    packer = zlib.compressobj(9, zlib.DEFLATED, 15, 9, strategy)
                    cases.append([part.hex(), hashlib.sha256(part).hexdigest(), (packer.compress(part) + packer.flush()).hex()])
        self.run_js('''
for (const [hex, digest, packed] of cases) {
    const bytes = Buffer.from(hex, 'hex');
    assert.equal(sha256(new Uint8Array(bytes)), digest);
    assert.equal(inflateStart(new Uint8Array(Buffer.from(packed, 'hex')), 1e6), bytes.toString('latin1'));
}
''', cases=cases)

    def test_settings_message(self):
        self.run_js('''
const warning = (version, about) => {
    updatePick = { version };
    updateFormat = settingsFormat(version, about || '');
    return updateWarning();
};
assert(/are kept/.test(warning('4.6.0', 'Settings format: cd643667')));
assert(/are kept/.test(warning('4.4.1')));
assert(/back to the defaults.*pairing.*Save XML/.test(warning('4.6.0', 'Settings format: 00000001')));
assert(/back to the defaults/.test(warning('4.6.0')));  // Unknown is never promised
assert(/back to the defaults.*Save XML/.test(warning('4.1.0')));
const old = warning('3.3.0');  // It has no settings page to load the file with
assert(/back to the defaults/.test(old) && !/Save XML/.test(old));
for (const version of ['4.6.0', '4.1.0']) assert(/lights and the remote stop/.test(warning(version)) && /Do not ride/.test(warning(version)));
assert(/has no Updates page/.test(warning('4.4.1')) && !/has no Updates page/.test(warning('4.4.2')));
aboutMd = '';  // A build without the format
installedVersion = '9.9.9';
assert(/back to the defaults/.test(warning('4.6.0')));
''')

    def test_requests_and_their_errors(self):
        data = package()
        self.run_js('''
const bytes = Uint8Array.from(Buffer.from(hex, 'hex')).buffer;
const fail = (status, headers) => { loadReleases(); assert(updateBusy); requests.pop().answer(status, 'x', headers); assert.equal(updateBusy, ''); return updateError; };
assert(/Check the internet connection/.test(fail(0)) && !/Android/.test(updateError));
Qt.platform.os = 'android';
assert(/Android.*VESC Tool 8\\.00/.test(fail(0)));
assert(/60 requests an hour/.test(fail(403, { 'x-ratelimit-remaining': '0' })));
assert(/60 requests an hour/.test(fail(429)));
assert(/error 403/.test(fail(403)));
assert(/error 500/.test(fail(500)));
assert(/no list/.test(fail(200)));
loadReleases(); requests.pop().answer(200, '[]');
assert(/no list/.test(updateError));

loadReleases();
assert.equal(updateError, '');
assert.equal(requests[0].url, 'https://api.github.com/repos/techfoundrynz/express_accessories/releases?per_page=100');
requests.pop().answer(200, text);
assert.equal(updateError, '');
updatePick = updateList[0];

const download = (status, body) => { updateData = null; downloadUpdate(); const r = requests.pop(); assert.equal(r.responseType, 'arraybuffer'); r.answer(status, body); };
download(404);
assert(/error 404/.test(updateError) && !updateData);
download(200, bytes.slice(0, bytes.byteLength - 1));
assert(/incomplete. Nothing was installed/.test(updateError) && !updateData);
const damaged = bytes.slice(0);
new Uint8Array(damaged)[100] ^= 1;
download(200, damaged);
assert(/damaged/.test(updateError) && !updateData);
download(200, bytes);
assert.equal(updateError, '');
assert.equal(updateData, bytes);
assert.equal(updateFormat, 'cd643667');

// An answer after the dialog was closed changes nothing
updateData = null;
downloadUpdate();
stopUpdateRequest();
const late = requests.pop();
assert(late.aborted && !updateTimeout.running);
late.answer(200, bytes);
assert.equal(updateData, null);
// A download alone never starts an install
assert.equal(runners.length, 0);
assert.deepEqual(written, []);
''', hex=data.hex(), text=json.dumps([release("float_accessories-v4.6.0", *packages("4.6.0"), data=data)]))

    def test_nothing_is_written_when_it_is_not_safe(self):
        self.run_js('''
function refused(change, reason) {
    reset();
    updatePick = { version: '4.6.0', assets: [] };
    updateData = 'package';
    change();
    startUpdate();
    assert(reason.test(updateError), updateError);
    assert.equal(runners.length, 0);
    downloadUpdate();
    assert.equal(requests.length, 0);
}
refused(() => { connected = false; }, /Not connected/);
refused(() => { fwRx = false; }, /Not connected/);
refused(() => { lastDevice = MOTOR; }, /not a VESC Express/);
refused(() => { pageDevice = 'dd'; }, /Another device/);
refused(() => { pageDevice = ''; }, /Another device/);
refused(() => { ignoring = true; }, /busy/);
refused(() => { gnssFix = true; gnssSpeed = 3; }, /moving/);
reset(); updatePick = { version: '4.6.0' }; updateData = 'package'; imports = false;
startUpdate();
assert(/cannot install/.test(updateError) && !installer && !ignoring);
reset(); updatePick = { version: '4.6.0' };
startUpdate();  // Nothing was downloaded
assert.equal(runners.length, 0);
''')

    def test_install_only_ever_writes_to_the_express(self):
        self.run_js('''
const slots = () => ['eraseQmluiResReceived', 'writeQmluiResReceived', 'lispEraseCodeRx', 'lispWriteCodeRx']
    .reduce((n, name) => n + mCommands[name].slots.length, VescIf.portConnectedChanged.slots.length);
function install(setup) {
    reset();
    updatePick = { version: '4.6.0' };
    updateData = 'package';
    setup();
    startUpdate();
    startUpdate();  // A second start does nothing
    assert.deepEqual([runners.length, runners[0].started, updateError], [1, 1, '']);
    assert(ignoring);  // VESC Tool does not close the page for a change of the CAN device
    assert.deepEqual(written, []);
    // The page can be gone from here on
    updatePick = updateData = pageDevice = null;
    runners[0].triggered.emit();
    assert(!ignoring && !installer && runners[0].destroyed && !runners[0].guard.on);
    assert.equal(slots(), 0);
    assert.equal(dialogs.length, 1);
    assert(!written.includes(MOTOR));
    return dialogs[0];
}
const overCan = () => { local = MOTOR; sendCan = true; canId = 36; };
const complete = ([text, good]) => good && /4\\.6\\.0 is installed/.test(text);
const incomplete = ([text, good]) => !good && /not installed completely.*install a package file/.test(text);
const refused = ([text, good]) => !good && /Nothing was installed/.test(text) && !written.length;

assert(complete(install(() => {})));
assert.equal(written.length, 9);
assert(complete(install(overCan)));
assert.deepEqual([written.length, sendCan, canId], [9, true, 36]);
assert(complete(install(() => { progressName = 'lispUploadProgress'; })));  // Before VESC Tool 8.00

// The user selects the motor controller while VESC Tool waits for each answer
assert(complete(install(() => { overCan(); during = () => { sendCan = false; }; })));
assert.deepEqual([written.length, sendCan, canId], [9, true, 36]);
assert(complete(install(() => { overCan(); during = () => { canId = 40; }; })));

// Without an answer VESC Tool sends the block again, so a timer restores it too
reset(); updatePick = { version: '4.6.0' }; updateData = 'package'; overCan();
startUpdate();
during = (i) => { if (i === 3) { sendCan = false; runners[0].guard.triggered.emit(); assert.equal(target(), EXPRESS); } };
runners[0].triggered.emit();
assert(complete(dialogs[0]));

// Selected just before the start, when VESC Tool still knows the Express as the last device
assert(refused(install(() => { overCan(); sendCan = false; })));
assert(refused(install(() => { liveDevice = () => null; })));
assert(refused(install(() => { liveDevice = () => OTHER_EXPRESS; })));

// The connection breaks, and the next one is to a motor controller
assert(incomplete(install(() => { during = (i) => { if (i === 5) connected = false; }; })));
assert(incomplete(install(() => { overCan(); during = (i) => {
    if (i !== 5) return;
    connected = false; VescIf.portConnectedChanged.emit();
    connected = true; local = MOTOR;
}; })));
assert.equal(sendCan, false);  // CAN device 36 can be something else there
assert(runners[0].loader.aborted);
''')

    def test_the_dialog_asks_first(self):
        # No request before the dialog is opened, and no install without the second button
        self.assertEqual(QML.count("loadReleases()"), 3)
        self.assertEqual(QML.count("downloadUpdate()"), 2)
        self.assertEqual(QML.count("startUpdate()"), 2)
        self.assertIn("if (updateData) startUpdate()", QML)
        self.assertIn('text: updateData ? "Install now"', QML)
        self.assertIn("closePolicy: installer ? Popup.NoAutoClose", QML)
        self.assertIn("if (installer) return", function(QML, "sendCode"))


if __name__ == "__main__":
    unittest.main()

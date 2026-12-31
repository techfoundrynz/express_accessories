"""The Tones page: what it makes of a MIDI file, and how the library and the board stay together."""
import json
from pathlib import Path
import re
import shutil
import struct
import subprocess
import unittest

from test_boot_ui import function

ROOT = Path(__file__).resolve().parents[1]
QML = (ROOT / "ui.qml.in").read_text(encoding="utf-8")
NAMES = ("makeTonePresets", "parseMidi", "toneEvents", "moveTonePart", "fitTone", "toneTime", "toneSummary", "validTone",
         "loadToneLibrary", "setToneLibrary", "findTone", "addTone", "savedTone", "sameTone", "usesTone", "editTone", "applyBoardTone", "sendTone", "playTone", "openMidi")

SETUP = '''
const assert = require('assert');
const plain = (value) => JSON.parse(JSON.stringify(value));
let toneLibrary = [], boardTones = [null, null], boardTonesRead = [false, false], tonePlaying = '', toneImport = null;
let toneEdits = {}, savingTones = {}, saved = 0, statusTimeout = false;
const saveConfirmed = () => { if (!Object.keys(savingTones).length) saved++; };
let installer = null, sent = [], dialogs = [], files = {};
const toneSettings = { tones: '[]' }, toneImportName = {}, toneImportStart = { from: 0, to: 59500 }, toneImportEnd = { from: 500, to: 60000 };
const toneImportDialog = { opened: 0, open() { this.opened++; } };
const tonePlayTimer = { restart() { this.running = true; }, stop() { this.running = false; } };
const mCommands = { sendCustomAppData(buffer) { sent.push(Array.from(new Uint8Array(buffer))); } };
const VescIf = { emitMessageDialog(title, text) { dialogs.push(text); } };
const Qt = { platform: { os: 'linux' } };
const Utility = { readAllFromFile: (path) => new Uint8Array(files[path] || []).buffer };
// What the motor plays: [ms, voice, key] for each start, [ms, voice] for each end
function heard(events) {
    let at = 0; const on = {}, out = [];
    for (let i = 0; i < events.length; i += 3) {
        at += events[i] * 10;
        const voice = events[i + 1] >> 6, level = events[i + 1] & 63, key = events[i + 2];
        assert(events[i] <= 255 && key < 128 && voice < 3);
        if (level && on[voice] !== key) out.push([at, voice, key]);
        if (!level && on[voice]) out.push([at, voice]);
        on[voice] = level ? key : 0;
    }
    assert(!Object.values(on).some(Boolean), 'It ends in silence');
    return out;
}
const note = (at, end, key, level) => ({ at, end, key, level: level || 1 });
'''


def var_len(value):
    out = [value & 127]
    while value := value >> 7:
        out.insert(0, value & 127 | 128)
    return bytes(out)


def midi(*tracks, division=480, extra=b""):
    data = b"MThd" + struct.pack(">IHHH", 6, 1, len(tracks), division) + extra
    for events in tracks:
        body = b"".join(var_len(delta) + bytes(event) for delta, event in events) + b"\0\xff\x2f\0"
        data += b"MTrk" + struct.pack(">I", len(body)) + body
    return list(data)


class TonesUiTests(unittest.TestCase):
    def run_js(self, program, **data):
        node = shutil.which("node") or shutil.which("node.exe")
        if not node:
            self.skipTest("Requires Node.js")
        numbers = "".join(f"const {name} = {value};\n" for name, value in
                          re.findall(r"readonly property int (toneM(?:ax|in)\w+): (\d+)", QML))
        values = "".join(f"const {name} = {json.dumps(value)};\n" for name, value in data.items())
        source = (SETUP + numbers + values + "\n".join(function(QML, name) for name in NAMES)
                  + "\nconst tonePresets = makeTonePresets();\n"
                  + "Object.defineProperty(globalThis, 'toneCatalog', { get: () => tonePresets.concat(toneLibrary) });\n" + program)
        result = subprocess.run([node, "-"], input=source.encode(), capture_output=True, timeout=60)
        self.assertEqual(result.returncode, 0, (result.stdout + result.stderr).decode(errors="replace"))

    def test_reads_midi(self):
        song = midi(
            [(0, [0xFF, 0x51, 3, 0x07, 0xA1, 0x20]), (960, [0xFF, 0x51, 3, 0x0F, 0x42, 0x40])],  # 120, then 60 per minute
            [(480, [0x90, 60, 100]), (240, [60, 0]), (0, [64, 50]), (240, [0x80, 64, 0]),  # Running status, and 0 is an end
             (0, [0xF0, 2, 1, 0xF7]), (0, [0xC0, 5]), (0, [0xE0, 0, 64]),
             (0, [0x99, 36, 127]), (480, [0x90, 67, 100]), (480, [0xB0, 1, 1])],           # A drum, and a note without an end
            extra=b"Junk\0\0\0\2ab")
        self.run_js('''
const got = parseMidi(song);
assert.deepEqual(plain(got.map((n) => [n.at, n.end, n.key, n.level])),
    [[0, 250, 60, 1], [250, 500, 64, 0.5], [1500, 2500, 67, 1]]);
assert.deepEqual(plain(parseMidi(frames).map((n) => [n.at, n.end])), [[0, 1000]]);
for (const bad of [[], [1, 2, 3], song.slice(0, 40), song.slice(0, 14), drums]) assert.throws(() => parseMidi(bad), /MIDI/);
''', song=song, frames=midi([(0, [0x90, 60, 9]), (1000, [0x80, 60, 0])], division=0xE728),
            drums=midi([(0, [0x99, 60, 9]), (1000, [0x89, 60, 0])]))

    def test_makes_events_for_the_motor(self):
        self.run_js('''
// Another key needs no silence between, the same one does. A rest and the end are silent.
assert.deepEqual(heard(toneEvents([note(0, 100, 60), note(100, 200, 62), note(200, 300, 62), note(400, 500, 64)], 0, 600, 1)),
    [[0, 0, 60], [100, 0, 62], [180, 0], [200, 0, 62], [300, 0], [400, 0, 64], [500, 0]]);
// Three voices at most, and the highest notes win
const chord = [note(0, 500, 60), note(0, 500, 64), note(0, 500, 67), note(0, 500, 72), note(100, 200, 79), note(110, 200, 50)];
assert.deepEqual(heard(toneEvents(chord, 0, 500, 3)).filter((e) => e.length === 3), [[0, 2, 72], [0, 1, 67], [0, 0, 64], [100, 0, 79]]);
assert.deepEqual(heard(toneEvents(chord, 0, 500, 1)), [[0, 0, 72], [100, 0, 79], [200, 0]]);
// A part from the middle, long waits, and times that do not drift
assert.deepEqual(heard(toneEvents([note(0, 1000, 60), note(6000, 6100, 62)], 500, 9000, 1)), [[0, 0, 60], [500, 0], [5500, 0, 62], [5600, 0]]);
assert.equal(toneTime(toneEvents([note(0, 1000, 60), note(6000, 6100, 62)], 500, 9000, 1)), 8500);
const steady = Array.from({ length: 90 }, (_, i) => note(i * 104.4, i * 104.4 + 50, 60 + i % 2));
heard(toneEvents(steady, 0, 10000, 1)).filter((e) => e.length === 3).forEach((e, i) => assert(Math.abs(e[0] - i * 104.4) <= 5));
// It always fits: fewer voices first, then less time
const fit = (notes, from, to) => { const r = fitTone(notes, from || 0, to || 60000); assert(validTone({ name: 'x', events: r.events })); heard(r.events);
    return [r.voices, toneTime(r.events), r.cut]; };
assert.deepEqual(fit([note(0, 500, 60)]), [3, 500, false]);
assert.deepEqual(fit([note(0, 60000, 60)]), [3, 10000, false]);
assert.deepEqual(fit([note(0, 60000, 60)], 58000), [3, 2000, false]);
assert.deepEqual(fit([note(0, 60000, 60)], 2000, 5250), [3, 3250, false]);
const busy = []; for (let i = 0; i < 100; i++) for (const k of [40, 60, 80]) busy.push(note(i * 100, i * 100 + 90, k + i % 5));
assert.deepEqual(fit(busy), [1, 9990, false]);
const wild = Array.from({ length: 3000 }, (_, i) => note(i * 20, i * 20 + 10, 60 + i % 7));
const [voices, time, cut] = fit(wild);
assert(cut && voices === 1 && time > 1000 && time < 4000);
for (const p of tonePresets) { assert(validTone(p) && p.name.length <= toneMaxName, p.name); if (p.name !== 'Steady Horn') heard(p.events); }
''')

    def test_start_and_end_stay_together(self):
        self.run_js('''
const move = (slider, value) => { slider.value = value; moveTonePart(slider, slider === toneImportStart ? toneImportEnd : toneImportStart);
    return [toneImportStart.value, toneImportEnd.value]; };
[toneImportStart.value, toneImportEnd.value] = [0, 10000];
assert.deepEqual(move(toneImportStart, 4000), [4000, 10000]);
assert.deepEqual(move(toneImportStart, 12000), [12000, 12500]);   // At least half a second
assert.deepEqual(move(toneImportEnd, 30000), [20000, 30000]);     // At most ten
assert.deepEqual(move(toneImportStart, 5000), [5000, 15000]);
assert.deepEqual(move(toneImportEnd, 500), [0, 500]);
assert.deepEqual(move(toneImportStart, 59500), [59500, 60000]);
tonePlaying = 'import';
move(toneImportEnd, 60000);
assert.deepEqual([tonePlaying, sent], ['', [[102, 4, 3, 0]]]);    // What plays is no longer the part
''')

    def test_library_and_board_stay_together(self):
        self.run_js('''
const tune = [0, 63, 60, 20, 0, 60], other = [0, 63, 61, 20, 0, 61];
const reply = (slot, name, volume, events) => Uint8Array.from([102, 4, slot, 1, volume, name.length].concat(Buffer.from(name).toJSON().data, events));
// A tone that only the board has joins the library, once, also with a name that is taken
applyBoardTone(reply(0, 'Tune', 25, tune));
assert.deepEqual(plain([boardTones[0], boardTonesRead, toneLibrary]), [{ name: 'Tune', volume: 2.5, events: tune }, [true, false], [{ name: 'Tune', events: tune }]]);
applyBoardTone(reply(1, 'Tune', 10, other));
applyBoardTone(reply(1, 'Tune', 10, other));
assert.deepEqual(plain(toneLibrary.map((t) => t.name)), ['Tune', 'Tune 2']);
assert.deepEqual(plain(loadToneLibrary(toneSettings.tones)), plain(toneLibrary));
// Ours is not added again. An empty slot, one from another version and one that is cut off are no tone.
applyBoardTone(reply(0, 'Any name', 20, tonePresets[3].events));
assert.equal(toneLibrary.length, 2);
assert.equal(findTone(boardTones[0].events), 3);
for (const bad of [[102, 4, 0], [102, 4, 0, 2, 20, 0, 0, 63, 60], [102, 4, 0, 1, 20, 9, 0, 63, 60], [102, 4, 7, 1, 20, 0, 0, 63, 60]]) {
    applyBoardTone(Uint8Array.from(bad));
    assert.deepEqual([boardTones[0], toneLibrary.length], [null, 2]);
}
assert.deepEqual([loadToneLibrary('{'), loadToneLibrary('{}'), loadToneLibrary('[null,{"name":"a","events":[1]}]')], [[], [], []]);
// What is sent comes back the same
addTone('  F\\u00fcr Elise with a very long name ', [0, 1, 2]);
const made = toneLibrary[2];
assert.equal(made.name, 'Fr Elise with a very lon');
sendTone(1, 1, made, 3.2);
assert.deepEqual(sent[0].slice(0, 7), [102, 4, 1, 1, 1, 32, 24]);
applyBoardTone(Uint8Array.from([102, 4, 1].concat(sent[0].slice(4))));
assert.deepEqual([boardTones[1], toneLibrary.length], [{ name: made.name, volume: 3.2, events: made.events }, 3]);
// Off, the longest tone, play and stop
sendTone(1, 1, null, 2);
sendTone(1, 0, { name: 'n'.repeat(toneMaxName), events: Array(3 * toneMaxEvents).fill(1) }, 2);
assert.deepEqual([sent[1], sent[2].length - 4 <= 480], [[102, 4, 1, 1], true]);
playTone('a', made, 2);
assert.deepEqual([tonePlaying, tonePlayTimer.running, sent[3][2]], ['a', true, 2]);
playTone('a', made, 2);
assert.deepEqual([tonePlaying, tonePlayTimer.running, sent[4]], ['', false, [102, 4, 3, 0]]);
''')

    def test_changes_wait_for_save(self):
        self.run_js('''
const answer = (slot) => { const got = sent.pop(); applyBoardTone(Uint8Array.from([102, 4, slot].concat(got.slice(4)))); };
const [steady, second] = tonePresets;
editTone(0, second, 2);
assert.deepEqual(toneEdits, {}, 'Not before the board was read');
applyBoardTone(Uint8Array.from([102, 4, 0]));
applyBoardTone(Uint8Array.from([102, 4, 1]));
// A new choice is not sent, but it can be played
editTone(0, second, 3);
assert.deepEqual([plain(toneEdits), sent], [{ 0: { name: second.name, events: second.events, volume: 3 } }, []]);
playTone('slot0', second, 3);
assert.deepEqual([sent.pop().slice(0, 4), boardTones, tonePlaying], [[102, 4, 2, 0], [null, null], 'slot0']);
editTone(0, second, 2);
assert.deepEqual([sent.pop(), tonePlaying], [[102, 4, 3, 0], '']);
// Back to what the board has is no change: the first preset, or off
editTone(0, steady, 2);
editTone(1, steady, 2);
editTone(1, null, 2);
assert.deepEqual(toneEdits, {});
// The board confirms with what it has now. Another answer does not.
editTone(1, second, 1.2);
assert.deepEqual([usesTone(1, second.events), usesTone(0, second.events)], [true, false]);
savingTones = toneEdits;
applyBoardTone(Uint8Array.from([102, 4, 1]));
assert.deepEqual([saved, Object.keys(toneEdits), Object.keys(savingTones)], [0, ['1'], ['1']]);
sendTone(1, 1, toneEdits[1], 1.2);
answer(1);
assert.deepEqual([saved, toneEdits, savingTones, boardTones[1].volume], [1, {}, {}, 1.2]);
// Changed again while saving, also back to the old one: still unsaved
editTone(1, null, 2);
savingTones = toneEdits;
editTone(1, second, 1.2);
applyBoardTone(Uint8Array.from([102, 4, 1]));
assert.deepEqual([saved, plain(toneEdits)[1].volume, savingTones], [2, 1.2, {}]);
''')

    def test_opens_a_file_from_a_computer_or_phone(self):
        self.run_js('''
files['/home/me/My Song.mid'] = files['C:/My Song.mid'] = files['content://x/1'] = song;
openMidi('file:///home/me/My%20Song.mid');
assert.deepEqual([toneImportName.text, toneImport.length, toneImportDialog.opened], ['My Song', 500, 1]);
assert.deepEqual([toneImportStart.value, toneImportEnd.value], [0, 10000]);
Qt.platform.os = 'windows';
openMidi('file:///C:/My%20Song.mid');
assert.equal(toneImportDialog.opened, 2);
openMidi('content://x/1');
assert.deepEqual([toneImportName.text, toneImportDialog.opened, dialogs.length], ['My Tone', 3, 0]);
files['content://x/1'] = [1, 2, 3];
openMidi('content://x/1');
openMidi('content://x/2');
assert.deepEqual([toneImportDialog.opened, dialogs.length], [3, 2]);
''', song=midi([(0, [0x90, 60, 100]), (480, [0x80, 60, 0])]))


if __name__ == "__main__":
    unittest.main()

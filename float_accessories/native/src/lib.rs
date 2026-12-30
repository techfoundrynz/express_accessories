//! Float Accessories package configuration as a VESC custom config, and its BMS
//! helpers.
//!
//! The config is described by ../conf/gen_conf.py, edited in VESC Tool's standard
//! parameter UI (Float Accessories) and persisted in the firmware's eeprom-var storage.
//! LispBM reads and writes the same config through the ext-facfg-* extensions, which
//! take the parameter names with either '-' or '_'.

#![cfg_attr(target_os = "none", no_std)]

mod bms;
mod config;
mod protocol;

use config::{
    pin_from, valid_pin, Data, Field, Slot, Symbols, Wire, CONFIG_LEN, MODES, OTHERS, STORED_LEN,
    STORED_SIGNATURE, XML_LEN,
};
use core::ffi::{c_int, c_void};
use vesc_express::{extensions, library_state, vesc, Error, LibInfo, Mutex, Value, Zeroed};

/// The firmware copies the library to RAM on these chips. The build appends the config
/// data to the library file instead, so that stays in flash.
const APPENDED: bool = matches!(env!("ESP_TARGET").as_bytes(), b"esp32" | b"esp32s3");

struct Config {
    /// None until ext-facfg-flash on the chips above
    data: Option<&'static Data>,
    wire: Wire,
    symbols: Symbols,
    /// VESC Tool wrote the config
    changed: bool,
}
// Safety: None, an empty config, no symbols and false
unsafe impl Zeroed for Config {}

library_state!(fn state() -> Mutex<Config>);

// ---- Storage ----------------------------------------------------------------

/// The settings that 4.3 and 4.4 have, as they store them
const OLD_WORDS: usize = STORED_LEN.div_ceil(4);
const NEW_LEN: usize = CONFIG_LEN - STORED_LEN;
const NEW_WORDS: usize = NEW_LEN.div_ceil(4);
/// With the length of the newer settings in the low half
const NEW_MARK: u32 = 0xFA45_0000;

#[repr(C, align(4))]
struct Stored {
    old: [u8; OLD_WORDS * 4],
    mark: u32,
    new: [u8; NEW_WORDS * 4],
}

const EMPTY: Stored = Stored { old: [0; OLD_WORDS * 4], mark: 0, new: [0; NEW_WORDS * 4] };

fn read<T>(place: &mut T, base: usize, bytes: usize) -> bool {
    unsafe { (vesc().read_eeprom_var)(place as *mut T as *mut _, base as c_int, bytes.div_ceil(4) as c_int) }
}

fn report_pin(field: &Field) {
    let text = c"facfg: invalid GPIO for this target: %s (use -1 to unassign)";
    unsafe { (vesc().printf)(text.as_ptr(), field.name.as_ptr()) };
}

fn store(data: &Data, wire: &Wire) -> bool {
    if let Some(field) = data.invalid_pin(wire) {
        report_pin(field);
        return false;
    }
    let mut stored = Stored { mark: NEW_MARK | NEW_LEN as u32, ..EMPTY };
    stored.old[..STORED_LEN].copy_from_slice(&wire[..STORED_LEN]);
    stored.old[..4].copy_from_slice(&STORED_SIGNATURE.to_be_bytes());
    stored.new[..NEW_LEN].copy_from_slice(&wire[STORED_LEN..]);
    let words = size_of::<Stored>() / 4;
    let ok = unsafe { (vesc().store_eeprom_var)(&mut stored as *mut Stored as *mut _, 0, words as c_int) };
    if !ok {
        unsafe { (vesc().printf)(c"facfg: eeprom write failed".as_ptr()) };
    }
    ok
}

/// Length of the newer settings in 4.5
const LEN_4_5: usize = 17;

/// Up to 4.5 a mode was the pattern and the colors of both strips, often with the number
/// of what is now another pattern. Give each strip what it showed.
fn split_modes(wire: &mut Wire, before_4_5: bool) {
    fn put<const N: usize>(wire: &mut Wire, at: usize, bytes: [u8; N]) {
        if let Some(place) = wire.get_mut(at..at + N) {
            place.copy_from_slice(&bytes);
        }
    }
    let int = |wire: &Wire, at: usize| {
        wire.get(at..at + 4).and_then(|b| b.try_into().ok()).map_or(0, u32::from_be_bytes)
    };
    const SOLID: u8 = 0;
    const RAINBOW: u8 = 5;
    const RAVE: u8 = 7;
    const WHITE: u32 = 0xFFFFFF;
    const RED: u32 = 0xFF0000;

    let [footpad, button, effect_color] = OTHERS;
    let [_, _, custom_front, custom_rear, speed, theme] = MODES[0];
    let custom = [int(wire, custom_front), int(wire, custom_rear)];
    let speed = int(wire, speed);
    let theme = wire.get(theme).copied().unwrap_or(0);
    // Before, Knight Rider was red
    let effect = if before_4_5 { RED } else { int(wire, effect_color) };
    for [front, rear, front_color, rear_color, speed_at, theme_at] in MODES {
        let mode = wire.get(front).copied().unwrap_or(0);
        let ([a, b], [c, d]) = match mode {
            1 | 5 | 7 | 10 => ([mode; 2], [WHITE, RED]), // Battery, Rainbow, Rave and Felony
            2 => ([SOLID; 2], [0x00FFFF, 0xFF00FF]),
            3 => ([SOLID; 2], [0x0000FF, 0x00FF00]),
            4 => ([SOLID; 2], [0xFFFF00, 0x00FF00]),
            6 => ([mode; 2], [WHITE; 2]), // Strobe
            8 => ([SOLID, RAVE], [WHITE, RED]),
            9 => ([mode; 2], [effect; 2]), // Knight Rider
            // Up to 4.4 this was Trans Pride, a slow rainbow
            11 if before_4_5 => ([RAINBOW; 2], [WHITE, RED]),
            11 => ([SOLID; 2], custom),
            _ => ([SOLID; 2], [WHITE, RED]),
        };
        put(wire, front, [a]);
        put(wire, rear, [b]);
        put(wire, front_color, c.to_be_bytes());
        put(wire, rear_color, d.to_be_bytes());
        put(wire, speed_at, speed.to_be_bytes());
        put(wire, theme_at, [theme]);
    }
    // The footpad had a rainbow, the button that or the battery
    put(wire, footpad, [RAINBOW]);
    if wire.get(button) != Some(&1) {
        put(wire, button, [RAINBOW]);
    }
    put(wire, effect_color, WHITE.to_be_bytes());
}

/// Load the stored config and offer it to VESC Tool.
fn start(state: &Mutex<Config>, data: &'static Data) {
    let (mut stored, mut wire) = (EMPTY, data.defaults());
    // Stored configs from another layout must be restored from an XML backup in VESC
    // Tool, which matches fields by name.
    if read(&mut stored.old, 0, STORED_LEN) && stored.old[..4] == STORED_SIGNATURE.to_be_bytes() {
        wire[4..STORED_LEN].copy_from_slice(&stored.old[4..STORED_LEN]);
        // Another version may have stored fewer or more of the newer settings
        let mut len = 0;
        if read(&mut stored.mark, OLD_WORDS, 4) && stored.mark & 0xFFFF_0000 == NEW_MARK {
            len = (stored.mark as usize & 0xFFFF).min(NEW_LEN);
            if read(&mut stored.new, OLD_WORDS + 1, len) {
                wire[STORED_LEN..][..len].copy_from_slice(&stored.new[..len]);
            }
        }
        if len <= LEN_4_5 {
            split_modes(&mut wire, len == 0);
        }
    } else {
        unsafe { (vesc().printf)(c"facfg: no stored config, using defaults".as_ptr()) };
    }
    // Keep stored values visible for correction, but ext-facfg-get maps invalid pins to
    // unassigned. Loading never silently rewrites the backup.
    if let Some(field) = data.invalid_pin(&wire) {
        report_pin(field);
    }
    {
        let mut config = state.lock();
        config.data = Some(data);
        config.wire = wire;
    }
    unsafe { (vesc().conf_custom_add_config)(get_config, set_config, get_xml) };
}

// ---- Custom config interface (VESC Tool) --------------------------------------

extern "C" fn get_config(buffer: *mut u8, defaults: bool) -> c_int {
    let config = state().lock();
    let Some(data) = config.data else { return 0 };
    // Safety: the buffer has room for the longest packet
    let out = unsafe { &mut *(buffer as *mut Wire) };
    *out = if defaults { data.defaults() } else { config.wire };
    CONFIG_LEN as c_int
}

extern "C" fn set_config(buffer: *mut u8) -> bool {
    // Safety: as above
    let wire = unsafe { &*(buffer as *const Wire) };
    let Some(data) = state().lock().data else { return false };
    if !data.accepts(wire) {
        return false;
    }
    // Reject the entire update without partially replacing the running config.
    if let Some(field) = data.invalid_pin(wire) {
        report_pin(field);
        return false;
    }
    state().lock().wire = *wire;
    store(data, wire);
    state().lock().changed = true;
    true
}

extern "C" fn get_xml(buffer: *mut *mut u8) -> c_int {
    let Some(data) = state().lock().data else { return 0 };
    unsafe { *buffer = data.xml.as_ptr() as *mut u8 };
    XML_LEN as c_int
}

// ---- LispBM access --------------------------------------------------------------

fn data() -> Result<&'static Data, Error> {
    state().lock().data.ok_or(Error::Eval)
}

fn find(name: &Value) -> Result<usize, Error> {
    let field = data()?.find(name.bytes().unwrap_or(&[]));
    field.ok_or_else(|| Error::eval(c"Unknown config parameter"))
}

/// (ext-facfg-get name-str) -> value
/// (ext-facfg-get symbol) -> value, or nil until the symbol is known
/// (ext-facfg-get symbol name-str) -> value, and the symbol is known from then on
fn get(args: &[Value]) -> Result<Value, Error> {
    let index = match args {
        [name, symbol @ ..] if !name.is_symbol() && symbol.is_empty() => find(name)?,
        [symbol] => match state().lock().symbols.find(symbol.symbol()) {
            Some(index) => index,
            None => return Ok(vesc().sym_nil),
        },
        [symbol, name] if symbol.is_symbol() => {
            let index = find(name)?;
            state().lock().symbols.remember(symbol.symbol(), index);
            index
        }
        _ => return Err(Error::Type),
    };
    let field = data()?.field(index).ok_or(Error::Eval)?;
    let slot = field.get(&state().lock().wire);
    Ok(match slot {
        Slot::Float(v) => Value::from_f32(f32::from_be_bytes(v)),
        Slot::Int(v) => Value::from_i32(i32::from_be_bytes(v)),
        Slot::Pin(v) => {
            let pin = i32::from_be_bytes(v);
            Value::from_i32(if valid_pin(pin) { pin } else { -1 })
        }
        Slot::Byte(v) => Value::from_i(i32::from_be_bytes(v)),
    })
}

/// (ext-facfg-set name-str value) -> t. RAM only; persist with (ext-facfg-store).
fn set(args: &[Value]) -> Result<(), Error> {
    let [name, value] = args else { return Err(Error::Type) };
    let field = data()?.field(find(name)?).ok_or(Error::Eval)?;
    if !value.is_number() {
        return Err(Error::Type);
    }
    let mut config = state().lock();
    match field.get(&config.wire) {
        Slot::Float(_) => field.set_float(&mut config.wire, value.f32()),
        Slot::Pin(_) => match pin_from(value.f32()) {
            Some(pin) => field.set_int(&mut config.wire, pin),
            None => {
                report_pin(field);
                return Err(Error::eval(c"Invalid GPIO for this target (use -1 to unassign)"));
            }
        },
        _ => field.set_int(&mut config.wire, value.i32()),
    }
    Ok(())
}

/// (ext-facfg-flash lib) -> t. lib is the import this library was loaded from. Must be
/// called before the other extensions.
fn flash(args: &[Value]) -> Result<(), Error> {
    let [lib] = args else { return Err(Error::Type) };
    let lib = lib.bytes()?;
    // The library file up to the data (mkreloc.py): magic, version, code size, data size,
    // entry, relocation count, then the relocations, code and data
    let word = |i: usize| -> Option<usize> {
        let bytes = lib.get(i * 4..i * 4 + 4)?.try_into().ok()?;
        Some(u32::from_le_bytes(bytes) as usize)
    };
    let data = (|| {
        let start = 24usize.wrapping_add(word(5)?.wrapping_mul(4));
        let start = start.wrapping_add(word(2)?).wrapping_add(word(3)?);
        lib.get(start..)?.get(..size_of::<Data>())
    })();
    let Some(data) = data else { return Err(Error::Type) };
    // Safety: bytes only, of the right size, in flash that stays mapped
    start(state(), unsafe { &*(data.as_ptr() as *const Data) });
    Ok(())
}

extensions! {
    fn register_flash() {
        c"ext-facfg-flash" => flash,
    }
}

extensions! {
    fn register() {
        c"ext-facfg-get" => get,
        c"ext-facfg-set" => set,
        // Persist the current config
        c"ext-facfg-store" => |_| {
            let (data, wire) = (data()?, state().lock().wire);
            Ok::<_, Error>(store(data, &wire))
        },
        // Reset to defaults and persist
        c"ext-facfg-restore" => |_| {
            let data = data()?;
            let wire = data.defaults();
            {
                let mut config = state().lock();
                config.wire = wire;
                config.changed = true;
            }
            store(data, &wire);
            Ok::<_, Error>(())
        },
        // t once after VESC Tool wrote the config, then nil
        c"ext-facfg-changed" => |_| core::mem::take(&mut state().lock().changed),
    }
}

// ---- Lifecycle --------------------------------------------------------------------

extern "C" fn stop(arg: *mut c_void) {
    // Safety: the firmware passes the state from init, once, with extensions gone.
    unsafe {
        (vesc().conf_custom_clear_configs)();
        (*(arg as *const Mutex<Config>)).free();
        (vesc().printf)(c"facfg stopped".as_ptr());
    }
}

#[no_mangle]
#[link_section = ".init_fun"]
unsafe extern "C" fn init(info: *mut LibInfo) -> bool {
    if vesc().if_version != vesc_express::VERSION {
        return false;
    }
    let Some(state) = Mutex::<Config>::new() else { return false };
    // Through the raw pointer, as the firmware asks for the XML before this returns
    (*info).arg = state.as_ptr();
    (*info).stop = Some(stop);
    if APPENDED {
        register_flash();
    } else {
        // Safety: Data is bytes only
        static DATA: Data =
            unsafe { core::mem::transmute(*include_bytes!(concat!(env!("FA_CONFIG"), "/config.bin"))) };
        start(state, &DATA);
    }
    register();
    bms::register();
    true
}

/// Only the BMS helpers, for the Lisp tests. They have a config of their own.
#[cfg(not(target_os = "none"))]
#[no_mangle]
extern "C" fn bms_extensions_init() {
    bms::register();
}

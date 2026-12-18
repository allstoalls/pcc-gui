"""Test-side AppKit probes for the pcc-Python window owner (not framework API).

Weak references observe deallocation without keeping a window alive, a
synthesized mouse-down travels through the framework's event pump, and a
worker pthread checks the main-thread boundary.
"""

__pcc_runtime_port__ = True

from pcc.extern import c_abi_typed_export, c_int64, c_ptr, extern
from pcc.unsafe import (
    call_c_abi,
    calloc,
    cstr,
    dynamic_library_open,
    dynamic_library_symbol,
    function_addr,
    load_f64,
    load_i32,
    load_i64,
    load_i8,
    load_ptr,
    null,
    ptr_add,
    ptr_is_null,
    stack_alloc,
    store_i32,
    store_i64,
    store_ptr,
)

focus_state = extern("pcc_gui_metal_window_focus_state", (c_ptr, c_ptr, c_ptr), c_int64)


def _objc(name: c_ptr) -> c_ptr:
    return dynamic_library_symbol(dynamic_library_open(cstr("/usr/lib/libobjc.A.dylib")), name)


def _sel(name: c_ptr) -> c_ptr:
    out = stack_alloc(8)
    call_c_abi(_objc(cstr("sel_registerName")), "ptr", ("ptr",), (name,), out)
    return load_ptr(out, 0)


def _class(name: c_ptr) -> c_ptr:
    out = stack_alloc(8)
    call_c_abi(_objc(cstr("objc_getClass")), "ptr", ("ptr",), (name,), out)
    return load_ptr(out, 0)


def _send(target: c_ptr, name: c_ptr) -> c_ptr:
    out = stack_alloc(8)
    call_c_abi(_objc(cstr("objc_msgSend")), "ptr", ("ptr", "ptr"), (target, _sel(name)), out)
    return load_ptr(out, 0)


def _send_flag_result(target: c_ptr, name: c_ptr) -> int:
    out = stack_alloc(8)
    call_c_abi(_objc(cstr("objc_msgSend")), "i8", ("ptr", "ptr"), (target, _sel(name)), out)
    return load_i8(out, 0) & 1


def _send_p(target: c_ptr, name: c_ptr, arg: c_ptr) -> c_ptr:
    out = stack_alloc(8)
    call_c_abi(_objc(cstr("objc_msgSend")), "ptr", ("ptr", "ptr", "ptr"), (target, _sel(name), arg), out)
    return load_ptr(out, 0)


def _send_p_flag(target: c_ptr, name: c_ptr, arg: c_ptr) -> int:
    out = stack_alloc(8)
    call_c_abi(_objc(cstr("objc_msgSend")), "i8", ("ptr", "ptr", "ptr"), (target, _sel(name), arg), out)
    return load_i8(out, 0) & 1


def _app() -> c_ptr:
    return _send(_class(cstr("NSApplication")), cstr("sharedApplication"))


def _pool_push() -> c_ptr:
    out = stack_alloc(8)
    call_c_abi(_objc(cstr("objc_autoreleasePoolPush")), "ptr", (), (), out)
    return load_ptr(out, 0)


def _pool_pop(pool: c_ptr) -> None:
    call_c_abi(_objc(cstr("objc_autoreleasePoolPop")), "void", ("ptr",), (pool,), None)


@c_abi_typed_export("probe_pool_push", "ptr", ())
def probe_pool_push() -> c_ptr:
    return _pool_push()


@c_abi_typed_export("probe_pool_pop", "i64", ("ptr",))
def probe_pool_pop(pool: c_ptr) -> int:
    _pool_pop(pool)
    return 0


@c_abi_typed_export("probe_finish_launching", "i64", ())
def probe_finish_launching() -> int:
    pool = _pool_push()
    _send(_app(), cstr("finishLaunching"))
    _pool_pop(pool)
    return 0


@c_abi_typed_export("probe_weak_new", "ptr", ("ptr",))
def probe_weak_new(target: c_ptr) -> c_ptr:
    """A heap weak slot; it reads NULL once the object is deallocated."""
    slot = calloc(1, 8)
    out = stack_alloc(8)
    call_c_abi(_objc(cstr("objc_initWeak")), "ptr", ("ptr", "ptr"), (slot, target), out)
    return slot


@c_abi_typed_export("probe_weak_alive", "i64", ("ptr",))
def probe_weak_alive(slot: c_ptr) -> int:
    pool = stack_alloc(8)
    call_c_abi(_objc(cstr("objc_autoreleasePoolPush")), "ptr", (), (), pool)
    out = stack_alloc(8)
    call_c_abi(_objc(cstr("objc_loadWeak")), "ptr", ("ptr",), (slot,), out)
    alive = 0 if ptr_is_null(load_ptr(out, 0)) else 1
    call_c_abi(_objc(cstr("objc_autoreleasePoolPop")), "void", ("ptr",), (load_ptr(pool, 0),), None)
    return alive


@c_abi_typed_export("probe_is_key", "i64", ("ptr",))
def probe_is_key(window: c_ptr) -> int:
    return _send_flag_result(window, cstr("isKeyWindow"))


@c_abi_typed_export("probe_app_active", "i64", ())
def probe_app_active() -> int:
    return _send_flag_result(_app(), cstr("isActive"))


@c_abi_typed_export("probe_order_out", "i64", ("ptr",))
def probe_order_out(window: c_ptr) -> int:
    call_c_abi(_objc(cstr("objc_msgSend")), "void", ("ptr", "ptr", "ptr"),
               (window, _sel(cstr("orderOut:")), null()), None)
    return 0


@c_abi_typed_export("probe_window_number", "i64", ("ptr",))
def probe_window_number(window: c_ptr) -> int:
    out = stack_alloc(8)
    call_c_abi(_objc(cstr("objc_msgSend")), "i64", ("ptr", "ptr"), (window, _sel(cstr("windowNumber"))), out)
    return load_i64(out, 0)


@c_abi_typed_export("probe_post_click", "i64", ("ptr", "i64", "i64"))
def probe_post_click(window: c_ptr, x: int, y: int) -> int:
    """Queue a left mouse down at top-left point (x, y) for the event pump."""
    pool = _pool_push()
    bounds = stack_alloc(32)
    call_c_abi(_objc(cstr("objc_msgSend")), "{f64,f64,f64,f64}", ("ptr", "ptr"),
               (_send(window, cstr("contentView")), _sel(cstr("bounds"))), bounds)
    out = stack_alloc(8)
    call_c_abi(_objc(cstr("objc_msgSend")), "ptr",
               ("ptr", "ptr", "i64", "{f64,f64}", "i64", "f64", "i64", "ptr", "i64", "i64", "f32"),
               (_class(cstr("NSEvent")),
                _sel(cstr("mouseEventWithType:location:modifierFlags:timestamp:windowNumber:context:eventNumber:clickCount:pressure:")),
                1, (float(x), load_f64(bounds, 24) - float(y)), 0, 0.0, probe_window_number(window), null(), 0, 1, 1.0), out)
    if ptr_is_null(load_ptr(out, 0)):
        _pool_pop(pool)
        return 3
    call_c_abi(_objc(cstr("objc_msgSend")), "void", ("ptr", "ptr", "ptr", "i8"),
               (_app(), _sel(cstr("postEvent:atStart:")), load_ptr(out, 0), 0), None)
    _pool_pop(pool)
    return 0


@c_abi_typed_export("probe_worker", "ptr", ("ptr",))
def probe_worker(record: c_ptr) -> c_ptr:
    """record: window, status, key (i32), active (i32)."""
    status = focus_state(load_ptr(record, 0), ptr_add(record, 16), ptr_add(record, 20))
    store_i64(record, 8, status)
    return null()


@c_abi_typed_export("probe_focus_off_main", "i64", ("ptr", "ptr"))
def probe_focus_off_main(window: c_ptr, record: c_ptr) -> int:
    """Query focus from a worker pthread; returns the worker's status."""
    store_ptr(record, 0, window)
    store_i64(record, 8, 99)
    store_i32(record, 16, -7)
    store_i32(record, 20, -9)
    libc = dynamic_library_open(cstr("/usr/lib/libSystem.B.dylib"))
    thread = stack_alloc(8)
    out = stack_alloc(8)
    call_c_abi(dynamic_library_symbol(libc, cstr("pthread_create")), "i32", ("ptr", "ptr", "ptr", "ptr"),
               (thread, null(), function_addr("probe_worker"), record), out)
    if load_i32(out, 0) != 0:
        return 98
    call_c_abi(dynamic_library_symbol(libc, cstr("pthread_join")), "i32", ("ptr", "ptr"),
               (load_ptr(thread, 0), null()), out)
    return load_i64(record, 8)


def _count(array: c_ptr) -> int:
    out = stack_alloc(8)
    call_c_abi(_objc(cstr("objc_msgSend")), "i64", ("ptr", "ptr"), (array, _sel(cstr("count"))), out)
    return load_i64(out, 0)


def _item(array: c_ptr, index: int) -> c_ptr:
    out = stack_alloc(8)
    call_c_abi(_objc(cstr("objc_msgSend")), "ptr", ("ptr", "ptr", "i64"), (array, _sel(cstr("objectAtIndex:")), index), out)
    return load_ptr(out, 0)


def _is(target: c_ptr, name: c_ptr) -> int:
    out = stack_alloc(8)
    call_c_abi(_objc(cstr("objc_msgSend")), "i8", ("ptr", "ptr", "ptr"),
               (target, _sel(cstr("isKindOfClass:")), _class(name)), out)
    return load_i8(out, 0) & 1


def _attribute_at(text: c_ptr, name: c_ptr, index: int) -> int:
    out = stack_alloc(8)
    call_c_abi(_objc(cstr("objc_msgSend")), "ptr", ("ptr", "ptr", "ptr", "i64", "ptr"),
               (text, _sel(cstr("attribute:atIndex:effectiveRange:")), name, index, null()), out)
    return 0 if ptr_is_null(load_ptr(out, 0)) else 1


@c_abi_typed_export("probe_text_state", "i64", ("ptr", "ptr", "ptr"))
def probe_text_state(window: c_ptr, expected: c_ptr, out: c_ptr) -> int:
    """out: visible chrome layers, visible fields, fields showing ``expected``,
    fields whose second UTF-16 unit alone carries a background highlight."""
    pool = _pool_push()
    appkit = dynamic_library_open(cstr("/System/Library/Frameworks/AppKit.framework/AppKit"))
    background = load_ptr(dynamic_library_symbol(appkit, cstr("NSBackgroundColorAttributeName")), 0)
    text = _send_p(_class(cstr("NSString")), cstr("stringWithUTF8String:"), expected)
    store_i64(out, 0, 0)
    store_i64(out, 8, 0)
    store_i64(out, 16, 0)
    store_i64(out, 24, 0)
    views = _send(_send(window, cstr("contentView")), cstr("subviews"))
    index: int = 0
    while index < _count(views):
        view = _item(views, index)
        if _is(view, cstr("NSTextField")) == 1 and _send_flag_result(view, cstr("isHidden")) == 0:
            store_i64(out, 8, load_i64(out, 8) + 1)
            if _send_p_flag(_send(view, cstr("stringValue")), cstr("isEqualToString:"), text) == 1:
                store_i64(out, 16, load_i64(out, 16) + 1)
            marked = _send(view, cstr("attributedStringValue"))
            if (_attribute_at(marked, background, 0) == 0 and _attribute_at(marked, background, 1) == 1
                    and _attribute_at(marked, background, 2) == 0):
                store_i64(out, 24, load_i64(out, 24) + 1)
        layers = _send(_send(view, cstr("layer")), cstr("sublayers"))
        inner: int = 0
        while not ptr_is_null(layers) and inner < _count(layers):
            layer = _item(layers, inner)
            if _is(layer, cstr("CATextLayer")) == 1 and _send_flag_result(layer, cstr("isHidden")) == 0:
                store_i64(out, 0, load_i64(out, 0) + 1)
            inner += 1
        index += 1
    _pool_pop(pool)
    return 0

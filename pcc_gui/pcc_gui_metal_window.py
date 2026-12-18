"""pcc-Python owner: the macOS window, event pump and Metal rectangle renderer.

This module replaces the window half of ``native/pcc_gui_metal_render_bridge.m``
with pcc-Python. libobjc and the AppKit, Foundation, QuartzCore and Metal
frameworks are opened through the dynamic loader; every message is a typed C
ABI call to ``objc_msgSend`` with a literal signature, and the window-close
observer is a class built at run time whose method is a pcc function. There
is no Objective-C source, prebuilt bridge or external compiler. Named OS
frameworks are platform ABI dependencies.

The C ABI keeps the bridge's names, arguments and status codes:

  pcc_gui_metal_window_create(title, width, height) -> retained NSWindow
  pcc_gui_metal_window_show(window) -> 0, or -1 for NULL
  pcc_gui_metal_run_loop_pump() -> 0
  pcc_gui_metal_window_render(window, rects, colors, count, width, height)
  pcc_gui_metal_render_offscreen(rects, colors, count, width, height,
                                 pixels, capacity)
  pcc_gui_metal_window_size(window, width_out, height_out)
  pcc_gui_metal_window_poll_click(window, x_out, y_out) -> 1 when a click
  pcc_gui_metal_window_is_closed(window) -> 1 closed, 0 live, -1 wrong thread
  pcc_gui_metal_window_focus_state(window, key_out, active_out)
  pcc_gui_metal_window_capture(window, path) -> 0 after writing a PNG
  pcc_gui_metal_window_text(window, text, params, length, font, color)
  pcc_gui_metal_window_close(window) -> 0, or -1 for NULL
  pcc_gui_metal_render_copy_last_error(out, capacity)

``rects`` holds ``count`` records of four i64 words (x, y, width, height) in
top-left window points; ``colors`` holds ``count`` RGBA byte quadruples.
Window text places ``length`` UTF-8 bytes in one of 512 slots; ``params``
holds i64 words slot, x, y and, for document slots, a highlighted byte range
(start, length). Slots below 20 are chrome: layers on the Metal surface that
let clicks through. The others are selectable text fields, changed only when
their text changes so a redraw keeps the user's selection.
Every call belongs to the main thread, as AppKit requires. The created window
owns one retain that ``close`` releases exactly once; a closed handle must not
be used again. Like the bridge, the Metal surface follows the most recently
created window.
"""

__pcc_runtime_port__ = True

from pcc.extern import c_abi_typed_export, c_ptr
from pcc.unsafe import (
    call_c_abi,
    calloc,
    cstr,
    define_global_i64,
    dynamic_library_open,
    dynamic_library_symbol,
    free,
    function_addr,
    global_load_ptr,
    global_store_ptr,
    global_addr,
    load_f64,
    load_i8,
    load_i32,
    load_i64,
    load_ptr,
    memcpy,
    null,
    ptr_is_null,
    ptr_to_int,
    stack_alloc,
    store_i32,
    store_i64,
    store_i8,
    store_ptr,
)

# Loaded runtime entry points (zero until pcc_gui_objc_open succeeds).
define_global_i64("pcc_gui_objc_send_fn", 0)
define_global_i64("pcc_gui_objc_sel_fn", 0)
define_global_i64("pcc_gui_objc_class_fn", 0)
define_global_i64("pcc_gui_objc_pool_push_fn", 0)
define_global_i64("pcc_gui_objc_pool_pop_fn", 0)
define_global_i64("pcc_gui_objc_main_thread_fn", 0)
define_global_i64("pcc_gui_metal_device_fn", 0)
define_global_i64("pcc_gui_objc_default_mode", 0)
define_global_i64("pcc_gui_objc_close_notification", 0)
# Window state shared by every handle, as in the bridge.
define_global_i64("pcc_gui_metal_layer", 0)
define_global_i64("pcc_gui_metal_view", 0)
define_global_i64("pcc_gui_metal_last_click", 0)
define_global_i64("pcc_gui_metal_device", 0)
define_global_i64("pcc_gui_metal_queue", 0)
define_global_i64("pcc_gui_metal_pipeline_rgba", 0)
define_global_i64("pcc_gui_metal_pipeline_bgra", 0)
define_global_i64("pcc_gui_metal_error", 0)
define_global_i64("pcc_gui_metal_windows", 0)
define_global_i64("pcc_gui_metal_window_slots", 0)
define_global_i64("pcc_gui_metal_observer", 0)
# Window text: slot tables and the entry points only text needs.
define_global_i64("pcc_gui_metal_text_layers", 0)
define_global_i64("pcc_gui_metal_text_fields", 0)
define_global_i64("pcc_gui_cg_color_create_fn", 0)
define_global_i64("pcc_gui_cg_color_release_fn", 0)
define_global_i64("pcc_gui_ns_foreground_attribute", 0)
define_global_i64("pcc_gui_ns_background_attribute", 0)
define_global_i64("pcc_gui_ns_font_attribute", 0)
define_global_i64("pcc_gui_ns_font_weight_regular", 0)

_ERROR_BYTES = 512
_WINDOW_SLOTS = 16
_PIXEL_RGBA8 = 70
_PIXEL_BGRA8 = 80
_EVENT_LEFT_MOUSE_DOWN = 1
_EVENT_MOUSE_MOVED = 5
_EVENT_MOUSE_ENTERED = 8
_EVENT_MOUSE_EXITED = 9
_EVENT_CURSOR_UPDATE = 17
_TEXT_SLOTS = 512
_CHROME_SLOTS = 20
_UTF8 = 4
_LINE_BREAK_BY_CLIPPING = 2

# ---- Objective-C runtime ----------------------------------------------------

def _symbol(handle: c_ptr, name: c_ptr) -> c_ptr:
    if ptr_is_null(handle):
        return null()
    return dynamic_library_symbol(handle, name)


def pcc_gui_objc_open() -> int:
    """Load the runtime and frameworks once; 0 when every entry point exists."""
    if not ptr_is_null(global_load_ptr("pcc_gui_objc_send_fn")):
        return 0
    objc = dynamic_library_open(cstr("/usr/lib/libobjc.A.dylib"))
    foundation = dynamic_library_open(cstr("/System/Library/Frameworks/Foundation.framework/Foundation"))
    appkit = dynamic_library_open(cstr("/System/Library/Frameworks/AppKit.framework/AppKit"))
    quartz = dynamic_library_open(cstr("/System/Library/Frameworks/QuartzCore.framework/QuartzCore"))
    metal = dynamic_library_open(cstr("/System/Library/Frameworks/Metal.framework/Metal"))
    if ptr_is_null(objc) or ptr_is_null(foundation) or ptr_is_null(appkit) or ptr_is_null(quartz) or ptr_is_null(metal):
        return -1
    send = _symbol(objc, cstr("objc_msgSend"))
    selector = _symbol(objc, cstr("sel_registerName"))
    get_class = _symbol(objc, cstr("objc_getClass"))
    push = _symbol(objc, cstr("objc_autoreleasePoolPush"))
    pop = _symbol(objc, cstr("objc_autoreleasePoolPop"))
    main_thread = _symbol(foundation, cstr("pthread_main_np"))
    if ptr_is_null(main_thread):
        main_thread = _symbol(dynamic_library_open(cstr("/usr/lib/libSystem.B.dylib")), cstr("pthread_main_np"))
    device = _symbol(metal, cstr("MTLCreateSystemDefaultDevice"))
    mode = _symbol(foundation, cstr("NSDefaultRunLoopMode"))
    closing = _symbol(appkit, cstr("NSWindowWillCloseNotification"))
    if (ptr_is_null(send) or ptr_is_null(selector) or ptr_is_null(get_class) or ptr_is_null(push)
            or ptr_is_null(pop) or ptr_is_null(main_thread) or ptr_is_null(device)
            or ptr_is_null(mode) or ptr_is_null(closing)):
        return -2
    error = calloc(1, _ERROR_BYTES)
    windows = calloc(_WINDOW_SLOTS, 8)
    if ptr_is_null(error) or ptr_is_null(windows):
        return -3
    global_store_ptr("pcc_gui_objc_sel_fn", selector)
    global_store_ptr("pcc_gui_objc_class_fn", get_class)
    global_store_ptr("pcc_gui_objc_pool_push_fn", push)
    global_store_ptr("pcc_gui_objc_pool_pop_fn", pop)
    global_store_ptr("pcc_gui_objc_main_thread_fn", main_thread)
    global_store_ptr("pcc_gui_metal_device_fn", device)
    global_store_ptr("pcc_gui_objc_default_mode", load_ptr(mode, 0))
    global_store_ptr("pcc_gui_objc_close_notification", load_ptr(closing, 0))
    global_store_ptr("pcc_gui_metal_error", error)
    global_store_ptr("pcc_gui_metal_windows", windows)
    store_i64(global_addr("pcc_gui_metal_window_slots"), 0, _WINDOW_SLOTS)
    # Published last: a non-zero send pointer means the table is complete.
    global_store_ptr("pcc_gui_objc_send_fn", send)
    return 0


def _sel(name: c_ptr) -> c_ptr:
    out = stack_alloc(8)
    call_c_abi(global_load_ptr("pcc_gui_objc_sel_fn"), "ptr", ("ptr",), (name,), out)
    return load_ptr(out, 0)


def _class(name: c_ptr) -> c_ptr:
    out = stack_alloc(8)
    call_c_abi(global_load_ptr("pcc_gui_objc_class_fn"), "ptr", ("ptr",), (name,), out)
    return load_ptr(out, 0)


def _send(target: c_ptr, name: c_ptr) -> c_ptr:
    out = stack_alloc(8)
    call_c_abi(global_load_ptr("pcc_gui_objc_send_fn"), "ptr", ("ptr", "ptr"), (target, _sel(name)), out)
    return load_ptr(out, 0)


def _send_p(target: c_ptr, name: c_ptr, arg: c_ptr) -> c_ptr:
    out = stack_alloc(8)
    call_c_abi(global_load_ptr("pcc_gui_objc_send_fn"), "ptr", ("ptr", "ptr", "ptr"), (target, _sel(name), arg), out)
    return load_ptr(out, 0)


def _send_pp(target: c_ptr, name: c_ptr, first: c_ptr, second: c_ptr) -> c_ptr:
    out = stack_alloc(8)
    call_c_abi(global_load_ptr("pcc_gui_objc_send_fn"), "ptr", ("ptr", "ptr", "ptr", "ptr"),
               (target, _sel(name), first, second), out)
    return load_ptr(out, 0)


def _send_ppp(target: c_ptr, name: c_ptr, first: c_ptr, second: c_ptr, third: c_ptr) -> c_ptr:
    out = stack_alloc(8)
    call_c_abi(global_load_ptr("pcc_gui_objc_send_fn"), "ptr", ("ptr", "ptr", "ptr", "ptr", "ptr"),
               (target, _sel(name), first, second, third), out)
    return load_ptr(out, 0)


def _send_i(target: c_ptr, name: c_ptr, value: int) -> c_ptr:
    out = stack_alloc(8)
    call_c_abi(global_load_ptr("pcc_gui_objc_send_fn"), "ptr", ("ptr", "ptr", "i64"), (target, _sel(name), value), out)
    return load_ptr(out, 0)


def _send_flag(target: c_ptr, name: c_ptr, value: int) -> None:
    call_c_abi(global_load_ptr("pcc_gui_objc_send_fn"), "void", ("ptr", "ptr", "i8"), (target, _sel(name), value), None)


def _send_int_result(target: c_ptr, name: c_ptr) -> int:
    out = stack_alloc(8)
    call_c_abi(global_load_ptr("pcc_gui_objc_send_fn"), "i64", ("ptr", "ptr"), (target, _sel(name)), out)
    return load_i64(out, 0)


def _send_flag_result(target: c_ptr, name: c_ptr) -> int:
    out = stack_alloc(8)
    call_c_abi(global_load_ptr("pcc_gui_objc_send_fn"), "i8", ("ptr", "ptr"), (target, _sel(name)), out)
    return load_i8(out, 0) & 1


def _send_rect(target: c_ptr, name: c_ptr, out: c_ptr) -> None:
    """Write a CGRect result (four doubles in d0-d3) into caller storage."""
    call_c_abi(global_load_ptr("pcc_gui_objc_send_fn"), "{f64,f64,f64,f64}", ("ptr", "ptr"), (target, _sel(name)), out)


def _send_set_rect(target: c_ptr, name: c_ptr, rect: c_ptr) -> None:
    call_c_abi(global_load_ptr("pcc_gui_objc_send_fn"), "void", ("ptr", "ptr", "{f64,f64,f64,f64}"),
               (target, _sel(name), (load_f64(rect, 0), load_f64(rect, 8), load_f64(rect, 16), load_f64(rect, 24))), None)


def _send_set_size(target: c_ptr, name: c_ptr, width: float, height: float) -> None:
    call_c_abi(global_load_ptr("pcc_gui_objc_send_fn"), "void", ("ptr", "ptr", "{f64,f64}"),
               (target, _sel(name), (width, height)), None)


def _send_set_frame(target: c_ptr, x: float, y: float, width: float, height: float) -> None:
    call_c_abi(global_load_ptr("pcc_gui_objc_send_fn"), "void", ("ptr", "ptr", "{f64,f64,f64,f64}"),
               (target, _sel(cstr("setFrame:")), (x, y, width, height)), None)


def _send_f(target: c_ptr, name: c_ptr, value: float) -> None:
    call_c_abi(global_load_ptr("pcc_gui_objc_send_fn"), "void", ("ptr", "ptr", "f64"), (target, _sel(name), value), None)


def _send_float_result(target: c_ptr, name: c_ptr) -> float:
    out = stack_alloc(8)
    call_c_abi(global_load_ptr("pcc_gui_objc_send_fn"), "f64", ("ptr", "ptr"), (target, _sel(name)), out)
    return load_f64(out, 0)


def _send_p_flag_result(target: c_ptr, name: c_ptr, arg: c_ptr) -> int:
    out = stack_alloc(8)
    call_c_abi(global_load_ptr("pcc_gui_objc_send_fn"), "i8", ("ptr", "ptr", "ptr"), (target, _sel(name), arg), out)
    return load_i8(out, 0) & 1


def _pool_push() -> c_ptr:
    out = stack_alloc(8)
    call_c_abi(global_load_ptr("pcc_gui_objc_pool_push_fn"), "ptr", (), (), out)
    return load_ptr(out, 0)


def _pool_pop(pool: c_ptr) -> None:
    call_c_abi(global_load_ptr("pcc_gui_objc_pool_pop_fn"), "void", ("ptr",), (pool,), None)


def _is_main_thread() -> int:
    out = stack_alloc(8)
    call_c_abi(global_load_ptr("pcc_gui_objc_main_thread_fn"), "i32", (), (), out)
    return load_i32(out, 0)


def _string(text: c_ptr) -> c_ptr:
    return _send_p(_class(cstr("NSString")), cstr("stringWithUTF8String:"), text)


def _app() -> c_ptr:
    return _send(_class(cstr("NSApplication")), cstr("sharedApplication"))


def _set_error(message: c_ptr) -> None:
    error = global_load_ptr("pcc_gui_metal_error")
    if ptr_is_null(error):
        return
    index: int = 0
    while index < _ERROR_BYTES - 1:
        byte = load_i8(message, index)
        store_i8(error, index, byte)
        if byte == 0:
            return
        index += 1
    store_i8(error, _ERROR_BYTES - 1, 0)


def _set_error_from(message: c_ptr, error_object: c_ptr) -> None:
    """Prefer the NSError's description, like the bridge."""
    if not ptr_is_null(error_object):
        description = _send(error_object, cstr("localizedDescription"))
        if not ptr_is_null(description):
            text = _send(description, cstr("UTF8String"))
            if not ptr_is_null(text):
                _set_error(text)
                return
    _set_error(message)


def _clear_error() -> None:
    error = global_load_ptr("pcc_gui_metal_error")
    if not ptr_is_null(error):
        store_i8(error, 0, 0)


# ---- window lifetime ----------------------------------------------------------

def _slots() -> int:
    return load_i64(global_addr("pcc_gui_metal_window_slots"), 0)


def _track(window: c_ptr) -> int:
    """Record a live handle, doubling the table when it is full."""
    table = global_load_ptr("pcc_gui_metal_windows")
    slots = _slots()
    index: int = 0
    while index < slots:
        if load_i64(table, index * 8) == 0:
            store_ptr(table, index * 8, window)
            return 0
        index += 1
    grown = calloc(slots * 2, 8)
    if ptr_is_null(grown):
        return -1
    memcpy(grown, table, slots * 8)
    store_ptr(grown, slots * 8, window)
    global_store_ptr("pcc_gui_metal_windows", grown)
    store_i64(global_addr("pcc_gui_metal_window_slots"), 0, slots * 2)
    free(table)
    return 0


def _forget(address: int) -> None:
    table = global_load_ptr("pcc_gui_metal_windows")
    if ptr_is_null(table):
        return
    slots = _slots()
    index: int = 0
    while index < slots:
        if load_i64(table, index * 8) == address:
            store_i64(table, index * 8, 0)
        index += 1


def _tracked(address: int) -> int:
    table = global_load_ptr("pcc_gui_metal_windows")
    if ptr_is_null(table):
        return 0
    slots = _slots()
    index: int = 0
    while index < slots:
        if load_i64(table, index * 8) == address:
            return 1
        index += 1
    return 0


@c_abi_typed_export("pcc_gui_metal_window_will_close", "void", ("ptr", "ptr", "ptr"))
def pcc_gui_metal_window_will_close(observer: c_ptr, command: c_ptr, notification: c_ptr) -> None:
    """NSWindowWillCloseNotification: retire the handle without a delegate."""
    window = _send(notification, cstr("object"))
    if not ptr_is_null(window):
        _forget(ptr_to_int(window))


def _install_close_observer() -> int:
    if not ptr_is_null(global_load_ptr("pcc_gui_metal_observer")):
        return 0
    objc = dynamic_library_open(cstr("/usr/lib/libobjc.A.dylib"))
    allocate = dynamic_library_symbol(objc, cstr("objc_allocateClassPair"))
    add_method = dynamic_library_symbol(objc, cstr("class_addMethod"))
    register = dynamic_library_symbol(objc, cstr("objc_registerClassPair"))
    out = stack_alloc(8)
    observer_class = _class(cstr("PccGuiPythonWindowObserver"))
    if ptr_is_null(observer_class):
        call_c_abi(allocate, "ptr", ("ptr", "ptr", "i64"),
                   (_class(cstr("NSObject")), cstr("PccGuiPythonWindowObserver"), 0), out)
        observer_class = load_ptr(out, 0)
        if ptr_is_null(observer_class):
            return -1
        call_c_abi(add_method, "i8", ("ptr", "ptr", "ptr", "ptr"),
                   (observer_class, _sel(cstr("pccWindowWillClose:")),
                    function_addr("pcc_gui_metal_window_will_close"), cstr("v@:@")), out)
        call_c_abi(register, "void", ("ptr",), (observer_class,), None)
    observer = _send(_send(observer_class, cstr("alloc")), cstr("init"))
    center = _send(_class(cstr("NSNotificationCenter")), cstr("defaultCenter"))
    call_c_abi(global_load_ptr("pcc_gui_objc_send_fn"), "void", ("ptr", "ptr", "ptr", "ptr", "ptr", "ptr"),
               (center, _sel(cstr("addObserver:selector:name:object:")), observer,
                _sel(cstr("pccWindowWillClose:")), global_load_ptr("pcc_gui_objc_close_notification"), null()), None)
    global_store_ptr("pcc_gui_metal_observer", observer)
    return 0


def _add_item(menu: c_ptr, title: c_ptr, action: c_ptr, key: c_ptr) -> None:
    _send_ppp(menu, cstr("addItemWithTitle:action:keyEquivalent:"), title, _sel(action), _string(key))


def _install_app_menu(name: c_ptr) -> None:
    """The bridge's default menus; another window keeps the current menu."""
    app = _app()
    if not ptr_is_null(_send(app, cstr("mainMenu"))):
        return
    main_menu = _send(_send(_class(cstr("NSMenu")), cstr("alloc")), cstr("init"))
    app_item = _send(_send(_class(cstr("NSMenuItem")), cstr("alloc")), cstr("init"))
    _send_p(main_menu, cstr("addItem:"), app_item)
    app_menu = _send(_send(_class(cstr("NSMenu")), cstr("alloc")), cstr("init"))
    _send_ppp(app_menu, cstr("addItemWithTitle:action:keyEquivalent:"),
              _send_p(_string(cstr("About ")), cstr("stringByAppendingString:"), name),
              _sel(cstr("orderFrontStandardAboutPanel:")), _string(cstr("")))
    _send_p(app_menu, cstr("addItem:"), _send(_class(cstr("NSMenuItem")), cstr("separatorItem")))
    _send_ppp(app_menu, cstr("addItemWithTitle:action:keyEquivalent:"),
              _send_p(_string(cstr("Quit ")), cstr("stringByAppendingString:"), name),
              _sel(cstr("terminate:")), _string(cstr("q")))
    _send_p(app_item, cstr("setSubmenu:"), app_menu)
    window_item = _send(_send(_class(cstr("NSMenuItem")), cstr("alloc")), cstr("init"))
    _send_p(main_menu, cstr("addItem:"), window_item)
    window_menu = _send(_send(_class(cstr("NSMenu")), cstr("alloc")), cstr("init"))
    _add_item(window_menu, _string(cstr("Minimize")), cstr("performMiniaturize:"), cstr("m"))
    _add_item(window_menu, _string(cstr("Zoom")), cstr("performZoom:"), cstr(""))
    _send_p(window_item, cstr("setSubmenu:"), window_menu)
    edit_item = _send(_send(_class(cstr("NSMenuItem")), cstr("alloc")), cstr("init"))
    _send_p(main_menu, cstr("addItem:"), edit_item)
    edit_menu = _send_p(_send(_class(cstr("NSMenu")), cstr("alloc")), cstr("initWithTitle:"), _string(cstr("Edit")))
    _add_item(edit_menu, _string(cstr("Cut")), cstr("cut:"), cstr("x"))
    _add_item(edit_menu, _string(cstr("Copy")), cstr("copy:"), cstr("c"))
    _add_item(edit_menu, _string(cstr("Paste")), cstr("paste:"), cstr("v"))
    _send_p(edit_menu, cstr("addItem:"), _send(_class(cstr("NSMenuItem")), cstr("separatorItem")))
    _add_item(edit_menu, _string(cstr("Select All")), cstr("selectAll:"), cstr("a"))
    _send_p(edit_item, cstr("setSubmenu:"), edit_menu)
    _send_p(app, cstr("setMainMenu:"), main_menu)
    _send_i(app, cstr("setActivationPolicy:"), 0)
    # The menu bar retains the menus and items; drop the creation references.
    _send(app_item, cstr("release"))
    _send(app_menu, cstr("release"))
    _send(window_item, cstr("release"))
    _send(window_menu, cstr("release"))
    _send(edit_item, cstr("release"))
    _send(edit_menu, cstr("release"))
    _send(main_menu, cstr("release"))


def _device() -> c_ptr:
    device = global_load_ptr("pcc_gui_metal_device")
    if ptr_is_null(device):
        out = stack_alloc(8)
        call_c_abi(global_load_ptr("pcc_gui_metal_device_fn"), "ptr", (), (), out)
        device = load_ptr(out, 0)
        if not ptr_is_null(device):
            global_store_ptr("pcc_gui_metal_queue", _send(device, cstr("newCommandQueue")))
        global_store_ptr("pcc_gui_metal_device", device)
    return device


@c_abi_typed_export("pcc_gui_metal_window_create", "ptr", ("ptr", "i64", "i64"))
def pcc_gui_metal_window_create(title: c_ptr, width: int, height: int) -> c_ptr:
    if pcc_gui_objc_open() != 0:
        return null()
    pool = _pool_push()
    app = _app()
    _send_i(app, cstr("setActivationPolicy:"), 0)
    if ptr_is_null(title):
        name = _string(cstr("pcc"))
    else:
        name = _string(title)
    _install_app_menu(name)
    if _install_close_observer() != 0:
        _pool_pop(pool)
        return null()
    window = _send(_class(cstr("NSWindow")), cstr("alloc"))
    out = stack_alloc(8)
    call_c_abi(global_load_ptr("pcc_gui_objc_send_fn"), "ptr",
               ("ptr", "ptr", "{f64,f64,f64,f64}", "i64", "i64", "i8"),
               (window, _sel(cstr("initWithContentRect:styleMask:backing:defer:")),
                (0.0, 0.0, float(width), float(height)), 15, 2, 0), out)
    window = load_ptr(out, 0)
    if ptr_is_null(window):
        _pool_pop(pool)
        return null()
    # The returned handle owns this +1; close releases it, not AppKit.
    _send_flag(window, cstr("setReleasedWhenClosed:"), 0)
    if not ptr_is_null(title):
        _send_p(window, cstr("setTitle:"), _string(title))
    _send(window, cstr("center"))
    layer = _send(_class(cstr("CAMetalLayer")), cstr("layer"))
    _send_p(layer, cstr("setDevice:"), _device())
    _send_i(layer, cstr("setPixelFormat:"), _PIXEL_BGRA8)
    _send_flag(layer, cstr("setFramebufferOnly:"), 1)
    _send_set_size(layer, cstr("setDrawableSize:"), float(width), float(height))
    # A layer-backed content view holds a layer-hosting Metal subview, so
    # native controls can be siblings above it (setLayer: before wantsLayer).
    content = _send(window, cstr("contentView"))
    _send_flag(content, cstr("setWantsLayer:"), 1)
    white = _send(_send(_class(cstr("NSColor")), cstr("whiteColor")), cstr("CGColor"))
    _send_p(_send(content, cstr("layer")), cstr("setBackgroundColor:"), white)
    bounds = stack_alloc(32)
    _send_rect(content, cstr("bounds"), bounds)
    view = _send(_class(cstr("NSView")), cstr("alloc"))
    call_c_abi(global_load_ptr("pcc_gui_objc_send_fn"), "ptr", ("ptr", "ptr", "{f64,f64,f64,f64}"),
               (view, _sel(cstr("initWithFrame:")),
                (load_f64(bounds, 0), load_f64(bounds, 8), load_f64(bounds, 16), load_f64(bounds, 24))), out)
    view = load_ptr(out, 0)
    _send_p(view, cstr("setLayer:"), layer)
    _send_flag(view, cstr("setWantsLayer:"), 1)
    _send_i(view, cstr("setAutoresizingMask:"), 18)
    _send_p(content, cstr("addSubview:"), view)
    # The module keeps the surface of the newest window, like the bridge.
    _replace_surface(_send(layer, cstr("retain")), view)
    if _track(window) != 0:
        # Without a lifetime record the handle could not report itself live.
        pcc_gui_metal_window_close(window)
        _pool_pop(pool)
        return null()
    _pool_pop(pool)
    return window


def _replace_surface(layer: c_ptr, view: c_ptr) -> None:
    old_layer = global_load_ptr("pcc_gui_metal_layer")
    old_view = global_load_ptr("pcc_gui_metal_view")
    global_store_ptr("pcc_gui_metal_layer", layer)
    global_store_ptr("pcc_gui_metal_view", view)
    if not ptr_is_null(old_layer):
        _send(old_layer, cstr("release"))
    if not ptr_is_null(old_view):
        _send(old_view, cstr("release"))


@c_abi_typed_export("pcc_gui_metal_window_show", "i64", ("ptr",))
def pcc_gui_metal_window_show(window: c_ptr) -> int:
    if ptr_is_null(window) or pcc_gui_objc_open() != 0:
        return -1
    pool = _pool_push()
    app = _app()
    _send_p(window, cstr("makeKeyAndOrderFront:"), null())
    _send(window, cstr("makeKeyWindow"))
    _send_flag(app, cstr("activateIgnoringOtherApps:"), 1)
    _send_i(app, cstr("setActivationPolicy:"), 0)
    _pool_pop(pool)
    return 0


def _next_event(app: c_ptr, seconds: float) -> c_ptr:
    deadline = stack_alloc(8)
    call_c_abi(global_load_ptr("pcc_gui_objc_send_fn"), "ptr", ("ptr", "ptr", "f64"),
               (_class(cstr("NSDate")), _sel(cstr("dateWithTimeIntervalSinceNow:")), seconds), deadline)
    out = stack_alloc(8)
    call_c_abi(global_load_ptr("pcc_gui_objc_send_fn"), "ptr", ("ptr", "ptr", "i64", "ptr", "ptr", "i8"),
               (app, _sel(cstr("nextEventMatchingMask:untilDate:inMode:dequeue:")), -1,
                load_ptr(deadline, 0), global_load_ptr("pcc_gui_objc_default_mode"), 1), out)
    return load_ptr(out, 0)


def _remember_click(event: c_ptr) -> None:
    point = stack_alloc(16)
    call_c_abi(global_load_ptr("pcc_gui_objc_send_fn"), "{f64,f64}", ("ptr", "ptr"),
               (event, _sel(cstr("locationInWindow"))), point)
    window = _send(event, cstr("window"))
    height = 0.0
    if not ptr_is_null(window):
        bounds = stack_alloc(32)
        _send_rect(_send(window, cstr("contentView")), cstr("bounds"), bounds)
        height = load_f64(bounds, 24)
    # Top-left origin like the renderer, packed as (y << 32) | x. y is negative
    # above the content view (the title bar), so it keeps its sign as a signed
    # 32-bit word and the packed value stays within i64.
    x = int(load_f64(point, 0)) & 0xFFFFFFFF
    y = ((int(height - load_f64(point, 8)) & 0xFFFFFFFF) ^ 0x80000000) - 0x80000000
    store_i64(global_addr("pcc_gui_metal_last_click"), 0, (y << 32) | x)


@c_abi_typed_export("pcc_gui_metal_run_loop_pump", "i64", ())
def pcc_gui_metal_run_loop_pump() -> int:
    """Dispatch queued events and wait up to 20 ms for the next one."""
    if pcc_gui_objc_open() != 0:
        return 0
    pool = _pool_push()
    app = _app()
    event = _next_event(app, 0.020)
    while not ptr_is_null(event):
        kind = _send_int_result(event, cstr("type"))
        if kind == _EVENT_LEFT_MOUSE_DOWN:
            _remember_click(event)
        if (kind != _EVENT_MOUSE_MOVED and kind != _EVENT_MOUSE_ENTERED
                and kind != _EVENT_MOUSE_EXITED and kind != _EVENT_CURSOR_UPDATE):
            _send_p(app, cstr("sendEvent:"), event)
            _send(app, cstr("updateWindows"))
        event = _next_event(app, 0.001)
    _pool_pop(pool)
    return 0


# ---- Metal rectangles -------------------------------------------------------

def _pipeline(device: c_ptr, pixel_format: int) -> c_ptr:
    """Compile the shader once per pixel format; NULL with the error set."""
    if pixel_format == _PIXEL_BGRA8:
        cached = global_load_ptr("pcc_gui_metal_pipeline_bgra")
    else:
        cached = global_load_ptr("pcc_gui_metal_pipeline_rgba")
    if not ptr_is_null(cached):
        return cached
    error = stack_alloc(8)
    store_ptr(error, 0, null())
    # One instanced quad per rectangle: the shader reads the rectangle and its
    # colour, so the CPU uploads the caller's records without expanding them.
    source = cstr(
        "#include <metal_stdlib>\n"
        "using namespace metal;\n"
        "struct VOut { float4 position [[position]]; float4 color; };\n"
        "vertex VOut pcc_rect_vs(uint vid [[vertex_id]], uint iid [[instance_id]],\n"
        "                        const device int4 *rects [[buffer(0)]],\n"
        "                        const device uchar4 *colors [[buffer(1)]],\n"
        "                        constant int2 &size [[buffer(2)]]) {\n"
        "    const float2 corner[6] = { float2(0,0), float2(1,0), float2(1,1),\n"
        "                               float2(0,0), float2(1,1), float2(0,1) };\n"
        "    int4 r = rects[iid];\n"
        "    float2 p = float2(r.xy) + corner[vid] * float2(r.zw);\n"
        "    float2 s = float2(size);\n"
        "    VOut out;\n"
        "    out.position = float4(float2(p.x / s.x, 1.0 - p.y / s.y) * 2.0 - 1.0, 0.0, 1.0);\n"
        "    out.color = float4(colors[iid]) / 255.0;\n"
        "    return out;\n"
        "}\n"
        "fragment float4 pcc_rect_fs(VOut in [[stage_in]]) { return in.color; }\n"
    )
    library = _send_ppp(device, cstr("newLibraryWithSource:options:error:"), _string(source), null(), error)
    if ptr_is_null(library):
        _set_error_from(cstr("newLibraryWithSource failed"), load_ptr(error, 0))
        return null()
    vertex = _send_p(library, cstr("newFunctionWithName:"), _string(cstr("pcc_rect_vs")))
    fragment = _send_p(library, cstr("newFunctionWithName:"), _string(cstr("pcc_rect_fs")))
    if ptr_is_null(vertex) or ptr_is_null(fragment):
        _set_error(cstr("newFunctionWithName failed"))
        return null()
    descriptor = _send(_send(_class(cstr("MTLRenderPipelineDescriptor")), cstr("alloc")), cstr("init"))
    _send_p(descriptor, cstr("setVertexFunction:"), vertex)
    _send_p(descriptor, cstr("setFragmentFunction:"), fragment)
    attachment = _send_i(_send(descriptor, cstr("colorAttachments")), cstr("objectAtIndexedSubscript:"), 0)
    _send_i(attachment, cstr("setPixelFormat:"), pixel_format)
    store_ptr(error, 0, null())
    pipeline = _send_pp(device, cstr("newRenderPipelineStateWithDescriptor:error:"), descriptor, error)
    _send(descriptor, cstr("release"))
    _send(vertex, cstr("release"))
    _send(fragment, cstr("release"))
    _send(library, cstr("release"))
    if ptr_is_null(pipeline):
        _set_error_from(cstr("newRenderPipelineStateWithDescriptor failed"), load_ptr(error, 0))
        return null()
    if pixel_format == _PIXEL_BGRA8:
        global_store_ptr("pcc_gui_metal_pipeline_bgra", pipeline)
    else:
        global_store_ptr("pcc_gui_metal_pipeline_rgba", pipeline)
    return pipeline


def _encode(device: c_ptr, texture: c_ptr, rects: c_ptr, colors: c_ptr, count: int, width: int, height: int, pixel_format: int) -> c_ptr:
    """Encode one cleared pass of instanced rectangles; return the command buffer."""
    pipeline = _pipeline(device, pixel_format)
    if ptr_is_null(pipeline):
        return null()
    packed = calloc(count, 16)
    if ptr_is_null(packed):
        _set_error(cstr("calloc failed"))
        return null()
    index: int = 0
    while index < count:
        store_i32(packed, index * 16, load_i64(rects, index * 32))
        store_i32(packed, index * 16 + 4, load_i64(rects, index * 32 + 8))
        store_i32(packed, index * 16 + 8, load_i64(rects, index * 32 + 16))
        store_i32(packed, index * 16 + 12, load_i64(rects, index * 32 + 24))
        index += 1
    out = stack_alloc(8)
    call_c_abi(global_load_ptr("pcc_gui_objc_send_fn"), "ptr", ("ptr", "ptr", "ptr", "i64", "i64"),
               (device, _sel(cstr("newBufferWithBytes:length:options:")), packed, count * 16, 0), out)
    rect_buffer = load_ptr(out, 0)
    call_c_abi(global_load_ptr("pcc_gui_objc_send_fn"), "ptr", ("ptr", "ptr", "ptr", "i64", "i64"),
               (device, _sel(cstr("newBufferWithBytes:length:options:")), colors, count * 4, 0), out)
    color_buffer = load_ptr(out, 0)
    free(packed)
    if ptr_is_null(rect_buffer) or ptr_is_null(color_buffer):
        _set_error(cstr("newBufferWithBytes failed"))
        return null()
    size = stack_alloc(8)
    store_i32(size, 0, width)
    store_i32(size, 4, height)
    pass_descriptor = _send(_class(cstr("MTLRenderPassDescriptor")), cstr("renderPassDescriptor"))
    attachment = _send_i(_send(pass_descriptor, cstr("colorAttachments")), cstr("objectAtIndexedSubscript:"), 0)
    _send_p(attachment, cstr("setTexture:"), texture)
    _send_i(attachment, cstr("setLoadAction:"), 2)
    _send_i(attachment, cstr("setStoreAction:"), 1)
    call_c_abi(global_load_ptr("pcc_gui_objc_send_fn"), "void", ("ptr", "ptr", "{f64,f64,f64,f64}"),
               (attachment, _sel(cstr("setClearColor:")), (0.0, 0.0, 0.0, 1.0)), None)
    commands = _send(global_load_ptr("pcc_gui_metal_queue"), cstr("commandBuffer"))
    encoder = _send_p(commands, cstr("renderCommandEncoderWithDescriptor:"), pass_descriptor)
    _send_p(encoder, cstr("setRenderPipelineState:"), pipeline)
    call_c_abi(global_load_ptr("pcc_gui_objc_send_fn"), "void", ("ptr", "ptr", "ptr", "i64", "i64"),
               (encoder, _sel(cstr("setVertexBuffer:offset:atIndex:")), rect_buffer, 0, 0), None)
    call_c_abi(global_load_ptr("pcc_gui_objc_send_fn"), "void", ("ptr", "ptr", "ptr", "i64", "i64"),
               (encoder, _sel(cstr("setVertexBuffer:offset:atIndex:")), color_buffer, 0, 1), None)
    call_c_abi(global_load_ptr("pcc_gui_objc_send_fn"), "void", ("ptr", "ptr", "ptr", "i64", "i64"),
               (encoder, _sel(cstr("setVertexBytes:length:atIndex:")), size, 8, 2), None)
    call_c_abi(global_load_ptr("pcc_gui_objc_send_fn"), "void", ("ptr", "ptr", "i64", "i64", "i64", "i64"),
               (encoder, _sel(cstr("drawPrimitives:vertexStart:vertexCount:instanceCount:")), 3, 0, 6, count), None)
    _send(encoder, cstr("endEncoding"))
    # The command buffer retains its encoder resources until it completes.
    _send(rect_buffer, cstr("release"))
    _send(color_buffer, cstr("release"))
    return commands


@c_abi_typed_export("pcc_gui_metal_window_render", "i64", ("ptr", "ptr", "ptr", "i64", "i64", "i64"))
def pcc_gui_metal_window_render(window: c_ptr, rects: c_ptr, colors: c_ptr, count: int, width: int, height: int) -> int:
    if pcc_gui_objc_open() != 0:
        return 2
    _clear_error()
    if ptr_is_null(window) or ptr_is_null(rects) or ptr_is_null(colors) or count <= 0:
        _set_error(cstr("missing args"))
        return 2
    layer = global_load_ptr("pcc_gui_metal_layer")
    if ptr_is_null(layer):
        _set_error(cstr("window has no CAMetalLayer"))
        return 3
    pool = _pool_push()
    # The Metal subview and its layer follow the content bounds.
    bounds = stack_alloc(32)
    _send_rect(_send(window, cstr("contentView")), cstr("bounds"), bounds)
    _send_set_rect(global_load_ptr("pcc_gui_metal_view"), cstr("setFrame:"), bounds)
    _send_set_rect(layer, cstr("setFrame:"), bounds)
    _send_set_size(layer, cstr("setDrawableSize:"), float(width), float(height))
    drawable = _send(layer, cstr("nextDrawable"))
    if ptr_is_null(drawable):
        _set_error(cstr("nextDrawable returned nil"))
        _pool_pop(pool)
        return 4
    texture = _send(drawable, cstr("texture"))
    commands = _encode(_send(layer, cstr("device")), texture, rects, colors, count, width, height,
                       _send_int_result(texture, cstr("pixelFormat")))
    if ptr_is_null(commands):
        _pool_pop(pool)
        return 5
    _send_p(commands, cstr("presentDrawable:"), drawable)
    _send(commands, cstr("commit"))
    _send(commands, cstr("waitUntilCompleted"))
    _pool_pop(pool)
    return 0


@c_abi_typed_export("pcc_gui_metal_render_offscreen", "i64", ("ptr", "ptr", "i64", "i64", "i64", "ptr", "i64"))
def pcc_gui_metal_render_offscreen(rects: c_ptr, colors: c_ptr, count: int, width: int, height: int, pixels: c_ptr, capacity: int) -> int:
    """Render into an RGBA8 texture and copy its rows into ``pixels``."""
    if pcc_gui_objc_open() != 0:
        return 4
    _clear_error()
    if ptr_is_null(rects) or ptr_is_null(colors) or count <= 0:
        _set_error(cstr("missing rects/colors"))
        return 2
    if width <= 0 or height <= 0 or ptr_is_null(pixels) or capacity < width * height * 4:
        _set_error(cstr("bad size or output buffer"))
        return 3
    pool = _pool_push()
    device = _device()
    if ptr_is_null(device):
        _set_error(cstr("MTLCreateSystemDefaultDevice returned nil"))
        _pool_pop(pool)
        return 4
    out = stack_alloc(8)
    call_c_abi(global_load_ptr("pcc_gui_objc_send_fn"), "ptr", ("ptr", "ptr", "i64", "i64", "i64", "i8"),
               (_class(cstr("MTLTextureDescriptor")),
                _sel(cstr("texture2DDescriptorWithPixelFormat:width:height:mipmapped:")),
                _PIXEL_RGBA8, width, height, 0), out)
    descriptor = load_ptr(out, 0)
    _send_i(descriptor, cstr("setUsage:"), 5)
    texture = _send_p(device, cstr("newTextureWithDescriptor:"), descriptor)
    if ptr_is_null(texture):
        _set_error(cstr("newTextureWithDescriptor failed"))
        _pool_pop(pool)
        return 8
    commands = _encode(device, texture, rects, colors, count, width, height, _PIXEL_RGBA8)
    if ptr_is_null(commands):
        _send(texture, cstr("release"))
        _pool_pop(pool)
        return 5
    _send(commands, cstr("commit"))
    _send(commands, cstr("waitUntilCompleted"))
    call_c_abi(global_load_ptr("pcc_gui_objc_send_fn"), "void",
               ("ptr", "ptr", "ptr", "i64", "{i64,i64,i64,i64,i64,i64}", "i64"),
               (texture, _sel(cstr("getBytes:bytesPerRow:fromRegion:mipmapLevel:")), pixels, width * 4,
                (0, 0, 0, width, height, 1), 0), None)
    _send(texture, cstr("release"))
    _pool_pop(pool)
    return 0


@c_abi_typed_export("pcc_gui_metal_render_copy_last_error", "i64", ("ptr", "i64"))
def pcc_gui_metal_render_copy_last_error(out: c_ptr, capacity: int) -> int:
    if ptr_is_null(out) or capacity <= 0:
        return 2
    error = global_load_ptr("pcc_gui_metal_error")
    index: int = 0
    while index < capacity - 1 and not ptr_is_null(error) and index < _ERROR_BYTES:
        byte = load_i8(error, index)
        if byte == 0:
            break
        store_i8(out, index, byte)
        index += 1
    store_i8(out, index, 0)
    return 0


# ---- queries and close ------------------------------------------------------

@c_abi_typed_export("pcc_gui_metal_window_size", "i64", ("ptr", "ptr", "ptr"))
def pcc_gui_metal_window_size(window: c_ptr, width_out: c_ptr, height_out: c_ptr) -> int:
    if ptr_is_null(window) or ptr_is_null(width_out) or ptr_is_null(height_out) or pcc_gui_objc_open() != 0:
        return 2
    pool = _pool_push()
    bounds = stack_alloc(32)
    _send_rect(_send(window, cstr("contentView")), cstr("bounds"), bounds)
    store_i64(width_out, 0, int(load_f64(bounds, 16)))
    store_i64(height_out, 0, int(load_f64(bounds, 24)))
    _pool_pop(pool)
    return 0


@c_abi_typed_export("pcc_gui_metal_window_poll_click", "i64", ("ptr", "ptr", "ptr"))
def pcc_gui_metal_window_poll_click(window: c_ptr, x_out: c_ptr, y_out: c_ptr) -> int:
    if ptr_is_null(x_out) or ptr_is_null(y_out):
        return 0
    packed = load_i64(global_addr("pcc_gui_metal_last_click"), 0)
    if packed == 0:
        return 0
    x = packed & 0xFFFFFFFF
    y = (packed >> 32) & 0xFFFFFFFF
    if x >= 0x80000000:
        x -= 0x100000000
    if y >= 0x80000000:
        y -= 0x100000000
    store_i64(x_out, 0, x)
    store_i64(y_out, 0, y)
    store_i64(global_addr("pcc_gui_metal_last_click"), 0, 0)
    return 1


@c_abi_typed_export("pcc_gui_metal_window_is_closed", "i64", ("ptr",))
def pcc_gui_metal_window_is_closed(window: c_ptr) -> int:
    """Lifetime, not visibility: hidden or minimised windows stay live."""
    if ptr_is_null(window):
        return 1
    if pcc_gui_objc_open() != 0:
        return 1
    if _is_main_thread() == 0:
        return -1
    if _tracked(ptr_to_int(window)) == 1:
        return 0
    return 1


@c_abi_typed_export("pcc_gui_metal_window_focus_state", "i64", ("ptr", "ptr", "ptr"))
def pcc_gui_metal_window_focus_state(window: c_ptr, key_out: c_ptr, active_out: c_ptr) -> int:
    if ptr_is_null(window) or ptr_is_null(key_out) or ptr_is_null(active_out) or pcc_gui_objc_open() != 0:
        return 2
    if _is_main_thread() == 0:
        return 2
    pool = _pool_push()
    key = _send_flag_result(window, cstr("isKeyWindow"))
    active = _send_flag_result(_app(), cstr("isActive"))
    store_i32(key_out, 0, key)
    store_i32(active_out, 0, active)
    _pool_pop(pool)
    return 0


@c_abi_typed_export("pcc_gui_metal_window_capture", "i64", ("ptr", "ptr"))
def pcc_gui_metal_window_capture(window: c_ptr, path: c_ptr) -> int:
    if ptr_is_null(window) or ptr_is_null(path) or pcc_gui_objc_open() != 0:
        return 2
    pool = _pool_push()
    content = _send(window, cstr("contentView"))
    bounds = stack_alloc(32)
    _send_rect(content, cstr("bounds"), bounds)
    out = stack_alloc(8)
    call_c_abi(global_load_ptr("pcc_gui_objc_send_fn"), "ptr", ("ptr", "ptr", "{f64,f64,f64,f64}"),
               (content, _sel(cstr("bitmapImageRepForCachingDisplayInRect:")),
                (load_f64(bounds, 0), load_f64(bounds, 8), load_f64(bounds, 16), load_f64(bounds, 24))), out)
    rep = load_ptr(out, 0)
    if ptr_is_null(rep):
        _pool_pop(pool)
        return 3
    call_c_abi(global_load_ptr("pcc_gui_objc_send_fn"), "void", ("ptr", "ptr", "{f64,f64,f64,f64}", "ptr"),
               (content, _sel(cstr("cacheDisplayInRect:toBitmapImageRep:")),
                (load_f64(bounds, 0), load_f64(bounds, 8), load_f64(bounds, 16), load_f64(bounds, 24)), rep), None)
    call_c_abi(global_load_ptr("pcc_gui_objc_send_fn"), "ptr", ("ptr", "ptr", "i64", "ptr"),
               (rep, _sel(cstr("representationUsingType:properties:")), 4,
                _send(_class(cstr("NSDictionary")), cstr("dictionary"))), out)
    png = load_ptr(out, 0)
    if ptr_is_null(png):
        _pool_pop(pool)
        return 4
    call_c_abi(global_load_ptr("pcc_gui_objc_send_fn"), "i8", ("ptr", "ptr", "ptr", "i8"),
               (png, _sel(cstr("writeToFile:atomically:")), _string(path), 1), out)
    _pool_pop(pool)
    return 0


# ---- window text -------------------------------------------------------------

def _text_open() -> int:
    """Resolve the slot tables and text entry points once; 0 when complete."""
    if not ptr_is_null(global_load_ptr("pcc_gui_metal_text_fields")):
        return 0
    appkit = dynamic_library_open(cstr("/System/Library/Frameworks/AppKit.framework/AppKit"))
    graphics = dynamic_library_open(cstr("/System/Library/Frameworks/CoreGraphics.framework/CoreGraphics"))
    create = _symbol(graphics, cstr("CGColorCreateGenericRGB"))
    release = _symbol(graphics, cstr("CGColorRelease"))
    foreground = _symbol(appkit, cstr("NSForegroundColorAttributeName"))
    background = _symbol(appkit, cstr("NSBackgroundColorAttributeName"))
    font = _symbol(appkit, cstr("NSFontAttributeName"))
    regular = _symbol(appkit, cstr("NSFontWeightRegular"))
    if (ptr_is_null(create) or ptr_is_null(release) or ptr_is_null(foreground)
            or ptr_is_null(background) or ptr_is_null(font) or ptr_is_null(regular)):
        return -1
    layers = calloc(_TEXT_SLOTS, 8)
    fields = calloc(_TEXT_SLOTS, 8)
    if ptr_is_null(layers) or ptr_is_null(fields):
        free(layers)
        free(fields)
        return -2
    global_store_ptr("pcc_gui_cg_color_create_fn", create)
    global_store_ptr("pcc_gui_cg_color_release_fn", release)
    global_store_ptr("pcc_gui_ns_foreground_attribute", load_ptr(foreground, 0))
    global_store_ptr("pcc_gui_ns_background_attribute", load_ptr(background, 0))
    global_store_ptr("pcc_gui_ns_font_attribute", load_ptr(font, 0))
    global_store_ptr("pcc_gui_ns_font_weight_regular", regular)
    global_store_ptr("pcc_gui_metal_text_layers", layers)
    # Published last: non-NULL fields mean the text state is complete.
    global_store_ptr("pcc_gui_metal_text_fields", fields)
    return 0


def _reset_text() -> None:
    """Release every slot; the views belong to a window that is closing."""
    layers = global_load_ptr("pcc_gui_metal_text_layers")
    fields = global_load_ptr("pcc_gui_metal_text_fields")
    if ptr_is_null(fields):
        return
    index: int = 0
    while index < _TEXT_SLOTS:
        layer = load_ptr(layers, index * 8)
        if not ptr_is_null(layer):
            _send(layer, cstr("release"))
            store_i64(layers, index * 8, 0)
        field = load_ptr(fields, index * 8)
        if not ptr_is_null(field):
            _send(field, cstr("release"))
            store_i64(fields, index * 8, 0)
        index += 1


def _utf8_string(text: c_ptr, length: int) -> c_ptr:
    """An owned NSString of ``length`` UTF-8 bytes; NULL when they are invalid."""
    out = stack_alloc(8)
    call_c_abi(global_load_ptr("pcc_gui_objc_send_fn"), "ptr", ("ptr", "ptr", "ptr", "i64", "i64"),
               (_send(_class(cstr("NSString")), cstr("alloc")), _sel(cstr("initWithBytes:length:encoding:")),
                text, length, _UTF8), out)
    return load_ptr(out, 0)


def _srgb(red: float, green: float, blue: float, alpha: float) -> c_ptr:
    out = stack_alloc(8)
    call_c_abi(global_load_ptr("pcc_gui_objc_send_fn"), "ptr", ("ptr", "ptr", "f64", "f64", "f64", "f64"),
               (_class(cstr("NSColor")), _sel(cstr("colorWithSRGBRed:green:blue:alpha:")), red, green, blue, alpha), out)
    return load_ptr(out, 0)


def _add_attribute(text: c_ptr, name: c_ptr, value: c_ptr, location: int, length: int) -> None:
    call_c_abi(global_load_ptr("pcc_gui_objc_send_fn"), "void", ("ptr", "ptr", "ptr", "ptr", "{i64,i64}"),
               (text, _sel(cstr("addAttribute:value:range:")), name, value, (location, length)), None)


def _chrome_text(slot: int, text: c_ptr, length: int, font: int, x: int, y: int, view_height: float,
                 red: float, green: float, blue: float, alpha: float) -> int:
    """A text layer on the Metal surface, so clicks reach the drawn controls."""
    layers = global_load_ptr("pcc_gui_metal_text_layers")
    layer = load_ptr(layers, slot * 8)
    if ptr_is_null(text) or length <= 0:
        if not ptr_is_null(layer):
            _send_flag(layer, cstr("setHidden:"), 1)
        return 0
    if ptr_is_null(layer):
        layer = _send(_send(_class(cstr("CATextLayer")), cstr("layer")), cstr("retain"))
        _send_flag(layer, cstr("setWrapped:"), 0)
        _send_f(layer, cstr("setContentsScale:"),
                _send_float_result(_send(_class(cstr("NSScreen")), cstr("mainScreen")), cstr("backingScaleFactor")))
        _send_p(global_load_ptr("pcc_gui_metal_layer"), cstr("addSublayer:"), layer)
        store_ptr(layers, slot * 8, layer)
    string = _utf8_string(text, length)
    if ptr_is_null(string):
        return 3
    _send_p(layer, cstr("setString:"), string)
    _send(string, cstr("release"))
    _send_f(layer, cstr("setFontSize:"), float(font))
    out = stack_alloc(8)
    call_c_abi(global_load_ptr("pcc_gui_cg_color_create_fn"), "ptr", ("f64", "f64", "f64", "f64"),
               (red, green, blue, alpha), out)
    _send_p(layer, cstr("setForegroundColor:"), load_ptr(out, 0))
    call_c_abi(global_load_ptr("pcc_gui_cg_color_release_fn"), "void", ("ptr",), (load_ptr(out, 0),), None)
    _send_set_frame(layer, float(x), view_height - float(y) - float(font) - 4.0, 400.0, float(font) + 6.0)
    _send_flag(layer, cstr("setHidden:"), 0)
    return 0


def _highlight(field: c_ptr, text: c_ptr, string: c_ptr, start: int, span: int,
               color: c_ptr, font: c_ptr) -> None:
    """Show ``string`` with UTF-8 bytes [start, start + span) marked as a difference."""
    out = stack_alloc(8)
    call_c_abi(global_load_ptr("pcc_gui_objc_send_fn"), "ptr", ("ptr", "ptr", "ptr"),
               (_send(_class(cstr("NSMutableAttributedString")), cstr("alloc")),
                _sel(cstr("initWithString:")), string), out)
    marked = load_ptr(out, 0)
    total = _send_int_result(string, cstr("length"))
    _add_attribute(marked, global_load_ptr("pcc_gui_ns_foreground_attribute"), color, 0, total)
    if not ptr_is_null(font):
        _add_attribute(marked, global_load_ptr("pcc_gui_ns_font_attribute"), font, 0, total)
    # NSRange counts UTF-16 code units: measure the prefixes in that unit.
    before = _utf8_string(text, start)
    through = _utf8_string(text, start + span)
    first: int = 0
    if not ptr_is_null(before):
        first = _send_int_result(before, cstr("length"))
        _send(before, cstr("release"))
    last = first
    if not ptr_is_null(through):
        last = _send_int_result(through, cstr("length"))
        _send(through, cstr("release"))
    if last > total:
        last = total
    if first <= last:
        _add_attribute(marked, global_load_ptr("pcc_gui_ns_foreground_attribute"),
                       _srgb(0.80, 0.10, 0.12, 1.0), first, last - first)
        _add_attribute(marked, global_load_ptr("pcc_gui_ns_background_attribute"),
                       _srgb(1.0, 0.80, 0.80, 1.0), first, last - first)
    _send_p(field, cstr("setAttributedStringValue:"), marked)
    _send(marked, cstr("release"))


def _document_text(content: c_ptr, slot: int, text: c_ptr, params: c_ptr, length: int, font: int,
                   x: int, y: int, view_width: float, view_height: float,
                   red: float, green: float, blue: float, alpha: float) -> int:
    """A selectable text field; each property changes only when it differs."""
    fields = global_load_ptr("pcc_gui_metal_text_fields")
    field = load_ptr(fields, slot * 8)
    if ptr_is_null(text) or length <= 0:
        if not ptr_is_null(field):
            _send_flag(field, cstr("setHidden:"), 1)
        return 0
    if ptr_is_null(field):
        out = stack_alloc(8)
        call_c_abi(global_load_ptr("pcc_gui_objc_send_fn"), "ptr", ("ptr", "ptr", "{f64,f64,f64,f64}"),
                   (_send(_class(cstr("NSTextField")), cstr("alloc")), _sel(cstr("initWithFrame:")),
                    (0.0, 0.0, 0.0, 0.0)), out)
        field = load_ptr(out, 0)
        if ptr_is_null(field):
            return 3
        _send_flag(field, cstr("setBezeled:"), 0)
        _send_flag(field, cstr("setBordered:"), 0)
        _send_flag(field, cstr("setDrawsBackground:"), 0)
        _send_flag(field, cstr("setEditable:"), 0)
        _send_flag(field, cstr("setSelectable:"), 1)
        cell = _send(field, cstr("cell"))
        _send_flag(cell, cstr("setUsesSingleLineMode:"), 1)
        _send_i(cell, cstr("setLineBreakMode:"), _LINE_BREAK_BY_CLIPPING)
        _send_p(content, cstr("addSubview:"), field)
        # The slot owns the +1 from alloc; the content view holds its own.
        store_ptr(fields, slot * 8, field)
    string = _utf8_string(text, length)
    if ptr_is_null(string):
        return 3
    out = stack_alloc(8)
    call_c_abi(global_load_ptr("pcc_gui_objc_send_fn"), "ptr", ("ptr", "ptr", "f64", "f64"),
               (_class(cstr("NSFont")), _sel(cstr("monospacedSystemFontOfSize:weight:")), float(font),
                load_f64(global_load_ptr("pcc_gui_ns_font_weight_regular"), 0)), out)
    wanted = load_ptr(out, 0)
    if not ptr_is_null(wanted) and _send_p_flag_result(_send(field, cstr("font")), cstr("isEqual:"), wanted) == 0:
        _send_p(field, cstr("setFont:"), wanted)
    color = _srgb(red, green, blue, alpha)
    if _send_p_flag_result(_send(field, cstr("textColor")), cstr("isEqual:"), color) == 0:
        _send_p(field, cstr("setTextColor:"), color)
    # Setting the same text again would clear the user's selection.
    if _send_p_flag_result(_send(field, cstr("stringValue")), cstr("isEqualToString:"), string) == 0:
        start = load_i64(params, 24)
        span = load_i64(params, 32)
        if span > 0 and start >= 0:
            _highlight(field, text, string, start, span, color, wanted)
        else:
            _send_p(field, cstr("setStringValue:"), string)
    _send(string, cstr("release"))
    # Each field stays inside its own half, clear of the overview bar.
    half = view_width / 2.0
    width = view_width - float(x) - 18.0
    if float(x) < half:
        width = half - float(x) - 4.0
    if width < 8.0:
        width = 8.0
    top = view_height - float(y) - float(font) - 6.0
    frame = stack_alloc(32)
    _send_rect(field, cstr("frame"), frame)
    if (load_f64(frame, 0) != float(x) or load_f64(frame, 8) != top
            or load_f64(frame, 16) != width or load_f64(frame, 24) != float(font) + 8.0):
        _send_set_frame(field, float(x), top, width, float(font) + 8.0)
    if _send_flag_result(field, cstr("isHidden")) == 1:
        _send_flag(field, cstr("setHidden:"), 0)
    return 0


@c_abi_typed_export("pcc_gui_metal_window_text", "i64", ("ptr", "ptr", "ptr", "i64", "i64", "i64"))
def pcc_gui_metal_window_text(window: c_ptr, text: c_ptr, params: c_ptr, length: int, font: int, color: int) -> int:
    """Set or hide one slot: 2 for bad arguments, 3 for invalid UTF-8, 4 without AppKit."""
    if ptr_is_null(window) or ptr_is_null(params):
        return 2
    slot = load_i64(params, 0)
    if slot < 0 or slot >= _TEXT_SLOTS:
        return 2
    if pcc_gui_objc_open() != 0 or _text_open() != 0:
        return 4
    pool = _pool_push()
    content = _send(window, cstr("contentView"))
    bounds = stack_alloc(32)
    _send_rect(content, cstr("bounds"), bounds)
    red = float((color >> 16) & 255) / 255.0
    green = float((color >> 8) & 255) / 255.0
    blue = float(color & 255) / 255.0
    alpha = float((color >> 24) & 255) / 255.0
    x = load_i64(params, 8)
    y = load_i64(params, 16)
    result: int = 0
    if slot < _CHROME_SLOTS:
        result = _chrome_text(slot, text, length, font, x, y, load_f64(bounds, 24), red, green, blue, alpha)
    else:
        result = _document_text(content, slot, text, params, length, font, x, y,
                                load_f64(bounds, 16), load_f64(bounds, 24), red, green, blue, alpha)
    _pool_pop(pool)
    return result


@c_abi_typed_export("pcc_gui_metal_window_close", "i64", ("ptr",))
def pcc_gui_metal_window_close(window: c_ptr) -> int:
    if ptr_is_null(window) or pcc_gui_objc_open() != 0:
        return -1
    pool = _pool_push()
    view = global_load_ptr("pcc_gui_metal_view")
    owns_surface = 0
    if not ptr_is_null(view) and ptr_to_int(_send(view, cstr("window"))) == ptr_to_int(window):
        owns_surface = 1
    _send(window, cstr("close"))
    _forget(ptr_to_int(window))
    # The surface belongs to this window's view tree: drop it so the next
    # window does not draw into a dead layer.
    if owns_surface == 1:
        _reset_text()
        _replace_surface(null(), null())
        store_i64(global_addr("pcc_gui_metal_last_click"), 0, 0)
    _send(window, cstr("release"))
    _pool_pop(pool)
    return 0


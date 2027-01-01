"""Apple form host. Engine and view callbacks run on the same UI thread."""

import json
import sys

import pcc_gui_kit
from pcc_gui_form import Form
from pcc.extern import c_abi_typed_export, c_int32, c_int64, c_obj, c_ptr, c_rawptr, c_void, extern
from pcc.unsafe import (
    cstr, dynamic_library_open, dynamic_library_symbol, function_addr,
    load_i64, load_ptr, memcpy, ptr_add, ptr_is_null, ptr_to_int, stack_alloc, store_i64, store_ptr,
)

_new = extern("pcc_kit_surface_create", (c_int64,), c_int64)
_run = extern("pcc_kit_surface_run", (c_int64, c_ptr, c_ptr), c_int32)
_destroy = extern("pcc_kit_surface_destroy", (c_int64,), c_int32)
_create = extern("pcc_kit_create", (c_int64,), c_int64)
_remove = extern("pcc_kit_destroy_subtree", (c_int64,), c_int64)
_reorder = extern("pcc_kit_replace_children", (c_int64, c_ptr, c_int64), c_int32)
_copy = extern("pcc_kit_text_copy", (c_int64, c_int64, c_int64, c_ptr, c_int64, c_int64, c_int32), c_int32)
_role = extern("pcc_kit_control_role", (c_int64, c_int64), c_int32)
_click = extern("pcc_kit_handler", (c_int64, c_int32), c_void)
_type = extern("pcc_kit_key_handler", (c_int64, c_int32), c_void)
_commit = extern("pcc_kit_surface_commit", (c_int64, c_ptr, c_int64), c_int64)
_text = extern("py_str_new", (c_rawptr, c_int64), c_obj)
_utf8 = extern("py_str_utf8", (c_obj,), c_rawptr)
_length = extern("py_str_byte_len", (c_obj,), c_int64)
_host_call = extern("pcc_library_call", (
    c_int64, c_int64, c_int64, c_int64, c_int64, c_int64, c_int64, c_int64, c_int64,
), c_int64)
_interrupt = extern("pcc_thread_blocking_interrupt", (), c_rawptr)
_park = extern("pcc_thread_blocking_enter", (c_ptr,), c_int64)
_forms = {}
_setups = {}
_applications = {}


def _open_form(setup):
    handle = _new(512)
    if handle <= 0:
        raise RuntimeError("cannot create surface")
    try:
        _forms[handle] = Form(handle, setup)
        return handle
    except BaseException:
        _destroy(handle)
        raise


def _close_form(handle):
    form = _forms.pop(handle, None)
    if form is not None:
        try:
            form.close()
        finally:
            _destroy(handle)


class _Adapter:
    def create(self, parent):
        node = _create(parent)
        if node < 0:
            raise RuntimeError("surface node capacity exhausted")
        return node

    def remove(self, node):
        if _remove(node) < 0:
            raise RuntimeError("cannot remove a stale control")

    def update(self, row):
        text = row.text
        if _copy(row.node, 0, 0, _utf8(text), _length(text), 16, 0) != 0:
            raise RuntimeError("cannot copy control text")
        if _role(row.node, row.role) != 0:
            raise RuntimeError("invalid role")
        _click(row.node, 1 if row.enabled and (row.role in (4, 5) or row.role >= 8) else 0)
        _type(row.node, 1 if row.enabled and row.role == 3 else 0)

    def order(self, root, nodes):
        count = len(nodes)
        # One slot per node in the bounded form surface.
        if count >= 512:
            raise ValueError("form has more than 511 controls")
        data = stack_alloc(4096)
        for index in range(count):
            store_i64(data, 8 * index, nodes[index])
        if _reorder(root, data, count) != 0:
            raise RuntimeError("invalid child order")


@c_abi_typed_export("pcc_form_visit", "i32", ("ptr",))
def visit(packet: c_ptr) -> int:
    handle = load_i64(packet, 0)
    form = _forms[handle]
    revision = load_i64(packet, 8)
    node = load_i64(packet, 16)
    kind = load_i64(packet, 24)
    length = load_i64(packet, 40)
    if length < 0 or length > 1048576 or (length and ptr_is_null(load_ptr(packet, 32))):
        return -4
    if kind == 6 or kind == 9:
        window = form.session.window
        if window is None or form.revision != revision:
            return -5
        if kind == 9:
            return 0 if window.permit_close() else 1
        text = json.dumps(window.describe(form.controls), ensure_ascii=False)
        size = _length(text)
        if size > load_i64(packet, 48):
            return -6
        memcpy(ptr_add(packet, 64), _utf8(text), size)
        store_i64(packet, 56, size)
        return 0
    value = ""
    if length:
        value = _text(load_ptr(packet, 32), length)
    if not form.event(revision, node, kind, value):
        return -5
    form.reconcile(_Adapter())
    used = _commit(form.root, ptr_add(packet, 64), load_i64(packet, 48))
    if used < 0:
        return -6
    store_i64(packet, 56, used)
    form.revision += 1
    return 0


@c_abi_typed_export("pcc_form_receive", "i32", ("ptr",))
def receive(packet: c_ptr) -> int:
    # The native event loop parks this thread. Rejoin managed execution for
    # the complete callback, including allocations made during teardown.
    frame = _interrupt()
    try:
        handle = load_i64(packet, 0)
        kind = load_i64(packet, 24)
        if kind == 20:
            if handle not in _applications:
                return -8
            veto = _applications[handle].on_quit_request
            return 1 if veto is not None and veto() is False else 0
        if kind in (14, 19, 25):
            size = load_i64(packet, 40)
            if handle not in _applications or size < 1 or size > 1048576 or ptr_is_null(load_ptr(packet, 32)):
                return -8
            app = _applications[handle]
            key = _text(load_ptr(packet, 32), size)
            if kind == 25:
                if size > 262144:
                    return -8
                try:
                    handoff = json.loads(key)
                except (ValueError, RecursionError):
                    return -8
                if (not isinstance(handoff, list) or len(handoff) != 2
                        or not all(isinstance(item, str) for item in handoff) or handoff[0] not in app.scenes):
                    return -8
                store_i64(packet, 0, _open_form(
                    lambda session: app.mount_document(session, handoff[0], handoff[1])))
                return 0
            if key not in app.scenes:
                return -8
            if kind == 19:
                parent = app.windows.get(load_i64(packet, 16))
                if parent is None or key in parent.panels:
                    return -8
                store_i64(packet, 0, _open_form(lambda session: app.mount_panel(session, parent, key)))
                return 0
            if key in app.named:
                return -8
            store_i64(packet, 0, _open_form(lambda session: app.mount_named(session, key)))
            return 0
        if kind == 15 or kind == 16:
            if handle not in _forms:
                return -8
            window = _forms[handle].session.window
            if window is None:
                return -8
            if kind == 15:
                window.application.focused = window
            elif window.application.focused is window:
                window.application.focused = None
            return 0
        if kind == 12 or kind == 13:
            if handle not in _applications:
                return -8
            application = _applications[handle]
            callback = application.on_last_window_closed if kind == 12 else application.on_reopen
            if callback is not None:
                callback()
            return 0
        if kind == 3:
            if handle not in _setups:
                return -8
            store_i64(packet, 0, _open_form(_setups[handle]))
            return 0
        if kind == 4:
            if handle not in _forms:
                return -8
            _close_form(handle)
            return 0
        if handle not in _forms:
            return -8
        return _run(handle, function_addr("pcc_form_visit"), packet)
    except BaseException as error:
        print("Surface error", str(error), file=sys.stderr)
        return -7
    finally:
        if not ptr_is_null(frame):
            _park(frame)


def present(setup, *, multiple=False, keep_alive=False, application=None):
    if keep_alive and not multiple:
        raise ValueError("a resident app needs a window factory")
    if sys.platform == "ios":
        library = dynamic_library_open(cstr("@executable_path/Frameworks/PCCSurface.framework/PCCSurface"))
    else:
        library = dynamic_library_open(cstr("@executable_path/../Frameworks/PCCSurface.framework/PCCSurface"))
    if ptr_is_null(library):
        raise RuntimeError("cannot open the bundled PCCSurface framework")
    if application is not None:
        start = dynamic_library_symbol(library, cstr("pcc_surface_present_v3"))
    elif multiple:
        start = dynamic_library_symbol(library, cstr("pcc_surface_present_v2"))
    else:
        start = dynamic_library_symbol(library, cstr("pcc_surface_present"))
    if ptr_is_null(start):
        raise RuntimeError("missing pcc_surface_present")
    handle = _open_form(setup)
    try:
        if application is not None:
            _applications[handle] = application
        if multiple:
            _setups[handle] = setup
        config = stack_alloc(24)
        store_i64(config, 0, handle)
        store_ptr(config, 8, function_addr("pcc_form_receive"))
        store_i64(config, 16, 3 if keep_alive else (1 if multiple else 0))
        return _host_call(ptr_to_int(start), ptr_to_int(config), 0, 0, 0, 0, 0, 0, 0)
    finally:
        _applications.pop(handle, None)
        _setups.pop(handle, None)
        _close_form(handle)

"""Two independent composition trees on one native engine thread."""
import pcc_gui
from pcc.extern import c_abi_typed_export, c_int32, c_int64, c_ptr, c_void, extern
from pcc.unsafe import function_addr, load_i64, ptr_add, stack_alloc, store_i64


create = extern("pcc_kit_surface_create", (c_int64,), c_int64)
run = extern("pcc_kit_surface_run", (c_int64, c_ptr, c_ptr), c_int32)
commit = extern("pcc_kit_surface_commit", (c_int64, c_ptr, c_int64), c_int64)
destroy = extern("pcc_kit_surface_destroy", (c_int64,), c_int32)
node = extern("pcc_kit_create", (c_int64,), c_int64)
focus = extern("pcc_kit_focus", (c_int64,), c_void)
focused = extern("pcc_kit_focused", (c_int64,), c_int32)
valid = extern("pcc_kit_is_valid", (c_int64,), c_int32)


@c_abi_typed_export("surface_visit", "i32", ("ptr",))
def visit(payload: c_ptr) -> int:
    current = load_i64(payload, 0)
    changes = 0
    if current < 0:
        changes = 1
        current = node(-1)
        if current < 0:
            return 1
        focus(current)
        store_i64(payload, 0, current)
    if focused(current) != 1 or valid(load_i64(payload, 8)) != 0:
        return 2
    batch = ptr_add(payload, 16)
    if commit(current, batch, 160) != 48 + 112 * changes:
        return 5
    if load_i64(batch, 32) != changes or load_i64(batch, 40) != 0:
        return 6
    return 0


def main() -> int:
    editor = create(8)
    preview = create(4)
    if editor <= 0 or preview <= 0:
        if editor > 0:
            destroy(editor)
        if preview > 0:
            destroy(preview)
        return 1
    payload = stack_alloc(176)
    store_i64(payload, 0, -1)
    store_i64(payload, 8, -1)
    status = run(editor, function_addr("surface_visit"), payload)
    editor_node = load_i64(payload, 0)
    store_i64(payload, 0, -1)
    store_i64(payload, 8, editor_node)
    if status == 0:
        status = run(preview, function_addr("surface_visit"), payload)
    preview_node = load_i64(payload, 0)
    if destroy(preview) != 0:
        status = 3
    # The preview's last batch is still owned by this host after teardown.
    if status == 0 and (load_i64(payload, 24) != preview or load_i64(payload, 64) != preview_node):
        status = 7
    store_i64(payload, 0, editor_node)
    store_i64(payload, 8, preview_node)
    if status == 0:
        status = run(editor, function_addr("surface_visit"), payload)
    if status == 0 and (load_i64(payload, 24) != editor or load_i64(payload, 40) != 2):
        status = 8
    if destroy(editor) != 0:
        status = 4
    if status == 0:
        print("Editor retained focus after preview closed. Second commit sent zero changed nodes.")
    return status


if __name__ == "__main__":
    raise SystemExit(main())

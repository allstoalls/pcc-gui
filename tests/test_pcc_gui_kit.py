"""Direct contract and behavior tests for the canonical GUI tree kernel."""

from __future__ import annotations

import ast
import os
import subprocess
from pathlib import Path


from gui_compiler import compiler_path

REPO = Path(__file__).resolve().parents[1]
RUNTIME_KIT = REPO / "pcc_gui" / "pcc_gui_kit.py"
PROJECT_WRAPPER = REPO / "examples" / "mac_diff_app" / "pcc_gui_kit.py"
APP = REPO / "examples" / "mac_diff_app" / "app.py"
KIT_WINDOW = REPO / "examples" / "mac_diff_app" / "kit_window.py"


def _compile_run(
    tmp_path: Path,
    pcc_py_runtime_archive: Path,
    name: str,
    source: str,
) -> str:
    src = tmp_path / f"{name}.py"
    exe = tmp_path / name
    src.write_text("import pcc_gui\n" + source, encoding="utf-8")
    env = dict(os.environ)
    env.pop("LC_ALL", None)
    env["PCC_RUNTIME_ARCHIVE"] = str(pcc_py_runtime_archive)
    built = subprocess.run(
        [
            str(compiler_path()),
            "--backend",
            "self",
            "--ir-scaffold=on",
            str(src),
            "-o",
            str(exe),
        ],
        cwd=REPO,
        env=env,
        text=True,
        capture_output=True,
        timeout=300,
    )
    assert built.returncode == 0, built.stdout + built.stderr
    ran = subprocess.run(
        [str(exe)], env=env, text=True, capture_output=True, timeout=30
    )
    assert ran.returncode == 0, ran.stdout + ran.stderr
    return ran.stdout


def test_mac_diff_uses_one_canonical_runtime_kit_owner() -> None:
    runtime = RUNTIME_KIT.read_text(encoding="utf-8")
    wrapper = PROJECT_WRAPPER.read_text(encoding="utf-8")
    app = APP.read_text(encoding="utf-8")
    kit_window = KIT_WINDOW.read_text(encoding="utf-8")
    package = (REPO / "pcc_gui" / "__init__.py").read_text(encoding="utf-8")
    declarative = (APP.parent / "declarative_app.py").read_text(encoding="utf-8")

    assert package.count("from . import pcc_gui_kit") == 1
    assert "import pcc_gui" in wrapper
    assert "@c_abi_typed_export(\"pcc_kit_destroy_subtree\"" in runtime
    assert "@c_abi_typed_export(\"pcc_kit_route_event_v2\"" in runtime
    assert "@c_abi_typed_export(\"pcc_kit_hit_path_v1\"" in runtime

    assert "contains no tree implementation" in wrapper
    assert "_abi_pcc_kit_create = extern(" in wrapper
    assert "define_global_i64(" not in wrapper
    assert "calloc(" not in wrapper
    for node in ast.parse(wrapper).body:
        if isinstance(node, ast.FunctionDef):
            assert len(node.body) == 1
            assert isinstance(node.body[0], (ast.Return, ast.Expr))
            call = node.body[0].value
            assert isinstance(call, ast.Call) and isinstance(call.func, ast.Name)
            assert call.func.id.startswith("_abi_pcc_kit_")
            forwarded = []
            for arg in call.args:
                if isinstance(arg, ast.Call):
                    assert isinstance(arg.func, ast.Name) and arg.func.id == "int_to_ptr"
                    assert len(arg.args) == 1
                    arg = arg.args[0]
                assert isinstance(arg, ast.Name)
                forwarded.append(arg.id)
            assert forwarded == [arg.arg for arg in node.args.args]

    assert "import pcc_gui" in app
    assert "from declarative_app import run_app" in app
    assert "def kit_create(" not in app
    assert "define_global_i64(\"kit_pool\"" not in app
    assert 'extern("pcc_kit_render"' in declarative
    assert "import pcc_gui_kit as kit" in kit_window


def test_core_archive_does_not_supply_a_second_gui_owner(pcc_py_runtime_archive: Path) -> None:
    members = subprocess.run(
        ["ar", "t", str(pcc_py_runtime_archive)],
        check=True, capture_output=True, text=True, timeout=30,
    ).stdout.splitlines()
    assert members
    assert not any("pcc_gui" in member for member in members), members


_MUTATION_PROGRAM = r'''
from pcc.extern import c_abi_typed_export, c_int32, c_int64, c_ptr, c_uint32, c_void, extern
from pcc.unsafe import define_global_i64_array, function_addr, global_addr, load_i64, null, stack_alloc, store_i64

init = extern("pcc_kit_init", (c_int64,), c_int32)
create = extern("pcc_kit_create", (c_int64,), c_int64)
valid = extern("pcc_kit_is_valid", (c_int64,), c_int32)
live = extern("pcc_kit_live_nodes", (), c_int64)
rect = extern("pcc_kit_rect", (c_int64,c_int64,c_int64,c_int64,c_int64,c_uint32), c_void)
destroy = extern("pcc_kit_destroy_subtree", (c_int64,), c_int64)
reorder = extern("pcc_kit_reorder", (c_int64,c_int64,c_int64), c_int32)
focus = extern("pcc_kit_focus", (c_int64,), c_void)
focused = extern("pcc_kit_focused", (c_int64,), c_int32)
hover = extern("pcc_kit_hover", (c_int64,c_int64,c_int64,c_int32), c_int64)
hovered = extern("pcc_kit_hovered", (c_int64,), c_int32)
hit = extern("pcc_kit_hit", (c_int64,c_int64,c_int64), c_int64)
path = extern("pcc_kit_hit_path_v1", (c_int64,c_int64,c_int64,c_ptr,c_int64), c_int64)
route_v2 = extern("pcc_kit_route_event_v2", (c_int64,c_int64,c_int64,c_int64,c_ptr,c_int64), c_int64)
handler = extern("pcc_kit_handler", (c_int64,c_int32), c_void)
set_hook = extern("pcc_kit_set_removal_hook", (c_ptr,), c_void)

define_global_i64_array("removed_order", 0, 0, 0, 0)

@c_abi_typed_export("record_removed", "i64", ("i64",))
def record_removed(node: int) -> int:
    count = load_i64(global_addr("removed_order"), 0)
    store_i64(global_addr("removed_order"), 8 + count * 8, node)
    store_i64(global_addr("removed_order"), 0, count + 1)
    return 0

def main() -> int:
    if init(4) != 0:
        return 1
    root = create(-1)
    a = create(root)
    b = create(root)
    leaf = create(a)
    if root != 0 or a != 1 or b != 2 or leaf != 3 or live() != 4:
        return 2
    rect(root, 0, 0, 100, 100, 0xFF000000)
    rect(a, 0, 0, 80, 80, 0xFF111111)
    rect(b, 60, 60, 30, 30, 0xFF222222)
    rect(leaf, 0, 0, 40, 40, 0xFF333333)
    focus(leaf)
    if hover(root, 10, 10, 1) != leaf or hovered(leaf) != 1:
        return 3
    set_hook(function_addr("record_removed"))
    if destroy(a) != 2:
        return 4
    if valid(a) != 0 or valid(leaf) != 0 or focused(leaf) != 0:
        return 5
    if hovered(leaf) != 0:
        return 6
    if load_i64(global_addr("removed_order"), 0) != 2:
        return 7
    if load_i64(global_addr("removed_order"), 8) != leaf:
        return 8
    if load_i64(global_addr("removed_order"), 16) != a:
        return 9
    c = create(root)
    if c == a or valid(c) == 0 or live() != 3:
        return 10
    rect(b, 0, 0, 80, 80, 0xFF222222)
    rect(c, 0, 0, 80, 80, 0xFF444444)
    if hit(root, 10, 10) != c:
        return 11
    if reorder(root, c, b) != 0 or hit(root, 10, 10) != b:
        return 12
    if reorder(root, b, c) != 0 or hit(root, 10, 10) != c:
        return 13
    out = stack_alloc(24)
    if path(root, 10, 10, out, 1) != -2:
        return 14
    if path(root, 10, 10, out, 3) != 2:
        return 15
    if load_i64(out, 0) != c or load_i64(out, 8) != root:
        return 16
    handler(root, 1)
    if route_v2(root, 10, 10, 7, out, 3) != 2:
        return 17
    set_hook(null())
    cycle = 0
    while cycle < 1000:
        old = c
        if destroy(c) != 1 or valid(old) != 0:
            return 18
        c = create(root)
        leaf = create(c)
        if c < 0 or leaf < 0 or c == old or live() != 4:
            return 19
        if create(root) != -1:
            return 20
        rect(c, 0, 0, 80, 80, 0xFF444444)
        rect(leaf, 0, 0, 40, 40, 0xFF555555)
        if reorder(root, c, b) != 0 or hit(root, 10, 10) != b:
            return 21
        if reorder(root, c, -1) != 0 or hit(root, 10, 10) != leaf:
            return 22
        if path(root, 10, 10, out, 3) != 3:
            return 23
        if load_i64(out, 0) != leaf or load_i64(out, 8) != c or load_i64(out, 16) != root:
            return 24
        if destroy(leaf) != 1 or live() != 3:
            return 25
        cycle = cycle + 1
    print("kit-mutation-ok")
    return 0

main()
'''


def test_reclaim_reorder_stale_ids_and_path(
    tmp_path: Path, pcc_py_runtime_archive: Path
) -> None:
    assert "kit-mutation-ok" in _compile_run(
        tmp_path, pcc_py_runtime_archive, "kit_mutation", _MUTATION_PROGRAM
    )


_LAYOUT_RENDER_PROGRAM = r'''
from pcc.extern import c_int32, c_int64, c_ptr, c_uint32, c_void, extern
from pcc.unsafe import cstr, load_i64, stack_alloc, store_i64

init = extern("pcc_kit_init", (c_int64,), c_int32)
create = extern("pcc_kit_create", (c_int64,), c_int64)
rect = extern("pcc_kit_rect", (c_int64,c_int64,c_int64,c_int64,c_int64,c_uint32), c_void)
text = extern("pcc_kit_text", (c_int64,c_int64,c_int64,c_ptr,c_int64,c_int64,c_uint32), c_void)
layout = extern("pcc_kit_layout", (c_int64,c_int32), c_void)
dock = extern("pcc_kit_dock", (c_int64,c_int32), c_void)
padding = extern("pcc_kit_padding", (c_int64,c_int64,c_int64,c_int64,c_int64), c_void)
gap = extern("pcc_kit_gap", (c_int64,c_int64), c_void)
clip = extern("pcc_kit_clip_children", (c_int64,c_int32), c_void)
scroll_container = extern("pcc_kit_scroll_container", (c_int64,c_int32), c_void)
scroll = extern("pcc_kit_scroll", (c_int64,c_int64), c_int64)
scroll_max = extern("pcc_kit_scroll_max", (c_int64,), c_int64)
layout_tree = extern("pcc_kit_layout_tree", (c_int64,c_int64,c_int64), c_void)
geom = extern("pcc_kit_geometry_get", (c_int64,c_int64), c_int64)
render = extern("pcc_kit_render", (c_int64,c_ptr,c_ptr,c_ptr,c_ptr,c_ptr), c_void)

def main() -> int:
    if init(12) != 0:
        return 1
    root = create(-1)
    left = create(root)
    top = create(root)
    fill = create(root)
    rect(root, 0, 0, 100, 80, 0xFF010203)
    rect(left, 0, 0, 10, 0, 0xFF111111)
    rect(top, 0, 0, 0, 15, 0xFF222222)
    rect(fill, 0, 0, 0, 0, 0xFF333333)
    layout(root, 2)
    padding(root, 5, 6, 7, 8)
    gap(root, 3)
    dock(left, 1)
    dock(top, 2)
    dock(fill, 5)
    scroll_container(fill, 1)
    one = create(fill)
    two = create(fill)
    rect(one, 0, 0, 0, 40, 0xFF444444)
    rect(two, 0, 0, 0, 40, 0xFF555555)
    gap(fill, 2)
    layout_tree(root, 100, 80)
    if geom(left, 32) != 5 or geom(left, 40) != 6:
        return 2
    if geom(left, 48) != 10 or geom(left, 56) != 66:
        return 3
    if geom(top, 32) != 18 or geom(top, 40) != 6:
        return 4
    if geom(top, 48) != 75 or geom(top, 56) != 15:
        return 5
    if geom(fill, 32) != 18 or geom(fill, 40) != 24:
        return 6
    if geom(fill, 48) != 75 or geom(fill, 56) != 48:
        return 7
    if scroll_max(fill) != 34 or scroll(fill, 999) != 34:
        return 8
    layout_tree(root, 100, 80)
    if geom(one, 40) != -10 or geom(two, 40) != 32:
        return 9

    if init(4) != 0:
        return 10
    clip_root = create(-1)
    label = create(clip_root)
    partial = create(clip_root)
    rect(clip_root, 0, 0, 50, 20, 0xFFABCDEF)
    clip(clip_root, 1)
    text(label, -7, -5, cstr("0123456789"), 10, 14, 0xFF102030)
    rect(partial, -10, 5, 20, 10, 0xFF405060)
    rects = stack_alloc(128)
    colors = stack_alloc(16)
    texts = stack_alloc(192)
    rn = stack_alloc(8)
    tn = stack_alloc(8)
    store_i64(rn, 0, 0)
    store_i64(tn, 0, 0)
    render(clip_root, rects, colors, rn, texts, tn)
    if load_i64(rn, 0) != 2 or load_i64(tn, 0) != 1:
        return 11
    if load_i64(rects, 32) != 0 or load_i64(rects, 48) != 10:
        return 12
    if load_i64(texts, 0) != 0 or load_i64(texts, 8) != 0:
        return 13
    if load_i64(texts, 16) != 7:
        return 14
    print("kit-layout-render-ok")
    return 0

main()
'''


def test_dock_scroll_padding_gap_and_clipped_commands(
    tmp_path: Path, pcc_py_runtime_archive: Path
) -> None:
    assert "kit-layout-render-ok" in _compile_run(
        tmp_path, pcc_py_runtime_archive, "kit_layout_render", _LAYOUT_RENDER_PROGRAM
    )


_COLOR_PROGRAM = r'''
from pcc.extern import c_int32, c_int64, c_ptr, c_uint32, c_void, extern
from pcc.unsafe import cstr, load_i64, load_i8, stack_alloc, store_i64, store_i8

init = extern("pcc_kit_init", (c_int64,), c_int32)
create = extern("pcc_kit_create", (c_int64,), c_int64)
rect = extern("pcc_kit_rect", (c_int64,c_int64,c_int64,c_int64,c_int64,c_uint32), c_void)
text = extern("pcc_kit_text", (c_int64,c_int64,c_int64,c_ptr,c_int64,c_int64,c_uint32), c_void)
render = extern("pcc_kit_render", (c_int64,c_ptr,c_ptr,c_ptr,c_ptr,c_ptr), c_void)
style_set = extern("pcc_kit_style_set", (c_int64,c_int32,c_int64), c_int32)


def size(node: int, width: int, height: int) -> None:
    style_set(node, 4, width)
    style_set(node, 5, height)


def channels(colors, index: int) -> str:
    base = index * 4
    return "%d,%d,%d,%d" % (load_i8(colors, base) & 255, load_i8(colors, base + 1) & 255,
                            load_i8(colors, base + 2) & 255, load_i8(colors, base + 3) & 255)


def main() -> int:
    if init(8) != 0:
        return 1
    # Opaque white is a colour; a child without one fills with its parent's.
    root = create(-1)
    rect(root, 0, 0, 40, 30, 0xFFFFFFFF)
    inherits = create(root)
    size(inherits, 10, 10)
    blue = create(root)
    rect(blue, 2, 2, 5, 5, 0xFF4176E6)
    # White text on a blue parent stays white.
    label = create(blue)
    text(label, 1, 1, cstr("ab"), 2, 12, 0xFFFFFFFF)
    rects = stack_alloc(4 * 32)
    colors = stack_alloc(4 * 4 + 8)
    texts = stack_alloc(4 * 48)
    rn = stack_alloc(8)
    tn = stack_alloc(8)
    store_i64(rn, 0, 0)
    store_i64(tn, 0, 0)
    # A canary after the three rectangles' colours.
    index = 12
    while index < 24:
        store_i8(colors, index, 0x5A)
        index += 1
    render(root, rects, colors, rn, texts, tn)
    if load_i64(rn, 0) != 3 or load_i64(tn, 0) != 1:
        print("counts", load_i64(rn, 0), load_i64(tn, 0))
        return 2
    if channels(colors, 0) != "255,255,255,255" or channels(colors, 1) != "255,255,255,255":
        print("white", channels(colors, 0), channels(colors, 1))
        return 3
    if channels(colors, 2) != "65,118,230,255":
        print("blue", channels(colors, 2))
        return 4
    if channels(colors, 3) != "90,90,90,90":
        print("canary", channels(colors, 3))
        return 5
    if load_i64(texts, 32) & 0xFFFFFFFF != 0xFFFFFFFF:
        return 6

    # Without colours there is nothing to fill.
    if init(4) != 0:
        return 7
    bare = create(-1)
    size(bare, 20, 20)
    child = create(bare)
    size(child, 10, 10)
    store_i64(rn, 0, 0)
    store_i64(tn, 0, 0)
    render(bare, rects, colors, rn, texts, tn)
    if load_i64(rn, 0) != 0 or load_i64(tn, 0) != 0:
        print("bare", load_i64(rn, 0), load_i64(tn, 0))
        return 8
    print("kit-color-ok")
    return 0

main()
'''


def test_white_is_a_colour_and_unset_colours_inherit(
    tmp_path: Path, pcc_py_runtime_archive: Path
) -> None:
    assert "kit-color-ok" in _compile_run(
        tmp_path, pcc_py_runtime_archive, "kit_color", _COLOR_PROGRAM
    )

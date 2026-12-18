"""The pcc-Python window owner, compiled by pcc1 alone (no clang, no bridge).

Ports the bridge's focus fixture (two windows per cycle, NULL outputs, the
main-thread boundary, activation, orderOut, close and deallocation) and adds
Metal rendering, an offscreen pixel readback and a click through the pump.
An optional argument names a PNG for a screen capture of the first window.
"""

import os
import sys

import metal_window_probe  # noqa: F401  test-side AppKit probes
import pcc_gui  # noqa: F401  pcc1 compiles the framework into this program
from pcc.extern import c_int64, c_rawptr, c_str, extern
from pcc.unsafe import calloc, free, load_i32, load_i64, load_i8, store_i32, store_i64, store_i8

create = extern("pcc_gui_metal_window_create", (c_str, c_int64, c_int64), c_rawptr)
show = extern("pcc_gui_metal_window_show", (c_rawptr,), c_int64)
pump = extern("pcc_gui_metal_run_loop_pump", (), c_int64)
render = extern("pcc_gui_metal_window_render", (c_rawptr, c_rawptr, c_rawptr, c_int64, c_int64, c_int64), c_int64)
offscreen = extern("pcc_gui_metal_render_offscreen", (c_rawptr, c_rawptr, c_int64, c_int64, c_int64, c_rawptr, c_int64), c_int64)
size = extern("pcc_gui_metal_window_size", (c_rawptr, c_rawptr, c_rawptr), c_int64)
poll_click = extern("pcc_gui_metal_window_poll_click", (c_rawptr, c_rawptr, c_rawptr), c_int64)
is_closed = extern("pcc_gui_metal_window_is_closed", (c_rawptr,), c_int64)
focus = extern("pcc_gui_metal_window_focus_state", (c_rawptr, c_rawptr, c_rawptr), c_int64)
capture = extern("pcc_gui_metal_window_capture", (c_rawptr, c_str), c_int64)
close = extern("pcc_gui_metal_window_close", (c_rawptr,), c_int64)
text = extern("pcc_gui_metal_window_text", (c_rawptr, c_str, c_rawptr, c_int64, c_int64, c_int64), c_int64)
text_state = extern("probe_text_state", (c_rawptr, c_str, c_rawptr), c_int64)
finish_launching = extern("probe_finish_launching", (), c_int64)
weak_new = extern("probe_weak_new", (c_rawptr,), c_rawptr)
weak_alive = extern("probe_weak_alive", (c_rawptr,), c_int64)
is_key = extern("probe_is_key", (c_rawptr,), c_int64)
app_active = extern("probe_app_active", (), c_int64)
order_out = extern("probe_order_out", (c_rawptr,), c_int64)
window_number = extern("probe_window_number", (c_rawptr,), c_int64)
post_click = extern("probe_post_click", (c_rawptr, c_int64, c_int64), c_int64)
focus_off_main = extern("probe_focus_off_main", (c_rawptr, c_rawptr), c_int64)
pool_push = extern("probe_pool_push", (), c_rawptr)
pool_pop = extern("probe_pool_pop", (c_rawptr,), c_int64)
system = extern("system", (c_str,), c_int64)

WORDS = calloc(4, 4)


def snapshot(window: int, expected_key: int, require_active: int) -> bool:
    store_i32(WORDS, 0, 0x12345678)
    store_i32(WORDS, 4, -7)
    store_i32(WORDS, 8, -9)
    store_i32(WORDS, 12, 0x10203040)
    if focus(window, WORDS + 4, WORDS + 8) != 0:
        return False
    key = load_i32(WORDS, 4)
    active = load_i32(WORDS, 8)
    return (load_i32(WORDS, 0) == 0x12345678 and load_i32(WORDS, 12) == 0x10203040
            and key == expected_key and key == is_key(window) and active == app_active()
            and (require_active == 0 or active == 1))


def activate(window: int) -> bool:
    if show(window) != 0:
        return False
    attempt = 0
    while attempt < 100:
        pump()
        if snapshot(window, 1, 1):
            return True
        attempt += 1
    return False


def scene(rects: int, colors: int) -> int:
    entries = [(0, 0, 240, 120, 255, 255, 255, 255), (20, 30, 50, 40, 230, 20, 20, 255),
               (90, 80, 60, 10, 10, 40, 220, 255)]
    index = 0
    for x, y, w, h, r, g, b, a in entries:
        store_i64(rects, index * 32, x)
        store_i64(rects, index * 32 + 8, y)
        store_i64(rects, index * 32 + 16, w)
        store_i64(rects, index * 32 + 24, h)
        store_i8(colors, index * 4, r)
        store_i8(colors, index * 4 + 1, g)
        store_i8(colors, index * 4 + 2, b)
        store_i8(colors, index * 4 + 3, a)
        index += 1
    return index


def pixel(pixels: int, x: int, y: int) -> str:
    at = (y * 240 + x) * 4
    return "%d,%d,%d" % (load_i8(pixels, at) & 255, load_i8(pixels, at + 1) & 255, load_i8(pixels, at + 2) & 255)


def text_counts(window: int, expected: str, out: int) -> str:
    text_state(window, expected, out)
    return "%d,%d,%d,%d" % (load_i64(out, 0), load_i64(out, 8), load_i64(out, 16), load_i64(out, 24))


def place_text(window: int, params: int, out: int) -> int:
    """A chrome label and a highlighted document line; returns 0 when both show."""
    store_i64(params, 0, 3)
    store_i64(params, 8, 10)
    store_i64(params, 16, 12)
    if text(window, "Status", params, 6, 12, 0xFF101010) != 0:
        return 40
    # "a\u00e9cd" is five UTF-8 bytes; bytes [1, 3) are the one UTF-16 unit at 1.
    store_i64(params, 0, 25)
    store_i64(params, 8, 20)
    store_i64(params, 16, 40)
    store_i64(params, 24, 1)
    store_i64(params, 32, 2)
    if text(window, "a\u00e9cd", params, 5, 12, 0xFF202020) != 0:
        return 41
    if text_counts(window, "a\u00e9cd", out) != "1,1,1,1":
        print("text", text_counts(window, "a\u00e9cd", out))
        return 42
    # The same text again keeps the field (and its highlight) untouched.
    store_i64(params, 24, 0)
    store_i64(params, 32, 0)
    if text(window, "a\u00e9cd", params, 5, 12, 0xFF202020) != 0 or text_counts(window, "a\u00e9cd", out) != "1,1,1,1":
        return 43
    store_i64(params, 0, 512)
    if text(window, "x", params, 1, 12, 0) != 2 or text(0, "x", params, 1, 12, 0) != 2:
        return 44
    return 0


def hide_text(window: int, params: int, out: int) -> int:
    store_i64(params, 0, 3)
    if text(window, "", params, 0, 12, 0) != 0:
        return 45
    store_i64(params, 0, 25)
    if text(window, "", params, 0, 12, 0) != 0:
        return 46
    if text_counts(window, "a\u00e9cd", out) != "0,0,0,0":
        return 47
    return 0


def fail(code: int) -> int:
    print("PCC_GUI_PYTHON_WINDOW_FAIL", code)
    return code


def main() -> int:
    finish_launching()
    rects = calloc(3, 32)
    colors = calloc(3, 4)
    pixels = calloc(240 * 120, 4)
    words = calloc(4, 8)
    record = calloc(3, 8)
    params = calloc(5, 8)
    texts = 0
    count = scene(rects, colors)
    if offscreen(rects, colors, count, 240, 120, pixels, 240 * 120 * 4) != 0:
        return fail(20)
    print("offscreen", pixel(pixels, 5, 5), pixel(pixels, 30, 40), pixel(pixels, 100, 84), pixel(pixels, 100, 95))
    if pixel(pixels, 5, 5) != "255,255,255" or pixel(pixels, 30, 40) != "230,20,20" or pixel(pixels, 100, 84) != "10,40,220":
        return fail(21)
    store_i32(WORDS, 4, -7)
    store_i32(WORDS, 8, -9)
    if focus(0, WORDS + 4, WORDS + 8) != 2 or load_i32(WORDS, 4) != -7 or load_i32(WORDS, 8) != -9:
        return fail(1)
    clicks = 0
    cycle = 0
    while cycle < 3:
        # Like the bridge fixture's @autoreleasepool: AppKit may autorelease
        # the windows; the pool ends before deallocation is observed.
        pool = pool_push()
        first = create("PCC focus A", 240, 120)
        second = create("PCC focus B", 240, 120)
        if first == 0 or second == 0:
            return fail(2)
        first_weak = weak_new(first)
        second_weak = weak_new(second)
        if not snapshot(first, 0, 0) or not snapshot(second, 0, 0):
            return fail(3)
        store_i32(WORDS, 8, -9)
        if focus(first, 0, WORDS + 8) != 2 or load_i32(WORDS, 8) != -9:
            return fail(4)
        store_i32(WORDS, 4, -7)
        if focus(first, WORDS + 4, 0) != 2 or load_i32(WORDS, 4) != -7:
            return fail(5)
        if focus_off_main(first, record) != 2 or load_i32(record, 16) != -7 or load_i32(record, 20) != -9:
            return fail(7)
        if is_closed(first) != 0 or is_closed(second) != 0:
            return fail(22)
        if not activate(first) or not snapshot(second, 0, 1):
            return fail(8)
        # Draw the newest window's surface, then click into it through the pump.
        if render(second, rects, colors, count, 240, 120) != 0:
            return fail(23)
        if not activate(second) or not snapshot(first, 0, 1):
            return fail(9)
        size(second, words, words + 8)
        if load_i64(words, 0) != 240 or load_i64(words, 8) != 120:
            return fail(24)
        if render(second, rects, colors, count, 240, 120) != 0:
            return fail(25)
        # Every cycle starts from a closed window's released slots.
        placed = place_text(second, params, words)
        if placed != 0:
            return fail(placed)
        texts += 1
        if cycle == 0 and len(sys.argv) > 1:
            pump()
            system("screencapture -x -o -l %d %s" % (window_number(second), sys.argv[1]))
            if capture(second, sys.argv[1] + ".cache.png") != 0:
                return fail(26)
        hidden = hide_text(second, params, words)
        if hidden != 0:
            return fail(hidden)
        post_click(second, 40, 50)
        pump()
        if poll_click(second, words, words + 8) != 1 or load_i64(words, 0) != 40 or load_i64(words, 8) != 50:
            return fail(27)
        if poll_click(second, words, words + 8) != 0:
            return fail(28)
        # A click above the content view, as on the title bar, has a negative
        # y. This one lies outside the frame, so AppKit starts no window drag.
        post_click(second, 40, -1000)
        pump()
        if poll_click(second, words, words + 8) != 1 or load_i64(words, 0) != 40 or load_i64(words, 8) != -1000:
            return fail(33)
        clicks += 1
        order_out(second)
        pump()
        if not snapshot(second, 0, 0):
            return fail(10)
        if close(second) != 0:
            return fail(11)
        if is_closed(second) != 1:
            return fail(29)
        if not activate(first) or close(first) != 0:
            return fail(12)
        pool_pop(pool)
        # AppKit can retain shown windows until native close events are serviced.
        attempt = 0
        while attempt < 100:
            drain = pool_push()
            pump()
            pool_pop(drain)
            if weak_alive(first_weak) == 0 and weak_alive(second_weak) == 0:
                break
            attempt += 1
        if weak_alive(first_weak) != 0 or weak_alive(second_weak) != 0:
            return fail(13)
        cycle += 1
    # More live windows than the owner's first lifetime table holds.
    handles = calloc(20, 8)
    weaks = calloc(20, 8)
    pool = pool_push()
    index = 0
    while index < 20:
        window = create("PCC many", 120, 80)
        if window == 0:
            return fail(30)
        store_i64(handles, index * 8, window)
        store_i64(weaks, index * 8, weak_new(window))
        index += 1
    tracked = 0
    index = 0
    while index < 20:
        if is_closed(load_i64(handles, index * 8)) == 0:
            tracked += 1
        index += 1
    index = 0
    while index < 20:
        if close(load_i64(handles, index * 8)) != 0 or is_closed(load_i64(handles, index * 8)) != 1:
            return fail(31)
        index += 1
    pool_pop(pool)
    drain = pool_push()
    pump()
    pool_pop(drain)
    index = 0
    while index < 20:
        if weak_alive(load_i64(weaks, index * 8)) != 0:
            return fail(32)
        index += 1
    free(handles)
    free(weaks)
    free(rects)
    free(colors)
    free(pixels)
    free(words)
    free(record)
    free(params)
    print("PCC_GUI_PYTHON_WINDOW_OK cycles=3 windows=6 rejected_worker=1 outputs_preserved=1 clicks=%d tracked=%d texts=%d" % (clicks, tracked, texts))
    return 0


raise SystemExit(main())

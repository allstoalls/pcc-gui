"""Pure-host ownership probes; no pcc/compiler imports, native code or fixtures.

Run directly with an isolated standard-library Python interpreter.  The actual
kernel source executes against checked fake raw memory, which rejects freed,
out-of-bounds and double-free accesses.  This is not native/GC/render evidence.
"""

import ast
import json
from pathlib import Path
import struct
from types import SimpleNamespace
import unittest


REPO = Path(__file__).resolve().parents[1]
KIT = REPO / "pcc_gui" / "pcc_gui_kit.py"
CONTRACT = REPO / "pcc_gui" / "gui_declarative_contract_v1.json"


class RawMemory:
    def __init__(self):
        self.next_address = 4096
        self.blocks = {}
        self.globals = {}
        self.freed = []
        self.allocations = []
        self.calloc_calls = 0
        self.fail_on_call = -1
        self.callbacks = {}

    def allocate(self, size):
        assert 0 < size <= 2 * 1024 * 1024, size
        address = self.next_address
        self.next_address += size + 64
        self.blocks[address] = bytearray(size)
        return address

    def calloc(self, count, size):
        self.calloc_calls += 1
        if self.calloc_calls == self.fail_on_call:
            return 0
        address = self.allocate(count * size)
        self.allocations.append(address)
        return address

    def free(self, address):
        assert address in self.blocks, ("invalid or repeated free", address)
        self.freed.append(address)
        del self.blocks[address]

    def region(self, address, size):
        for base, data in self.blocks.items():
            if base <= address and address + size <= base + len(data):
                return data, address - base
        raise AssertionError(("freed or out-of-bounds access", address, size))

    def read(self, address, size):
        data, offset = self.region(address, size)
        return bytes(data[offset:offset + size])

    def write(self, address, value):
        data, offset = self.region(address, len(value))
        data[offset:offset + len(value)] = value

    def load(self, address, offset, size):
        return int.from_bytes(self.read(address + offset, size), "little", signed=True)

    def store(self, address, offset, value, size):
        self.write(address + offset, (value & ((1 << (size * 8)) - 1)).to_bytes(size, "little"))

    def define_global(self, name, value):
        address = self.allocate(8)
        self.globals[name] = address
        self.store(address, 0, value, 8)

    def global_value(self, name):
        return self.load(self.globals[name], 0, 8)

    def atomic_rmw(self, op, address, offset, value, order):
        assert (op, order) == ("add", "relaxed")
        previous = self.load(address, offset, 8)
        self.store(address, offset, previous + value, 8)
        return previous

    def source(self, value):
        address = self.allocate(len(value) + 1)
        self.write(address, value + b"\0")
        return address


def load_kernel():
    memory = RawMemory()
    exports = {}

    def export(name, result, arguments):
        def decorate(function):
            exports[name] = (result, arguments)
            return function
        return decorate

    namespace = {
        "c_abi_typed_export": export,
        "calloc": memory.calloc,
        "free": memory.free,
        "define_global_i64": memory.define_global,
        "define_thread_local_ptr_null": lambda name: memory.define_global(name, 0),
        "atomic_rmw_i64": memory.atomic_rmw,
        "global_addr": lambda name: memory.globals[name],
        "int_to_ptr": lambda value: value,
        "ptr_to_int": lambda value: value,
        "ptr_is_null": lambda value: value == 0,
        "load_i32": lambda address, offset: memory.load(address, offset, 4),
        "load_i64": lambda address, offset: memory.load(address, offset, 8),
        "store_i32": lambda address, offset, value: memory.store(address, offset, value, 4),
        "store_i64": lambda address, offset, value: memory.store(address, offset, value, 8),
        "memcpy": lambda destination, source, size: memory.write(destination, memory.read(source, size)),
        "call_i64_i64": lambda callback, value: memory.callbacks[callback](value),
        "call_i32_ptr1": lambda callback, payload: memory.callbacks[callback](payload),
        "stack_alloc": memory.allocate,
    }
    tree = ast.parse(KIT.read_text(encoding="utf-8"), filename=str(KIT))
    # Do not import pcc_gui (which registers every runtime) or pcc.  Execute the
    # canonical implementation, not a separately maintained behavioral model.
    tree.body = [statement for statement in tree.body if not isinstance(statement, (ast.Import, ast.ImportFrom))]
    exec(compile(tree, str(KIT), "exec"), namespace)
    return SimpleNamespace(**namespace), memory, exports


class SurfaceTests(unittest.TestCase):
    def setUp(self):
        self.kit, self.mem, self.exports = load_kernel()
        self.assertEqual(self.kit.pcc_kit_init(3), 0)
        self.default = self.kit.pcc_kit_create(-1)
        self.kit.pcc_kit_focus(self.default)

    def run_on(self, handle, callback, arg=0):
        self.mem.callbacks[101] = callback
        return self.kit.pcc_kit_surface_run(handle, 101, arg)

    def test_two_trees_and_default_own_nodes_input_text_and_callbacks(self):
        k, m = self.kit, self.mem
        removed = []
        m.callbacks[201] = lambda node: removed.append(("first", node)) or 0
        m.callbacks[202] = lambda node: removed.append(("second", node)) or 0
        before = set(m.blocks)
        first = k.pcc_kit_surface_create(2)
        second = k.pcc_kit_surface_create(4)
        self.assertGreater(first, 0)
        self.assertNotEqual(first, second)
        trees = {}

        def build(hook):
            root = k.pcc_kit_create(-1)
            child = k.pcc_kit_create(root)
            k.pcc_kit_set_removal_hook(hook)
            k.pcc_kit_rect(root, 0, 0, 100, 100, 0)
            source = m.source(b"abc")
            self.assertEqual(k.pcc_kit_text_copy(child, 0, 0, source, 3, 16, 0), 0)
            m.free(source)
            trees[hook] = root, child, k._n8(child, 120)
            k.pcc_kit_focus(child)
            k.pcc_kit_key_handler(child, 1)
            self.assertEqual(k.pcc_kit_hover(root, 1, 1, 1), child)
            return k.pcc_kit_available_nodes()

        self.assertEqual(self.run_on(first, build, 201), 0)
        self.assertEqual(self.run_on(second, build, 202), 2)
        a, a_child, a_text = trees[201]
        b, b_child, b_text = trees[202]
        self.assertEqual(len({self.default, a, b, a_child, b_child}), 5)

        def check_second(_):
            self.assertEqual(k.pcc_kit_is_valid(a), 0)
            self.assertEqual(k.pcc_kit_is_valid(self.default), 0)
            self.assertEqual(k.pcc_kit_create(a_child), -2)
            self.assertEqual(k.pcc_kit_destroy_subtree(a), -1)
            k.pcc_kit_focus(a_child)
            self.assertEqual(k.pcc_kit_hover(a, 1, 1, 1), -1)
            self.assertEqual(k.pcc_kit_hovered(b_child), 1)
            self.assertEqual(k.pcc_kit_key_event(1, 1), b_child)
            self.assertEqual(k.pcc_kit_live_nodes(), 2)
            self.assertEqual(m.read(b_text, 4), b"abc\0")
            return 37

        self.assertEqual(self.run_on(second, check_second), 37)
        self.assertEqual(k.pcc_kit_surface_destroy(first), 0)
        self.assertEqual(removed, [("first", a_child), ("first", a)])
        self.assertEqual(m.freed.count(a_text), 1)
        self.assertEqual(k.pcc_kit_surface_destroy(first), -1)
        self.assertEqual(self.run_on(first, check_second), -1)
        self.assertEqual(self.run_on(second, check_second), 37)
        self.assertEqual(k.pcc_kit_surface_destroy(second), 0)
        self.assertEqual(removed[-2:], [("second", b_child), ("second", b)])
        self.assertEqual(m.freed.count(b_text), 1)
        self.assertEqual(k.pcc_kit_is_valid(b), 0)
        self.assertEqual(k.pcc_kit_live_nodes(), 1)
        self.assertEqual(k.pcc_kit_focused(self.default), 1)
        self.assertEqual(set(m.blocks), before)

    def test_failed_creation_and_reentry_preserve_the_owner(self):
        k, m = self.kit, self.mem
        self.assertEqual(self.exports["pcc_kit_surface_create"], ("i64", ("i64",)))
        self.assertEqual(self.exports["pcc_kit_surface_run"], ("i32", ("i64", "ptr", "ptr")))
        self.assertEqual(self.exports["pcc_kit_surface_destroy"], ("i32", ("i64",)))
        handle = k.pcc_kit_surface_create(1)
        before = {addr: bytes(data) for addr, data in m.blocks.items()}
        for offset in (1, 2, 3):
            m.fail_on_call = m.calloc_calls + offset
            self.assertEqual(k.pcc_kit_surface_create(1), -2)
            self.assertEqual({addr: bytes(data) for addr, data in m.blocks.items()}, before)
        self.assertEqual(k.pcc_kit_surface_create(0), -1)
        self.assertEqual(k.pcc_kit_surface_run(handle, 0, 0), -1)

        def visit(_):
            self.assertEqual(k.pcc_kit_surface_run(handle, 101, 0), -3)
            self.assertEqual(k.pcc_kit_surface_create(1), -3)
            self.assertEqual(k.pcc_kit_surface_destroy(handle), -3)
            self.assertEqual(k.pcc_kit_init(8), -3)
            node = k.pcc_kit_create(-1)
            self.assertEqual(k.pcc_kit_destroy_subtree(node), 1)
            self.assertNotEqual(k.pcc_kit_create(-1), node)
            self.assertEqual(k.pcc_kit_is_valid(node), 0)
            raise RuntimeError("callback failed")

        with self.assertRaisesRegex(RuntimeError, "callback failed"):
            self.run_on(handle, visit)
        self.assertEqual(k.pcc_kit_focused(self.default), 1)
        self.assertEqual(self.run_on(handle, lambda arg: -42), -42)
        self.assertEqual(k.pcc_kit_surface_destroy(handle), 0)

    def test_handle_is_local_to_the_creating_thread(self):
        k, m = self.kit, self.mem
        handle = k.pcc_kit_surface_create(2)
        owner = m.globals["pcc_kit_surfaces"]
        m.define_global("pcc_kit_surfaces", 0)
        self.assertEqual(self.run_on(handle, lambda arg: 9), -1)
        self.assertEqual(k.pcc_kit_surface_destroy(handle), -1)
        m.free(m.globals["pcc_kit_surfaces"])
        m.globals["pcc_kit_surfaces"] = owner
        self.assertEqual(k.pcc_kit_surface_destroy(handle), 0)


class MountTests(unittest.TestCase):
    def setUp(self):
        self.k, self.m, exports = load_kernel()
        self.assertEqual(exports["pcc_kit_surface_commit"], ("i64", ("i64", "ptr", "i64")))
        self.contract = json.loads(CONTRACT.read_text())["mount_batch"]
        self.out = self.m.allocate(2048)
        self.handle = self.k.pcc_kit_surface_create(8)
        self.rows = {}
        self.version = 0

    def run_callback(self, method):
        self.m.callbacks[99] = method
        self.assertEqual(self.k.pcc_kit_surface_run(self.handle, 99, self.out), 0)

    def receive(self, size):
        # Decode from the caller's buffer after the callback has returned.
        data = self.m.read(self.out, size)
        version, handle, base, revision, changes, removals = struct.unpack_from("<6q", data)
        self.assertEqual((version, handle, base, revision),
                         (self.contract["version"], self.handle, self.version, self.version + 1))
        cursor = 48
        updated = []
        for _ in range(changes):
            row = dict(zip(self.contract["row_i64"], struct.unpack_from("<14q", data, cursor), strict=True))
            cursor += 112
            length = row["text_bytes"]
            row["text"] = data[cursor:cursor + length]
            cursor += (length + 7) & -8
            self.rows[row["node"]] = row
            updated.append(row["node"])
        removed = list(struct.unpack_from(f"<{removals}q", data, cursor))
        self.assertEqual(cursor + removals * 8, len(data))
        for node in removed:
            del self.rows[node]
        self.version = revision
        return updated, removed

    def test_text_outlives_nodes_and_surface_and_unchanged_rows_stay_local(self):
        k, m = self.k, self.m
        text = "测试\0🍎".encode()
        source = m.source(text)
        baseline = set(m.blocks)

        def first(out):
            self.root = k.pcc_kit_create(-1)
            self.child = k.pcc_kit_create(self.root)
            k.pcc_kit_rect(self.root, 0, 0, 100, 200, 0xFFFFFFFF)
            k.pcc_kit_text(self.child, 2, 3, source, len(text), 16, 0xFF000000)
            k.pcc_kit_focus(self.child)
            self.size = k.pcc_kit_surface_commit(self.root, out, 2048)
            return 0

        self.run_callback(first)
        m.write(source, b"Z")
        self.assertEqual(self.receive(self.size), ([self.root, self.child], []))
        self.assertEqual(self.rows[self.root]["argb"], 0xFFFFFFFF)
        self.assertEqual(self.rows[self.child]["text"], text)
        self.assertEqual(self.rows[self.child]["flags"], 1 | 4 | 8)

        def second(out):
            self.size = k.pcc_kit_surface_commit(self.root, out, 2048)
            return 0

        self.run_callback(second)
        self.assertEqual(self.receive(self.size), ([self.child], []))
        self.assertEqual(self.rows[self.child]["text"], b"Z" + text[1:])
        self.run_callback(second)
        self.assertEqual(self.receive(self.size), ([], []))
        self.assertEqual(self.size, 48)

        def last(out):
            self.assertEqual(k.pcc_kit_text_copy(self.child, 1, 2, source, 1, 18, 42), 0)
            self.size = k.pcc_kit_surface_commit(self.root, out, 2048)
            return 0

        self.run_callback(last)
        m.free(source)
        self.assertEqual(k.pcc_kit_surface_destroy(self.handle), 0)
        self.assertEqual(self.receive(self.size), ([self.child], []))
        self.assertEqual(self.rows[self.child]["text"], b"Z")
        self.assertEqual(self.rows[self.child]["font_flags"], 18)
        self.assertEqual(set(m.blocks), baseline - set(m.freed))
        self.assertEqual(set(m.blocks), set(m.globals.values()) | {self.out})

    def test_tab_role_preserves_handler_bits_and_rejects_unknown_roles(self):
        k = self.k
        self.assertEqual(self.contract["control_roles"]["tabs"], 12)
        self.assertEqual(self.contract["apple_application_v3"]["kinds"]["close_tab"], 22)

        def update(out):
            self.root = k.pcc_kit_create(-1)
            self.child = k.pcc_kit_create(self.root)
            k.pcc_kit_text(self.child, 0, 0, 0, 0, 14, 0)
            k.pcc_kit_handler(self.child, 1)
            k.pcc_kit_key_handler(self.child, 1)
            self.assertEqual(k.pcc_kit_control_role(self.child, 12), 0)
            self.assertEqual(k.pcc_kit_control_role(self.child, 13), -1)
            self.size = k.pcc_kit_surface_commit(self.root, out, 2048)
            return 0

        self.run_callback(update)
        self.assertEqual(k.pcc_kit_surface_destroy(self.handle), 0)
        self.receive(self.size)
        self.assertEqual(self.rows[self.child]["event_flags"], 12 << 8 | 3)

    def test_reorder_reparent_recycle_and_unmount(self):
        k = self.k

        def update(out):
            if self.version == 0:
                self.root = k.pcc_kit_create(-1)
                self.left = k.pcc_kit_create(self.root)
                self.right = k.pcc_kit_create(self.root)
                self.child = k.pcc_kit_create(self.left)
            elif self.version == 1:
                self.assertEqual(k.pcc_kit_insert_before(self.root, self.right, self.left), 0)
                self.assertEqual(k.pcc_kit_append_child(self.right, self.child), 0)
            elif self.version == 2:
                self.assertEqual(k.pcc_kit_destroy_subtree(self.right), 2)
                self.new = k.pcc_kit_create(self.root)
                self.assertEqual(k._slot(self.new), k._slot(self.right))
            self.size = k.pcc_kit_surface_commit(self.root if self.version < 3 else -1, out, 2048)
            return 0

        self.run_callback(update)
        self.assertEqual(self.receive(self.size), ([self.root, self.left, self.child, self.right], []))
        self.run_callback(update)
        self.assertEqual(self.receive(self.size), ([self.right, self.child, self.left], []))
        self.assertEqual(self.rows[self.left]["previous_sibling"], self.right)
        self.assertEqual(self.rows[self.child]["parent"], self.right)
        self.run_callback(update)
        self.assertEqual(self.receive(self.size), ([self.left, self.new], [self.child, self.right]))
        self.run_callback(update)
        self.assertEqual(self.receive(self.size), ([], [self.new, self.left, self.root]))
        self.assertEqual(self.rows, {})
        self.assertEqual(k.pcc_kit_surface_destroy(self.handle), 0)

    def test_failures_preserve_bytes_and_baseline(self):
        k, m = self.k, self.m
        self.assertEqual(k.pcc_kit_surface_commit(-1, self.out, 2048), -1)

        def visit(out):
            root = k.pcc_kit_create(-1)
            child = k.pcc_kit_create(root)
            self.receive(k.pcc_kit_surface_commit(root, out, 2048))
            k.pcc_kit_rect(child, 5, 6, 7, 8, 0)
            before = {addr: bytes(data) for addr, data in m.blocks.items()}
            self.assertEqual(k.pcc_kit_surface_commit(child, out, 2048), -1)
            self.assertEqual(k.pcc_kit_surface_commit(root, 0, 0), -160)
            self.assertEqual(k.pcc_kit_surface_commit(root, out, 159), -160)
            m.fail_on_call = m.calloc_calls + 1
            self.assertEqual(k.pcc_kit_surface_commit(root, out, 2048), -2)
            self.assertEqual({addr: bytes(data) for addr, data in m.blocks.items()}, before)
            self.assertEqual(self.receive(k.pcc_kit_surface_commit(root, out, 160)), ([child], []))
            self.assertEqual(self.rows[child]["width"], 7)
            return 0

        self.run_callback(visit)
        self.assertEqual(k.pcc_kit_surface_destroy(self.handle), 0)


class OwnedTextTests(unittest.TestCase):
    def setUp(self):
        self.kit, self.memory, self.exports = load_kernel()
        self.assertEqual(self.kit.pcc_kit_init(8), 0)
        self.node = self.kit.pcc_kit_create(-1)

    def copy(self, value=b"hello", node=None):
        if node is None:
            node = self.node
        source = self.memory.source(value)
        self.assertEqual(self.kit.pcc_kit_text_copy(node, 12, 34, source, len(value), 16, 0xFF123456), 0)
        return source, self.kit._n8(node, 120)

    def snapshot(self):
        return {address: bytes(data) for address, data in self.memory.blocks.items()}

    def test_frozen_abi_and_contract(self):
        arguments = ("i64", "i64", "i64", "ptr", "i64", "i64", "i32")
        self.assertEqual(self.exports["pcc_kit_text_copy"], ("i32", arguments))
        self.assertEqual(self.exports["pcc_kit_text"], ("void", arguments))
        self.assertEqual(self.kit.NODE_SIZE, 208)
        contract = json.loads(CONTRACT.read_text(encoding="utf-8"))["kernel_text"]
        self.assertEqual(contract["node_record_bytes"], 208)
        self.assertEqual(contract["text_pointer_offset"], 120)
        self.assertEqual(contract["text_byte_length_offset"], 104)
        self.assertEqual(contract["copy"]["symbol"], "pcc_kit_text_copy")
        self.assertEqual(contract["copy"]["abi"], "i32(i64 node, i64 x, i64 y, ptr utf8, i64 byte_length, i64 font, i32 color)")

    def test_utf8_copy_outlives_input_and_is_nul_terminated(self):
        value = "Hi, café 🙂".encode("utf-8")
        source, owned = self.copy(value)
        self.assertNotEqual(source, owned)
        self.memory.free(source)
        self.assertEqual(self.memory.read(owned, len(value) + 1), value + b"\0")
        self.assertEqual(self.kit._n8(self.node, 104), len(value))
        self.assertEqual(self.kit._n8(self.node, 48), len(value) * 7)
        self.assertEqual(self.kit._n8(self.node, 32), 12)
        self.assertEqual(self.kit._n8(self.node, 40), 34)
        self.assertEqual(self.kit._n8(self.node, 112), 16)
        self.assertEqual(self.kit._n4(self.node, 88), 2)
        owners = self.memory.global_value("pcc_kit_owned_text")
        self.assertEqual(self.memory.load(owners, self.node * 8, 8), owned)

    def test_embedded_nul_and_explicit_byte_length(self):
        source = self.memory.source(b"a\0b trailing")
        self.assertEqual(self.kit.pcc_kit_text_copy(self.node, 0, 0, source, 3, 12, 1), 0)
        self.assertEqual(self.memory.read(self.kit._n8(self.node, 120), 4), b"a\0b\0")

    def test_invalid_input_is_atomic_and_does_not_allocate(self):
        source, owned = self.copy()
        stale = self.kit.pcc_kit_create(-1)
        self.assertEqual(self.kit.pcc_kit_destroy_subtree(stale), 1)
        before = self.snapshot()
        calls = self.memory.calloc_calls
        cases = ((-1, source, 5), (stale, source, 5), (99, source, 5),
                 (self.node, source, -1), (self.node, 0, 1),
                 (self.node, source, 0x124924924924924A),
                 (self.node, source, 0x7FFFFFFFFFFFFFFF))
        for node, pointer, length in cases:
            with self.subTest(node=node, pointer=pointer, length=length):
                self.assertEqual(self.kit.pcc_kit_text_copy(node, 99, 98, pointer, length, 97, 96), -1)
                self.assertEqual(self.snapshot(), before)
                self.assertEqual(self.memory.calloc_calls, calls)
        self.assertNotIn(owned, self.memory.freed)

    def test_failed_replacement_preserves_owned_node(self):
        source, owned = self.copy()
        before = self.snapshot()
        self.memory.fail_on_call = self.memory.calloc_calls + 1
        self.assertEqual(self.kit.pcc_kit_text_copy(self.node, 9, 8, source, 5, 7, 6), -2)
        self.assertEqual(self.snapshot(), before)
        self.assertNotIn(owned, self.memory.freed)

    def test_copy_from_self_and_interior_alias_precedes_release(self):
        _, original = self.copy(b"abcdef")
        self.assertEqual(self.kit.pcc_kit_text_copy(self.node, 0, 0, original, 6, 12, 1), 0)
        replacement = self.kit._n8(self.node, 120)
        self.assertEqual(self.memory.read(replacement, 7), b"abcdef\0")
        self.assertEqual(self.memory.freed.count(original), 1)
        self.assertEqual(self.kit.pcc_kit_text_copy(self.node, 0, 0, replacement + 2, 4, 12, 1), 0)
        final = self.kit._n8(self.node, 120)
        self.assertEqual(self.memory.read(final, 5), b"cdef\0")
        self.assertEqual(self.memory.freed.count(replacement), 1)

    def test_borrowed_and_owned_replacement_release_only_owned_storage(self):
        caller_owned = self.memory.source(b"borrowed")
        self.kit.pcc_kit_text(self.node, 0, 0, caller_owned, 8, 12, 1)
        self.assertEqual(self.kit._n8(self.node, 120), caller_owned)
        _, copied = self.copy(b"owned")
        self.assertNotIn(caller_owned, self.memory.freed)
        self.kit.pcc_kit_text(self.node, 0, 0, caller_owned, 8, 12, 1)
        self.assertEqual(self.memory.freed.count(copied), 1)
        self.assertEqual(self.kit._n8(self.node, 120), caller_owned)
        self.kit.pcc_kit_destroy_subtree(self.node)
        self.assertNotIn(caller_owned, self.memory.freed)
        self.assertEqual(self.memory.freed.count(copied), 1)

    def test_empty_text_releases_without_allocation_and_accepts_null(self):
        _, copied = self.copy()
        calls = self.memory.calloc_calls
        self.memory.fail_on_call = calls + 1
        self.assertEqual(self.kit.pcc_kit_text_copy(self.node, 4, 5, 0, 0, 12, 1), 0)
        self.assertEqual(self.memory.calloc_calls, calls)
        self.assertEqual(self.kit._n8(self.node, 120), 0)
        self.assertEqual(self.kit._n8(self.node, 104), 0)
        self.assertEqual(self.kit._n4(self.node, 88), 2)
        self.assertEqual(self.memory.freed.count(copied), 1)
        self.kit.pcc_kit_destroy_subtree(self.node)
        self.assertEqual(self.memory.freed.count(copied), 1)

    def test_rect_and_text_kind_preserve_ownership(self):
        _, copied = self.copy()
        self.kit.pcc_kit_rect(self.node, 1, 2, 30, 40, 5)
        self.assertEqual(self.kit.pcc_kit_node_kind(self.node, 2), 0)
        self.assertEqual(self.kit.pcc_kit_node_kind(self.node, 4), -1)
        self.assertEqual(self.kit._n8(self.node, 120), copied)
        self.assertEqual(self.kit._n4(self.node, 88), 2)
        self.assertNotIn(copied, self.memory.freed)
        self.assertEqual(self.memory.read(copied, 6), b"hello\0")

    def test_every_nontext_kind_change_releases_once(self):
        for kind in (0, 1, 3):
            with self.subTest(kind=kind):
                _, copied = self.copy()
                self.assertEqual(self.kit.pcc_kit_node_kind(self.node, kind), 0)
                self.assertEqual(self.kit.pcc_kit_node_kind(self.node, kind), 0)
                self.assertEqual(self.memory.freed.count(copied), 1)
                self.assertEqual(self.kit._n8(self.node, 120), 0)
                self.assertEqual(self.kit._n8(self.node, 104), 0)
        for on in (0, 1):
            with self.subTest(scroll=on):
                _, copied = self.copy()
                self.kit.pcc_kit_scroll_container(self.node, on)
                self.kit.pcc_kit_scroll_container(self.node, on)
                self.assertEqual(self.memory.freed.count(copied), 1)
                self.assertEqual(self.kit._n4(self.node, 88), 3 if on else 0)

    def test_subtree_removal_hook_and_slot_reuse_release_exactly_once(self):
        child = self.kit.pcc_kit_create(self.node)
        leaf = self.kit.pcc_kit_create(child)
        _, root_text = self.copy()
        _, child_text = self.copy(b"child", child)
        borrowed = self.memory.source(b"leaf")
        self.kit.pcc_kit_text(leaf, 0, 0, borrowed, 4, 12, 1)
        seen = []

        def on_remove(node):
            pointer = self.kit._n8(node, 120)
            self.memory.read(pointer, self.kit._n8(node, 104))
            seen.append(node)
            return 0

        self.memory.callbacks[77] = on_remove
        self.kit.pcc_kit_set_removal_hook(77)
        self.assertEqual(self.kit.pcc_kit_destroy_subtree(self.node), 3)
        self.assertEqual(seen, [leaf, child, self.node])
        self.assertEqual(self.memory.freed.count(root_text), 1)
        self.assertEqual(self.memory.freed.count(child_text), 1)
        self.assertNotIn(borrowed, self.memory.freed)
        self.assertEqual(self.kit.pcc_kit_destroy_subtree(self.node), -1)
        recycled = self.kit.pcc_kit_create(-1)
        self.assertNotEqual(recycled, self.node)
        self.assertEqual(self.kit._slot(recycled), self.kit._slot(self.node))
        self.assertEqual(self.kit._n8(recycled, 120), 0)
        _, recycled_text = self.copy(b"new", recycled)
        self.assertEqual(self.kit.pcc_kit_destroy_subtree(recycled), 1)
        self.assertEqual(self.memory.freed.count(recycled_text), 1)
        self.assertEqual(self.memory.freed.count(root_text), 1)

    def test_reinit_failures_preserve_all_state_and_success_releases_once(self):
        _, copied = self.copy()
        child = self.kit.pcc_kit_create(self.node)
        _, retired = self.copy(b"retired", child)
        self.kit.pcc_kit_destroy_subtree(child)
        self.kit.pcc_kit_focus(self.node)
        old_pool = self.memory.global_value("pcc_kit_pool")
        old_owners = self.memory.global_value("pcc_kit_owned_text")
        before = self.snapshot()
        for capacity in (0, -1, 8193):
            self.assertEqual(self.kit.pcc_kit_init(capacity), -1)
            self.assertEqual(self.snapshot(), before)
        for fail_at in (1, 2):
            with self.subTest(allocation=fail_at):
                self.memory.fail_on_call = self.memory.calloc_calls + fail_at
                self.assertEqual(self.kit.pcc_kit_init(4), -2)
                self.assertEqual(self.snapshot(), before)
                self.assertEqual(self.kit.pcc_kit_is_valid(self.node), 1)
                self.assertNotIn(copied, self.memory.freed)
        self.memory.fail_on_call = -1
        self.assertEqual(self.kit.pcc_kit_init(4), 0)
        for address in (copied, retired, old_pool, old_owners):
            self.assertEqual(self.memory.freed.count(address), 1)
        self.assertEqual(self.kit.pcc_kit_live_nodes(), 0)
        self.assertEqual(self.kit.pcc_kit_available_nodes(), 4)
        self.assertEqual(self.memory.global_value("pcc_kit_focus_node"), -1)
        self.assertEqual(self.kit.pcc_kit_init(4), 0)
        self.assertEqual(self.memory.freed.count(copied), 1)

    def test_initial_allocation_failure_leaves_uninitialized_state_safe(self):
        for fail_at in (1, 2):
            kit, memory, _ = load_kernel()
            before = {address: bytes(data) for address, data in memory.blocks.items()}
            memory.fail_on_call = fail_at
            self.assertEqual(kit.pcc_kit_init(2), -2)
            self.assertEqual({address: bytes(data) for address, data in memory.blocks.items()}, before)
            self.assertEqual(kit.pcc_kit_live_nodes(), 0)
            self.assertEqual(kit.pcc_kit_available_nodes(), 0)
            self.assertEqual(kit.pcc_kit_create(-1), -1)
            self.assertEqual(kit.pcc_kit_text_copy(0, 0, 0, 0, 0, 12, 1), -1)


if __name__ == "__main__":
    unittest.main(verbosity=2)

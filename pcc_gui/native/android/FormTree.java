package org.allstoalls.pcc.gui;

import java.nio.ByteBuffer;
import java.nio.ByteOrder;
import java.nio.charset.CharacterCodingException;
import java.nio.charset.Charset;
import java.util.ArrayList;
import java.util.Collections;
import java.util.HashMap;
import java.util.HashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;

/** A versioned snapshot of the flat adaptive form contract. */
public final class FormTree {
    public static final class Row {
        public final long id, parent, previous;
        public final int role;
        public final boolean visible;
        public final String text;

        private Row(ByteBuffer input) {
            check(input.remaining() >= 112);
            id = input.getLong();
            parent = input.getLong();
            previous = input.getLong();
            long kind = input.getLong();
            input.position(input.position() + 32);
            long flags = input.getLong();
            visible = (flags & 1) != 0;
            input.position(input.position() + 24);
            long events = input.getLong();
            role = (int) ((events >>> 8) & 255);
            long size = input.getLong();
            check(id >= 0 && flags >= 0 && flags <= 15 && size >= 0 && size <= input.remaining());
            if (parent == -1) {
                check(previous == -1 && kind == 0 && role == 0 && size == 0);
            } else {
                check(parent >= 0 && previous >= -1 && kind == 2 && role >= 1 && role <= 7);
                if (role == 3) check((events & 2) != 0);
                if (role == 4 || role == 5) check((events & 1) != 0);
            }
            ByteBuffer slice = input.slice();
            slice.limit((int) size);
            try {
                text = Charset.forName("UTF-8").newDecoder().decode(slice).toString();
            } catch (CharacterCodingException badText) {
                throw new IllegalArgumentException("Invalid form text", badText);
            }
            input.position(input.position() + (int) size);
            while ((input.position() & 7) != 0) check(input.hasRemaining() && input.get() == 0);
            if (role == 6) {
                double percentage = Double.parseDouble(text);
                check(percentage >= 0 && percentage <= 100);
            }
        }
    }

    public final long handle;
    private long revision;
    private Map<Long, Row> rows = new HashMap<>();
    private List<Row> controls = Collections.emptyList();

    public FormTree(long handle) {
        check(handle > 0);
        this.handle = handle;
    }

    private static void check(boolean condition) {
        if (!condition) throw new IllegalArgumentException("Invalid form batch");
    }

    public long revision() { return revision; }
    public List<Row> controls() { return controls; }
    public Row lookup(long id) { return rows.get(id); }

    public void apply(byte[] delta) {
        check(delta != null && delta.length >= 48 && delta.length <= 1048576);
        ByteBuffer in = ByteBuffer.wrap(delta).order(ByteOrder.LITTLE_ENDIAN);
        check(in.getLong() == 1 && in.getLong() == handle && in.getLong() == revision);
        long next = in.getLong(), changed = in.getLong(), removed = in.getLong();
        check(next > 0 && next == revision + 1 && changed >= 0 && changed <= 512);
        check(removed >= 0 && removed <= rows.size());
        Map<Long, Row> staged = new HashMap<>(rows);
        Set<Long> touched = new HashSet<>();
        for (long i = 0; i < changed; i++) {
            Row row = new Row(in);
            check(touched.add(row.id));
            staged.put(row.id, row);
        }
        check(in.remaining() == removed * 8);
        for (long i = 0; i < removed; i++) {
            long id = in.getLong();
            check(touched.add(id) && staged.remove(id) != null);
        }
        check(staged.size() <= 512);
        Row root = null;
        Map<Long, Row> after = new HashMap<>();
        for (Row row : staged.values()) {
            if (row.parent == -1) {
                check(root == null);
                root = row;
            } else {
                check(after.put(row.previous, row) == null);
            }
        }
        List<Row> ordered = new ArrayList<>();
        if (!staged.isEmpty()) {
            check(root != null);
            Row item = after.remove(-1L);
            while (item != null) {
                check(item.parent == root.id);
                if (root.visible && item.visible) ordered.add(item);
                item = after.remove(item.id);
            }
            check(after.isEmpty());
        }
        rows = staged;
        controls = Collections.unmodifiableList(ordered);
        revision = next;
    }
}

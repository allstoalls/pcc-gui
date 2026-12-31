import Foundation

// The engine hands off byte-owned records. Nothing in this model points
// into the engine's node pool or a previous request.
struct MountRow: Equatable, Identifiable {
    let id, parent, previous, kind, x, y, width, height, flags, argb: Int64
    let scroll, font, events: Int64
    let text: String
}

enum MountError: Error { case malformed, revision, hierarchy }

private struct Reader {
    let bytes: Data
    var offset = 0
    var remaining: Int { bytes.count - offset }

    mutating func word() throws -> Int64 {
        guard remaining >= 8 else { throw MountError.malformed }
        defer { offset += 8 }
        return bytes.withUnsafeBytes {
            Int64(littleEndian: $0.loadUnaligned(fromByteOffset: offset, as: Int64.self))
        }
    }

    mutating func string() throws -> String {
        let length = try word()
        guard length >= 0, length <= remaining else { throw MountError.malformed }
        let end = offset + Int(length)
        let next = (end + 7) & ~7
        guard next <= bytes.count, bytes[end..<next].allSatisfy({ $0 == 0 }),
              let result = String(data: bytes[offset..<end], encoding: .utf8)
        else { throw MountError.malformed }
        offset = next
        return result
    }
}

struct MountedSurface {
    private(set) var surface: Int64?
    private(set) var revision: Int64 = 0
    private(set) var rows: [Int64: MountRow] = [:]
    private(set) var ordered: [MountRow] = []

    mutating func apply(_ data: Data) throws {
        var input = Reader(bytes: Data(data))
        guard try input.word() == 1 else { throw MountError.malformed }
        let handle = try input.word(), base = try input.word(), next = try input.word()
        guard handle > 0, surface == nil || surface == handle, base == revision,
              base < Int64.max, next == base + 1 else { throw MountError.revision }
        let changes = try input.word(), removals = try input.word()
        guard changes >= 0, changes <= input.remaining / 112,
              removals >= 0, removals <= rows.count else { throw MountError.malformed }
        var result = rows
        var seen = Set<Int64>()
        for _ in 0..<changes {
            let row = try MountRow(
                id: input.word(), parent: input.word(), previous: input.word(),
                kind: input.word(), x: input.word(), y: input.word(),
                width: input.word(), height: input.word(), flags: input.word(),
                argb: input.word(), scroll: input.word(), font: input.word(),
                events: input.word(), text: input.string())
            guard row.id >= 0, seen.insert(row.id).inserted, (0...3).contains(row.kind),
                  row.flags >= 0, row.flags <= 15, row.kind == 2 || row.text.isEmpty
            else { throw MountError.malformed }
            result[row.id] = row
        }
        for _ in 0..<removals {
            let retired = try input.word()
            guard seen.insert(retired).inserted, result.removeValue(forKey: retired) != nil
            else { throw MountError.malformed }
        }
        guard input.remaining == 0 else { throw MountError.malformed }

        // A row may precede its parent in this delta. Validate the merged
        // tree before publishing even one native change.
        var first: [Int64: Int64] = [:], successor: [Int64: Int64] = [:]
        for row in result.values {
            guard row.parent == -1 || result[row.parent] != nil else { throw MountError.hierarchy }
            if row.previous == -1 {
                guard first[row.parent] == nil else { throw MountError.hierarchy }
                first[row.parent] = row.id
            } else {
                guard row.parent >= 0, result[row.previous]?.parent == row.parent,
                      successor[row.previous] == nil else { throw MountError.hierarchy }
                successor[row.previous] = row.id
            }
        }
        var stack = [Int64](), order = [MountRow]()
        if let root = first[-1] { stack.append(root) }
        while let id = stack.popLast() {
            guard let row = result[id], order.count < result.count else { throw MountError.hierarchy }
            order.append(row)
            if let sibling = successor[id] { stack.append(sibling) }
            if let child = first[id] { stack.append(child) }
        }
        guard order.count == result.count else { throw MountError.hierarchy }
        surface = handle
        revision = next
        rows = result
        ordered = order
    }

    var consoleText: String {
        ordered.filter { $0.kind == 2 && ($0.flags & 1) != 0 }.map { $0.text }.joined(separator: "\n")
    }
}

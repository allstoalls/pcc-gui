import SwiftUI

typealias FormDispatch = @convention(c) (UnsafeMutableRawPointer) -> Int32

@MainActor
final class FormSurface: ObservableObject {
    @Published private(set) var tree = MountedSurface()
    @Published private(set) var error: String?
    private(set) var changed = 0
    private let handle: Int64
    private let dispatch: FormDispatch
    private var busy = false
    private var closed = false

    func retire() { closed = true }

    init(handle: Int64, dispatch: @escaping FormDispatch) {
        self.handle = handle
        self.dispatch = dispatch
    }

    func send(_ node: Int64, _ kind: Int64, _ value: String = "") {
        guard !closed, !busy, error == nil else { return }
        busy = true
        defer { busy = false }
        let capacity = 1024 * 1024
        let packet = UnsafeMutableRawPointer.allocate(byteCount: 64 + capacity, alignment: 8)
        defer { packet.deallocate() }
        let count = value.utf8.count
        guard count <= capacity else { error = "Input exceeds the surface limit."; return }
        for (index, number) in [handle, tree.revision, node, kind, 0, Int64(count), Int64(capacity), 0].enumerated() {
            packet.storeBytes(of: number, toByteOffset: index * 8, as: Int64.self)
        }
        let status = value.utf8CString.withUnsafeBytes { text in
            packet.storeBytes(of: text.baseAddress!, toByteOffset: 32, as: UnsafeRawPointer.self)
            return dispatch(packet)
        }
        let size = packet.load(fromByteOffset: 56, as: Int64.self)
        guard status == 0, size >= 48, size <= capacity else {
            error = "Surface event failed (\(status))."
            return
        }
        do {
            var next = tree
            try next.apply(Data(bytes: packet.advanced(by: 64), count: Int(size)))
            guard next.surface == handle else { throw MountError.revision }
            changed = Int(packet.load(fromByteOffset: 96, as: Int64.self))
            tree = next
        } catch { self.error = "Invalid surface update." }
    }
}

struct NativeForm: View {
    @ObservedObject var surface: FormSurface

    @ViewBuilder private func control(_ row: MountRow) -> some View {
        switch (row.events >> 8) & 255 {
        case 1:
            Text(row.text).font(.system(.largeTitle, design: .rounded).bold()).accessibilityAddTraits(.isHeader)
        case 3:
            TextField("", text: Binding(get: { surface.tree.rows[row.id]?.text ?? "" },
                                       set: { surface.send(row.id, 2, $0) }))
                .textFieldStyle(.plain).font(.body).padding(14)
                .background(Color.secondary.opacity(0.09), in: RoundedRectangle(cornerRadius: 12))
                .accessibilityLabel("Text input")
        case 4:
            Button(row.text) { surface.send(row.id, 1) }
                .frame(maxWidth: .infinity, minHeight: 44)
                .buttonStyle(.borderedProminent).controlSize(.large)
                .keyboardShortcut(.defaultAction)
                .accessibilityLabel(Text(row.text))
        case 5:
            Button(row.text) { surface.send(row.id, 1) }
                .frame(maxWidth: .infinity, minHeight: 36)
                .buttonStyle(.bordered).controlSize(.large).accessibilityLabel(Text(row.text))
        case 6:
            ProgressView(value: min(100, max(0, Double(row.text) ?? 0)), total: 100)
                .controlSize(.large).padding(.bottom, 14)
                .accessibilityLabel("Progress").accessibilityValue(row.text + "%")
        case 7:
            Text(row.text).font(.caption.weight(.bold)).tracking(2).foregroundStyle(.tint)
        default:
            Text(row.text).font(.body.weight(.medium))
        }
    }

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 18) {
                if let error = surface.error { Text(error).foregroundStyle(.red) }
                ForEach(surface.tree.ordered.filter { $0.kind == 2 && $0.flags & 1 == 1 }) { row in
                    control(row).accessibilityIdentifier("node-\(row.id)")
                }
            }.accessibilityElement(children: .contain)
                .padding(28).frame(maxWidth: 510, alignment: .leading)
                .background(.background, in: RoundedRectangle(cornerRadius: 24))
                .shadow(color: .black.opacity(0.065), radius: 18, y: 8)
                .padding(20).frame(maxWidth: .infinity)
        }.background(Color.indigo.opacity(0.055)).tint(.indigo)
    }
}

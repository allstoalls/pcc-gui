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
    private let application: Bool
    private(set) var scene: FormScene?
    @Published var palette = false
    var pendingCommand: String?
    var windowAction: (String, String) -> Bool = { _, _ in false }
    var changedScene: (FormScene) -> Void = { _ in }

    private var dropTicket: UInt64 = 0
    private var dropProgress: Progress?

    func beginDrop() -> UInt64 {
        dropTicket &+= 1
        dropProgress?.cancel()
        dropProgress = nil
        return dropTicket
    }

    func ownsDrop(_ ticket: UInt64) -> Bool {
        !closed && error == nil && ticket == dropTicket
    }

    func trackDrop(_ progress: Progress, _ ticket: UInt64) {
        if ownsDrop(ticket) { dropProgress = progress }
        else { progress.cancel() }
    }

    func retire() {
        closed = true
        _ = beginDrop()
        changedScene = { _ in }
        windowAction = { _, _ in false }
    }

    init(handle: Int64, dispatch: @escaping FormDispatch, application: Bool = false) {
        self.handle = handle
        self.dispatch = dispatch
        self.application = application
    }

    func permitClose() -> Bool {
        if !application || closed || error != nil { return true }
        guard !busy else { return false }
        var fields: [Int64] = [handle, tree.revision, -1, 9, 0, 0, 0, 0]
        return fields.withUnsafeMutableBytes { dispatch($0.baseAddress!) } == 0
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
        if status == -5 && [1, 2, 5, 7, 8, 11, 17, 18, 21, 22, 23, 24, 26].contains(kind) { return }
        guard status == 0, size >= 48, size <= capacity else {
            error = "Surface event failed (\(status))."
            return
        }
        do {
            var next = tree
            try next.apply(Data(bytes: packet.advanced(by: 64), count: Int(size)))
            guard next.surface == handle else { throw MountError.revision }
            changed = Int(packet.load(fromByteOffset: 96, as: Int64.self))
            if application {
                for (index, number) in [handle, next.revision, -1, 6, 0, 0, Int64(capacity), 0].enumerated() {
                    packet.storeBytes(of: number, toByteOffset: index * 8, as: Int64.self)
                }
                let result = dispatch(packet)
                let length = packet.load(fromByteOffset: 56, as: Int64.self)
                guard result == 0, length > 0, length <= capacity else { throw MountError.malformed }
                let data = Data(bytes: packet.advanced(by: 64), count: Int(length))
                let description = try JSONDecoder().decode(FormScene.self, from: data)
                try description.validate(next)
                scene = description
                changedScene(description)
            }
            tree = next
        } catch {
            NSLog("Surface update failed: %@", String(describing: error))
            self.error = "Invalid surface update."
        }
    }
}

struct NativeForm: View {
    @ObservedObject var surface: FormSurface
    @State private var focus: Int64?
    @State private var restoreFocus: Int64?
    @State private var compactColumn = NavigationSplitViewColumn.detail

    private var visible: [MountRow] {
        surface.tree.ordered.filter { $0.kind == 2 && $0.flags & 1 == 1 }
    }

    @ViewBuilder private func action(_ command: AppAction) -> some View {
        let button = Button(command.title) { surface.send(-1, 5, command.id) }.disabled(!command.enabled)
        #if os(iOS)
        let parts = command.shortcut.split(separator: "+")
        if let key = parts.last?.first {
            let modifiers = EventModifiers(rawValue: (parts.contains("cmd") ? EventModifiers.command.rawValue : 0)
                | (parts.contains("ctrl") ? EventModifiers.control.rawValue : 0)
                | (parts.contains("shift") ? EventModifiers.shift.rawValue : 0)
                | (parts.contains("alt") ? EventModifiers.option.rawValue : 0))
            button.keyboardShortcut(KeyEquivalent(key), modifiers: modifiers)
        } else { button }
        #else
        button
        #endif
    }

    private func control(_ row: MountRow) -> some View {
        let info = surface.scene?.rows[String(row.id)]
        return content(row, info)
            .disabled(info?.enabled == false)
            .modifier(FormDropTarget(surface: surface, node: row.id))
    }

    @ViewBuilder private func content(_ row: MountRow, _ info: FormRowInfo?) -> some View {
        switch row.role {
        case 1:
            Text(row.text).font(.system(.largeTitle, design: .rounded).bold()).accessibilityAddTraits(.isHeader)
                .modifier(FormAccessibility(info: info, text: row.text))
        case 3:
            FormEditor(id: row.id, text: row.text, label: info?.label ?? "Text input",
                       focus: $focus, hint: info?.hint ?? "",
                       submit: info?.submit == true ? { surface.send(row.id, 21, $0) } : nil,
                       changed: { surface.send(row.id, 2, $0) })
                #if os(macOS)
                .frame(minHeight: 21).padding(.horizontal, 8).padding(.vertical, 5)
                .background(Color(nsColor: .textBackgroundColor), in: RoundedRectangle(cornerRadius: 6))
                .overlay(RoundedRectangle(cornerRadius: 6).stroke(
                    focus == row.id ? Color.accentColor : Color.secondary.opacity(0.4),
                    lineWidth: focus == row.id ? 2 : 1))
                #else
                .frame(minHeight: 24).padding(12)
                .background(Color.secondary.opacity(0.09), in: RoundedRectangle(cornerRadius: 12))
                .overlay(RoundedRectangle(cornerRadius: 12).stroke(
                    focus == row.id ? Color.accentColor : Color.clear, lineWidth: 2))
                #endif
        case 4:
            Button(row.text) { surface.send(row.id, 1) }
                .frame(maxWidth: .infinity, minHeight: 44)
                .buttonStyle(.borderedProminent).controlSize(.large)
                .keyboardShortcut(.defaultAction)
                .modifier(FormAccessibility(info: info, text: row.text))
        case 5:
            Button(row.text) { surface.send(row.id, 1) }
                .frame(maxWidth: .infinity, minHeight: 36)
                .buttonStyle(.bordered).controlSize(.large)
                .modifier(FormAccessibility(info: info, text: row.text))
        case 6:
            ProgressView(value: min(100, max(0, Double(row.text) ?? 0)), total: 100)
                .controlSize(.large).padding(.bottom, 14)
                .modifier(FormAccessibility(info: info, text: "Progress", value: row.text + "%"))
        case 7:
            Text(row.text).font(.caption.weight(.bold)).tracking(2).foregroundStyle(.tint)
                .modifier(FormAccessibility(info: info, text: row.text))
        case 8...11:
            if let info {
                FormCollection(row: row, info: info) {
                    surface.send(row.id, 1, $0)
                    if row.role == 11 { compactColumn = .detail }
                }
            }
        case 12:
            if let info {
                FormTabs(row: row, info: info, select: { surface.send(row.id, 1, $0) },
                         close: { surface.send(row.id, 22, $0) },
                         move: { source, target in
                             guard source != target, let data = try? JSONEncoder().encode([source, target])
                             else { return false }
                             surface.send(row.id, 23, String(decoding: data, as: UTF8.self))
                             return true
                         }, detach: info.detach == true ? { surface.send(row.id, 26, $0); return true } : nil)
            }
        default:
            Text(row.text).fontWeight(.medium).draggable(row.text)
                .modifier(FormAccessibility(info: info, text: row.text))
        }
    }

    private var detail: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 14) {
                if let error = surface.error { Text(error).foregroundStyle(.red) }
                ForEach(visible.filter { $0.role != 11 }) { row in
                    control(row).accessibilityIdentifier("node-\(row.id)")
                }
            }.accessibilityElement(children: .contain)
                #if os(macOS)
                .frame(maxWidth: .infinity, alignment: .leading)
                .padding(.horizontal, 22).padding(.vertical, 18)
                #else
                .padding(28).frame(maxWidth: 510, alignment: .leading)
                .background(.background, in: RoundedRectangle(cornerRadius: 24))
                .shadow(color: .black.opacity(0.065), radius: 18, y: 8)
                .padding(20).frame(maxWidth: .infinity)
                #endif
        }
        #if os(macOS)
        .background(.background)
        #else
        .background(Color.indigo.opacity(0.055)).tint(.indigo)
        #endif
    }

    var body: some View {
        let actions = surface.scene?.commands ?? []
        let theme = surface.scene?.theme
        VStack(spacing: 0) {
            if !actions.isEmpty {
                HStack {
                    ForEach(actions.filter(\.toolbar)) { command in action(command) }
                    Spacer()
                    Button { surface.palette = true } label: {
                        Image(systemName: "magnifyingglass").frame(width: 26, height: 24)
                    }.accessibilityLabel("Show commands")
                    Menu {
                        ForEach(actions) { command in action(command) }
                    } label: { Image(systemName: "ellipsis.circle").accessibilityLabel("Actions") }
                    .fixedSize()
                }.padding(.horizontal, 18).padding(.vertical, 10).background(.bar)
                Divider()
            }
            if let sidebar = visible.first, sidebar.role == 11 {
                NavigationSplitView(preferredCompactColumn: $compactColumn) {
                    ScrollView { control(sidebar).padding() }
                        .navigationSplitViewColumnWidth(min: 170, ideal: 230)
                } detail: { detail }
            } else { detail }
        }
        .contextMenu {
            ForEach(actions.filter(\.context)) { command in action(command) }
        }
        .font(.system(size: CGFloat(surface.scene?.fontSize ?? 16)))
        .preferredColorScheme(theme == "dark" ? .dark : (theme == "light" ? .light : nil))
        .modifier(FormServices(surface: surface, focus: $focus))
        .onAppear {
            if focus == nil {
                focus = visible.first { row in
                    let info = surface.scene?.rows[String(row.id)]
                    return row.role == 3 && info?.autofocus == true && info?.enabled != false
                }?.id
            }
        }
        .onChange(of: surface.tree.revision) { _, _ in
            if let id = focus, !canFocus(id) { focus = nil }
        }
        .onChange(of: surface.palette) { _, shown in
            if shown { restoreFocus = focus }
        }
        .sheet(isPresented: $surface.palette, onDismiss: {
            if let id = restoreFocus, canFocus(id) { focus = id }
            restoreFocus = nil
            if let command = surface.pendingCommand {
                surface.pendingCommand = nil
                surface.send(-1, 5, command)
            }
        }) {
            CommandPicker(surface: surface)
        }
    }

    private func canFocus(_ id: Int64) -> Bool {
        visible.contains { $0.id == id && $0.role == 3 }
            && surface.scene?.rows[String(id)]?.enabled != false
    }
}

struct FormAccessibility: ViewModifier {
    let info: FormRowInfo?
    let text: String
    var value = ""

    func body(content: Content) -> some View {
        let label = info?.label ?? ""
        let spoken = info?.accessibilityValue ?? ""
        return content.accessibilityLabel(Text(label.isEmpty ? text : label))
            .accessibilityHint(Text(info?.hint ?? ""))
            .accessibilityValue(Text(spoken.isEmpty ? value : spoken))
    }
}

import SwiftUI
import UniformTypeIdentifiers

// Store only document ids and geometry. File contents and editor lifetimes
// belong to the application, independent of the pane displaying them.
struct DocumentPane: Codable, Equatable {
    var ids = [String]()
    var selected: String?

    mutating func remove(_ id: String) {
        guard let index = ids.firstIndex(of: id) else { return }
        ids.remove(at: index)
        if selected == id { selected = ids.isEmpty ? nil : ids[min(index, ids.count - 1)] }
    }

    mutating func restore(_ allowed: inout Set<String>) {
        ids = ids.filter { allowed.remove($0) != nil }
        if !ids.contains(where: { $0 == selected }) { selected = ids.first }
    }
}

struct DocumentLayout: Codable, Equatable {
    var first = DocumentPane()
    var second = DocumentPane()
    var secondaryActive = false
    var stacked = false
    var fraction = 0.5
    var selected: String? { secondaryActive ? second.selected : first.selected }
    var all: [String] { first.ids + second.ids }

    mutating func open(_ id: String) {
        if !all.contains(id) { first.ids.append(id) }
        select(id)
    }

    mutating func select(_ id: String) {
        if first.ids.contains(id) { first.selected = id; secondaryActive = false }
        if second.ids.contains(id) { second.selected = id; secondaryActive = true }
    }

    mutating func close(_ id: String) {
        first.remove(id)
        second.remove(id)
        normalize()
    }

    // One move publishes one value. A rejected drop never extracts a page.
    @discardableResult mutating func move(_ id: String, toSecond: Bool, onto target: String? = nil) -> Bool {
        let ids = toSecond ? second.ids : first.ids
        guard all.contains(id), id != target, target == nil || ids.contains(where: { $0 == target }),
              !(toSecond && first.ids == [id]) else { return false }
        let index = ids.firstIndex(where: { $0 == target }) ?? ids.count
        let wasSelected = selected == id
        let selectedInGroup = (toSecond ? second.selected : first.selected) == id
        let crosses = first.ids.contains(id) == toSecond
        first.remove(id)
        second.remove(id)
        if toSecond {
            second.ids.insert(id, at: min(index, second.ids.count))
        } else {
            first.ids.insert(id, at: min(index, first.ids.count))
        }
        if crosses || wasSelected { select(id) }
        else if selectedInGroup {
            if toSecond { second.selected = id } else { first.selected = id }
        }
        normalize()
        return true
    }

    mutating func merge() {
        let active = selected
        first.ids += second.ids
        second = DocumentPane()
        secondaryActive = false
        if let active { select(active) }
    }

    mutating func restore(available: [String]) {
        var allowed = Set(available)
        first.restore(&allowed)
        second.restore(&allowed)
        normalize()
    }

    private mutating func normalize() {
        if first.ids.isEmpty { first = second; second = DocumentPane() }
        if second.ids.isEmpty { secondaryActive = false }
        fraction = fraction.isFinite ? min(0.75, max(0.25, fraction)) : 0.5
    }
}

struct DocumentTab: Identifiable {
    let id, title: String
    var enabled = true
    var closable = true
}

#if os(macOS)
// AppKit buttons track the mouse until release. Give the title its own
// drag surface, leaving the close button and the keyboard path independent.
private final class TabDropView: NSView {
    static let targets = NSHashTable<TabDropView>.weakObjects()
    var scope = ""
    var accept: (String) -> Bool = { _ in false }
    override func hitTest(_ point: NSPoint) -> NSView? { nil }
    override func viewDidMoveToWindow() {
        if window != nil { Self.targets.add(self) }
        else { Self.targets.remove(self) }
    }
    func highlight(_ on: Bool) {
        wantsLayer = true
        layer?.cornerRadius = 8
        layer?.borderColor = NSColor.controlAccentColor.cgColor
        layer?.borderWidth = on ? 2 : 0
    }
}

private struct TabDestination: ViewModifier {
    let scope: String
    let accept: (String) -> Bool
    private struct Slot: NSViewRepresentable {
        let destination: TabDestination
        func makeNSView(context: Context) -> TabDropView { TabDropView() }
        func updateNSView(_ view: TabDropView, context: Context) {
            view.scope = destination.scope
            view.accept = context.environment.isEnabled ? destination.accept : { _ in false }
        }
    }
    func body(content: Content) -> some View { content.overlay(Slot(destination: self)) }
}

private final class TabTrackingView: NSView {
    var scope = "", id = ""
    var select: () -> Void = {}
    var detach: ((String) -> Bool)?
    var enabled = true
    private var start: CGPoint?
    private var dragging = false
    private var monitor: Any?
    private weak var destination: TabDropView?

    override func hitTest(_ point: NSPoint) -> NSView? {
        guard enabled, NSApp.currentEvent?.type == .leftMouseDown else { return nil }
        return super.hitTest(point)
    }

    override func mouseDown(with event: NSEvent) {
        finish()
        start = event.locationInWindow
        monitor = NSEvent.addLocalMonitorForEvents(matching: .keyDown) { [weak self] key in
            if key.keyCode == 53 { self?.finish(); return nil }
            return key
        }
    }

    private func finish() {
        if let monitor { NSEvent.removeMonitor(monitor) }
        monitor = nil
        start = nil
        dragging = false
        destination?.highlight(false)
        destination = nil
    }

    override func viewWillMove(toWindow next: NSWindow?) {
        if next == nil { finish() }
    }

    override func mouseDragged(with event: NSEvent) {
        guard let start, enabled, let window else { return }
        let point = event.locationInWindow
        if !dragging && hypot(point.x - start.x, point.y - start.y) < 4 { return }
        dragging = true
        let target = TabDropView.targets.allObjects.first {
            $0.scope == scope && $0.window === window && !$0.isHiddenOrHasHiddenAncestor &&
                $0.visibleRect.contains($0.convert(point, from: nil))
        }
        if target !== destination {
            destination?.highlight(false)
            destination = target
            target?.highlight(true)
        }
    }

    override func mouseUp(with event: NSEvent) {
        guard start != nil, enabled, let window else { finish(); return }
        let target = destination
        let moved = dragging
        finish()
        if !moved { select() }
        else if let target, target.window === window,
                target.visibleRect.contains(target.convert(event.locationInWindow, from: nil)) {
            _ = target.accept(id)
        } else if !window.frame.contains(window.convertPoint(toScreen: event.locationInWindow)) {
            _ = detach?(id)
        }
    }
}

private struct TabMouse: NSViewRepresentable {
    let scope, id: String
    let select: (String) -> Void
    let detach: ((String) -> Bool)?
    func makeNSView(context: Context) -> TabTrackingView { TabTrackingView() }
    func updateNSView(_ view: TabTrackingView, context: Context) {
        view.scope = scope
        view.id = id
        view.select = { select(id) }
        view.enabled = context.environment.isEnabled
        view.detach = detach
    }
}
#else
private struct TabTransfer: Codable, Transferable {
    let scope, id: String
    static var transferRepresentation: some TransferRepresentation {
        CodableRepresentation(contentType: UTType(exportedAs: "org.allstoalls.pcc.document-tab", conformingTo: .data))
            .visibility(.ownProcess)
    }
}

private struct TabDestination: ViewModifier {
    let scope: String
    let accept: (String) -> Bool
    @State private var targeted = false

    func body(content: Content) -> some View {
        content.overlay {
            if targeted {
                RoundedRectangle(cornerRadius: 8).stroke(Color.accentColor, lineWidth: 2)
                    .allowsHitTesting(false).accessibilityHidden(true)
            }
        }
        .dropDestination(for: TabTransfer.self) { items, _ in
            guard items.count == 1, let item = items.first, item.scope == scope else { return false }
            return accept(item.id)
        } isTargeted: { targeted = $0 }
    }
}

#endif

struct DocumentStrip: View {
    let scope, key: String
    let items: [DocumentTab]
    let selection: String?
    let select, close: (String) -> Void
    let move: (String, String) -> Bool
    var split: ((String) -> Bool)?
    var detach: ((String) -> Bool)?
    var dock = false
    @Environment(\.layoutDirection) private var direction
    @FocusState private var focused: String?
    #if os(macOS)
    private let height: CGFloat = 29
    private let closeWidth: CGFloat = 25
    private let radius: CGFloat = 5
    #else
    private let height: CGFloat = 44
    private let closeWidth: CGFloat = 44
    private let radius: CGFloat = 8
    #endif

    private func navigate(_ key: KeyEquivalent) -> KeyPress.Result {
        let available = items.filter(\.enabled).map(\.id)
        guard let index = available.firstIndex(where: { $0 == selection }) else { return .ignored }
        let next: Int
        switch key {
        case .home: next = 0
        case .end: next = available.count - 1
        default:
            let forward = (key == .rightArrow) == (direction == .leftToRight)
            next = (index + (forward ? 1 : -1) + available.count) % available.count
        }
        focused = available[next]
        select(available[next])
        return .handled
    }

    @ViewBuilder private func actions(_ item: DocumentTab) -> some View {
        if let index = items.firstIndex(where: { $0.id == item.id }) {
            if index > 0 {
                Button("Move left") { _ = move(item.id, items[index - 1].id) }
            }
            if index + 1 < items.count {
                Button("Move right") { _ = move(item.id, items[index + 1].id) }
            }
        }
        if let split { Button(dock ? "Dock in first pane" : "Move to split") { _ = split(item.id) } }
        if item.closable, let detach { Button("Move to new window") { _ = detach(item.id) } }
        if item.closable { Button("Close tab") { close(item.id) } }
    }

    private func tab(_ item: DocumentTab) -> some View {
        let active = selection == item.id
        return HStack(spacing: 0) {
            Button { select(item.id) } label: {
                Text(item.title).fontWeight(active ? .semibold : .regular).lineLimit(1)
                    .truncationMode(.middle).frame(maxWidth: 210)
                    .padding(.leading, 10).padding(.trailing, item.closable ? 3 : 10)
                    .frame(minHeight: height).contentShape(Rectangle())
            }
            .focused($focused, equals: item.id)
            .accessibilityAddTraits(active ? .isSelected : [])
            .accessibilityIdentifier(key + ".tab." + item.id)
            #if os(macOS)
            .overlay(TabMouse(scope: scope, id: item.id, select: select, detach: item.closable ? detach : nil))
            #endif
            if item.closable {
                Button { close(item.id) } label: {
                    Image(systemName: "xmark").font(.caption.bold())
                        .frame(width: closeWidth, height: height).contentShape(Rectangle())
                }
                .accessibilityLabel(Text("Close " + item.title))
                .accessibilityIdentifier(key + ".close." + item.id)
            }
        }
        .buttonStyle(.plain)
        .foregroundStyle(active ? Color.primary : Color.secondary)
        .background(active ? Color.accentColor.opacity(0.09) : .clear,
                    in: RoundedRectangle(cornerRadius: radius))
        .overlay(alignment: .bottom) {
            if active { Capsule().fill(.tint).frame(height: 2).padding(.horizontal, 5) }
        }
        .contextMenu { actions(item) }
        #if os(iOS)
        .draggable(TabTransfer(scope: scope, id: item.id)) { Text(item.title).padding(8) }
        #endif
        .modifier(TabDestination(scope: scope) { item.enabled && move($0, item.id) })
        .disabled(!item.enabled)
        .id(item.id)
    }

    private func destination(_ symbol: String, _ title: String,
                             action: @escaping (String) -> Bool) -> some View {
        Button { if let selection { _ = action(selection) } } label: {
            Image(systemName: symbol).frame(width: height, height: height).contentShape(Rectangle())
        }.buttonStyle(.plain).help(title).accessibilityLabel(title)
            .modifier(TabDestination(scope: scope, accept: action))
    }

    var body: some View {
        HStack(spacing: 2) {
            ScrollViewReader { proxy in
                ScrollView(.horizontal, showsIndicators: true) {
                    HStack(spacing: 3) { ForEach(items) { tab($0) } }.padding(.vertical, 3)
                }
                .onChange(of: selection, initial: true) { _, key in
                    if let key { proxy.scrollTo(key) }
                }
                .onKeyPress(keys: [.leftArrow, .rightArrow, .home, .end]) { event in
                    guard event.modifiers.intersection([.command, .option, .control, .shift]).isEmpty
                    else { return .ignored }
                    return navigate(event.key)
                }
            }
            if let split {
                destination(dock ? "arrow.left.to.line" : "rectangle.split.2x1",
                            dock ? "Dock in first pane" : "Move to split", action: split)
            }
            if let detach, items.contains(where: { $0.id == selection && $0.closable }) {
                destination("macwindow.badge.plus", "Move to new window", action: detach)
            }
        }.accessibilityElement(children: .contain)
    }
}

// A compact host can show one selected page without mutating the saved split.
struct DocumentSplit<First: View, Second: View>: View {
    let stacked: Bool
    @Binding var fraction: Double
    @ViewBuilder let first: () -> First
    @ViewBuilder let second: () -> Second
    @State private var start: Double?

    private func divider(_ length: CGFloat) -> some View {
        Rectangle().fill(Color.secondary.opacity(0.14))
            .frame(width: stacked ? nil : 10, height: stacked ? 10 : nil)
            .overlay(Capsule().fill(.secondary).frame(width: stacked ? 30 : 3, height: stacked ? 3 : 30))
            .contentShape(Rectangle())
            .gesture(DragGesture(minimumDistance: 1, coordinateSpace: .global).onChanged { value in
                if start == nil { start = fraction }
                let distance = stacked ? value.translation.height : value.translation.width
                fraction = min(0.75, max(0.25, (start ?? fraction) + distance / max(1, length)))
            }.onEnded { _ in start = nil })
            .accessibilityElement()
            .accessibilityLabel("Split position")
            .accessibilityValue(Text("\(Int(fraction * 100)) percent"))
            .accessibilityAdjustableAction { direction in
                fraction = min(0.75, max(0.25, fraction + (direction == .increment ? 0.05 : -0.05)))
            }
    }

    var body: some View {
        GeometryReader { bounds in
            let length = max(0, (stacked ? bounds.size.height : bounds.size.width) - 10)
            if stacked {
                VStack(spacing: 0) {
                    first().frame(height: length * fraction).clipped()
                    divider(length)
                    second().frame(height: length * (1 - fraction)).clipped()
                }
            } else {
                HStack(spacing: 0) {
                    first().frame(width: length * fraction).clipped()
                    divider(length)
                    second().frame(width: length * (1 - fraction)).clipped()
                }
            }
        }
    }
}

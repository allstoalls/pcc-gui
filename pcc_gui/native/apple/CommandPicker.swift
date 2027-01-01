import SwiftUI

struct Palette {
    var query = ""
    var selected: String?

    func results(_ commands: [AppAction]) -> [AppAction] {
        let terms = query.split(whereSeparator: \.isWhitespace).map(String.init)
        if terms.isEmpty { return commands }
        return commands.filter { action in
            let words = ([action.title, action.menu, action.shortcut] + (action.keywords ?? []))
                .joined(separator: " ")
            return terms.allSatisfy { words.localizedCaseInsensitiveContains($0) }
        }
    }

    func current(_ actions: [AppAction]) -> String? {
        let enabled = actions.filter(\.enabled)
        return enabled.first { $0.id == selected }?.id ?? enabled.first?.id
    }

    mutating func move(_ direction: Int, _ actions: [AppAction]) {
        let ids = actions.filter(\.enabled).map(\.id)
        guard let id = current(actions), let index = ids.firstIndex(of: id) else {
            selected = nil
            return
        }
        selected = ids[(index + direction + ids.count) % ids.count]
    }

    mutating func clear() -> Bool {
        guard !query.isEmpty else { return false }
        query = ""
        selected = nil
        return true
    }
}

struct CommandPicker: View {
    @ObservedObject var surface: FormSurface
    @State private var palette = Palette()
    #if os(macOS)
    @State private var keyboardPointer = NSEvent.mouseLocation
    #endif
    @FocusState private var searching: Bool

    private func move(_ direction: Int, _ actions: [AppAction]) {
        #if os(macOS)
        keyboardPointer = NSEvent.mouseLocation
        #endif
        palette.move(direction, actions)
    }

    private func choose(_ id: String?) {
        guard let id, surface.scene?.commands.contains(where: { $0.id == id && $0.enabled }) == true else { return }
        surface.pendingCommand = id
        surface.palette = false
    }

    var body: some View {
        let actions = palette.results(surface.scene?.commands ?? [])
        let selected = palette.current(actions)
        VStack(spacing: 0) {
            HStack {
                Image(systemName: "magnifyingglass").foregroundStyle(.secondary)
                TextField("Search commands", text: $palette.query)
                    .textFieldStyle(.plain).focused($searching)
                    .accessibilityLabel("Search commands")
                    .accessibilityHint(actions.first(where: { $0.id == selected })?.title ?? "No selection")
                    .onChange(of: palette.query) { _, _ in palette.selected = nil }
                    .onSubmit { choose(selected) }
                Button("Cancel") { surface.palette = false }
            }.padding(16)
            Divider()
            if actions.isEmpty {
                ContentUnavailableView.search(text: palette.query)
            } else {
                ScrollViewReader { proxy in
                    ScrollView {
                        LazyVStack(spacing: 3) {
                            ForEach(actions) { command in
                                Button { choose(command.id) } label: {
                                    HStack(spacing: 10) {
                                        Text(command.title)
                                        Spacer()
                                        Text(command.menu).font(.caption).foregroundStyle(.secondary)
                                        if !command.shortcut.isEmpty {
                                            Text(command.shortcut).font(.caption.monospaced())
                                        }
                                    }.padding(11).contentShape(Rectangle())
                                }
                                .buttonStyle(.plain).disabled(!command.enabled)
                                .opacity(command.enabled ? 1 : 0.48)
                                .background(selected == command.id ? Color.accentColor.opacity(0.16) : .clear,
                                            in: RoundedRectangle(cornerRadius: 8))
                                .accessibilityAddTraits(selected == command.id ? .isSelected : [])
                                .onContinuousHover { phase in
                                    guard case .active = phase, command.enabled else { return }
                                    #if os(macOS)
                                    // A keyboard scroll may put a new row under a stationary pointer.
                                    guard keyboardPointer != NSEvent.mouseLocation else { return }
                                    #endif
                                    palette.selected = command.id
                                }
                            }
                        }.padding(8)
                    }.onChange(of: selected) { _, next in
                        if let next { proxy.scrollTo(next) }
                    }
                }
            }
        }
        #if os(macOS)
        .frame(width: 490, height: 375)
        #else
        .presentationDetents([.medium, .large])
        #endif
        .onKeyPress(.downArrow) { move(1, actions); return .handled }
        .onKeyPress(.upArrow) { move(-1, actions); return .handled }
        .onKeyPress(.escape) {
            if !palette.clear() { surface.palette = false }
            return .handled
        }
        .onAppear { searching = true }
    }
}

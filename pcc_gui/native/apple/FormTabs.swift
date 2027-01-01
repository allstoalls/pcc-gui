import SwiftUI

// The session owns selection. Keep close buttons separate so closing a
// background tab does not implicitly activate it.
struct FormTabs: View {
    let row: MountRow
    let info: FormRowInfo
    let select, close: (String) -> Void
    @Environment(\.layoutDirection) private var direction
    @FocusState private var focused: String?

    private func move(_ key: KeyEquivalent) -> KeyPress.Result {
        let available = info.items.filter { $0.enabled == true }.map(\.id)
        guard let index = available.firstIndex(where: { $0 == info.selection }) else { return .ignored }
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

    private func tab(_ item: FormItem) -> some View {
        let active = info.selection == item.id
        let title = item.cells[0]
        return HStack(spacing: 0) {
            Button {
                select(item.id)
            } label: {
                Text(title).fontWeight(active ? .semibold : .regular).lineLimit(1)
                    .padding(.horizontal, 12).frame(minHeight: 44)
                    .contentShape(Rectangle())
            }
            .focused($focused, equals: item.id)
            .accessibilityAddTraits(active ? .isSelected : [])
            .accessibilityIdentifier(info.key + ".tab." + item.id)
            if item.closable == true {
                Button {
                    close(item.id)
                } label: {
                    Image(systemName: "xmark").font(.caption.bold())
                        .frame(minWidth: 44, minHeight: 44).contentShape(Rectangle())
                }
                .accessibilityLabel(Text("Close " + title))
                .accessibilityIdentifier(info.key + ".close." + item.id)
            }
        }
        .buttonStyle(.plain)
        .foregroundStyle(active ? Color.accentColor : Color.primary)
        .background(active ? Color.accentColor.opacity(0.12) : Color.secondary.opacity(0.07),
                    in: RoundedRectangle(cornerRadius: 8))
        .overlay(alignment: .bottom) {
            if active { Capsule().fill(.tint).frame(height: 3).padding(.horizontal, 6) }
        }
        .disabled(item.enabled != true)
        .id(item.id)
    }

    var body: some View {
        ScrollViewReader { proxy in
            ScrollView(.horizontal, showsIndicators: true) {
                HStack(spacing: 6) {
                    ForEach(info.items) { tab($0) }
                }.padding(.vertical, 5)
            }
            .onChange(of: info.selection, initial: true) { _, key in
                if let key { proxy.scrollTo(key) }
            }
            .onKeyPress(keys: [.leftArrow, .rightArrow, .home, .end]) { event in
                guard event.modifiers.intersection([.command, .option, .control, .shift]).isEmpty
                else { return .ignored }
                return move(event.key)
            }
        }
        .accessibilityElement(children: .contain)
        .modifier(FormAccessibility(info: info, text: row.text))
    }
}

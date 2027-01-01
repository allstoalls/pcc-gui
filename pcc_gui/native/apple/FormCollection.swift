import SwiftUI

struct FormCollection: View {
    let row: MountRow
    let info: FormRowInfo
    let select: (String) -> Void
    @State private var collapsed = Set<String>()
    @State private var selection: String?

    private var visible: [FormItem] {
        var result = [FormItem]()
        var hidden: Int?
        for item in info.items {
            if let level = hidden, item.depth > level { continue }
            hidden = collapsed.contains(item.id) ? item.depth : nil
            result.append(item)
        }
        return result
    }

    private func choose(_ item: FormItem) {
        selection = item.id
        select(item.id)
    }

    @ViewBuilder private func line(_ item: FormItem, branch: Bool) -> some View {
        HStack(spacing: 6) {
            if branch {
                Button {
                    if !collapsed.insert(item.id).inserted { collapsed.remove(item.id) }
                } label: {
                    Image(systemName: collapsed.contains(item.id) ? "chevron.right" : "chevron.down")
                        .frame(width: 22, height: 24)
                }.buttonStyle(.plain)
                    .accessibilityLabel(collapsed.contains(item.id) ? "Expand" : "Collapse")
            }
            Button { choose(item) } label: {
                HStack {
                    if row.role == 11 { Image(systemName: "doc.text").foregroundStyle(.tint) }
                    Text(item.cells[0]).lineLimit(2)
                    Spacer(minLength: 0)
                }.contentShape(Rectangle())
            }.buttonStyle(.plain)
        }.padding(.leading, CGFloat(item.depth) * 14).padding(10)
            .background((info.selection ?? selection) == item.id ? Color.accentColor.opacity(0.14) : .clear,
                        in: RoundedRectangle(cornerRadius: 8))
            .accessibilityAddTraits((info.selection ?? selection) == item.id ? .isSelected : [])
            .draggable(item.cells[0])
    }

    var body: some View {
        let parents = Set(zip(info.items, info.items.dropFirst()).compactMap {
            $0.1.depth > $0.0.depth ? $0.0.id : nil
        })
        VStack(alignment: .leading, spacing: 5) {
            Text(row.text).font(.headline).accessibilityAddTraits(.isHeader)
                .modifier(FormAccessibility(info: info, text: row.text))
            if row.role == 10 {
                ScrollView(.horizontal) {
                    Grid(alignment: .leading, horizontalSpacing: 22, verticalSpacing: 12) {
                        GridRow {
                            ForEach(info.columns.indices, id: \.self) { Text(info.columns[$0]).font(.headline) }
                        }
                        ForEach(info.items) { item in
                            GridRow {
                                ForEach(item.cells.indices, id: \.self) { index in
                                    Button(item.cells[index]) { choose(item) }.buttonStyle(.plain)
                                        .accessibilityLabel(info.columns[index] + ", " + item.cells[index])
                                }
                            }.foregroundStyle((info.selection ?? selection) == item.id ? Color.accentColor : .primary)
                        }
                    }
                }
            } else {
                ForEach(visible) { item in line(item, branch: parents.contains(item.id)) }
            }
        }.frame(maxWidth: .infinity, alignment: .leading)
    }
}

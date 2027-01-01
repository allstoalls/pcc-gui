import SwiftUI

struct FormTabs: View {
    let row: MountRow
    let info: FormRowInfo
    let select, close: (String) -> Void
    let move: (String, String) -> Bool
    let detach: ((String) -> Bool)?
    @State private var scope = UUID().uuidString

    var body: some View {
        DocumentStrip(scope: scope, key: info.key, items: info.items.map {
            DocumentTab(id: $0.id, title: $0.cells[0], enabled: $0.enabled == true, closable: $0.closable == true)
        }, selection: info.selection, select: select, close: close, move: move, detach: detach)
        .modifier(FormAccessibility(info: info, text: row.text))
    }
}

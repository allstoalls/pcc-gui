import SwiftUI
import UniformTypeIdentifiers

// File events carry local names and URL metadata. Hovering never opens a
// document. The source keeps ownership of the dropped items.
struct FormFileBatch: Encodable {
    struct Entry: Encodable {
        let uri, name, mime: String
    }

    let files: [Entry]
    let x, y: Double
    let modifiers: [String]

    static func encode(_ urls: [URL], point: CGPoint, modifiers: [String]) -> String? {
        guard (1...128).contains(urls.count), point.x.isFinite, point.y.isFinite else { return nil }
        var files = [Entry]()
        for url in urls {
            guard url.isFileURL, url.baseURL == nil, url.user == nil, url.password == nil,
                  url.port == nil, url.query == nil, url.fragment == nil,
                  (url.host ?? "").isEmpty || url.host?.lowercased() == "localhost",
                  url.path.hasPrefix("/"), !url.path.hasPrefix("//"), !url.path.contains("\0"),
                  url.path.utf8.count <= 16384 else { return nil }
            let file = URL(fileURLWithPath: url.path, isDirectory: url.hasDirectoryPath).standardizedFileURL
            guard !file.lastPathComponent.isEmpty, file.lastPathComponent != "/" else { return nil }
            let type = file.hasDirectoryPath ? "inode/directory"
                : (UTType(filenameExtension: file.pathExtension)?.preferredMIMEType ?? "")
            files.append(Entry(uri: file.absoluteString, name: file.lastPathComponent, mime: type))
        }
        let batch = FormFileBatch(files: files, x: point.x, y: point.y, modifiers: modifiers)
        guard let data = try? JSONEncoder().encode(batch), data.count <= 1048576 else { return nil }
        return String(decoding: data, as: UTF8.self)
    }

    @MainActor static func modifierKeys() -> [String] {
        var keys = [String]()
        #if os(macOS)
        let flags = NSEvent.modifierFlags
        if flags.contains(.command) { keys.append("cmd") }
        if flags.contains(.control) { keys.append("ctrl") }
        if flags.contains(.option) { keys.append("alt") }
        if flags.contains(.shift) { keys.append("shift") }
        #endif
        return keys
    }
}

extension FormSurface {
    func acceptsFiles(_ node: Int64) -> Bool {
        if node == -1 { return scene?.files == true }
        guard let info = scene?.rows[String(node)] else { return false }
        return info.files == true && info.enabled != false
    }

    func receiveFiles(_ providers: [NSItemProvider], at point: CGPoint, node: Int64) -> Bool {
        guard acceptsFiles(node), (1...128).contains(providers.count),
              providers.allSatisfy({ $0.hasItemConformingToTypeIdentifier(UTType.fileURL.identifier) })
        else { return false }
        let modifiers = FormFileBatch.modifierKeys()
        let ticket = beginDrop()
        // Load in input order and publish once. The release position and
        // key state belong to the drag, not to the asynchronous callbacks.
        @MainActor func load(_ surface: FormSurface?, _ index: Int, _ urls: [URL]) {
            guard let surface, surface.ownsDrop(ticket), surface.acceptsFiles(node) else { return }
            if index == providers.count {
                if let payload = FormFileBatch.encode(urls, point: point, modifiers: modifiers) {
                    surface.send(node, 17, payload)
                }
                return
            }
            let progress = providers[index].loadDataRepresentation(forTypeIdentifier: UTType.fileURL.identifier) {
                [weak surface] data, error in
                guard error == nil, let data, data.count <= 65536,
                      let url = URL(dataRepresentation: data, relativeTo: nil), url.isFileURL else { return }
                DispatchQueue.main.async { [weak surface] in load(surface, index + 1, urls + [url]) }
            }
            surface.trackDrop(progress, ticket)
        }
        load(self, 0, [])
        return true
    }

    func receiveText(_ provider: NSItemProvider) -> Bool {
        guard scene?.drop == true,
              !provider.hasItemConformingToTypeIdentifier(UTType.fileURL.identifier),
              provider.canLoadObject(ofClass: NSString.self) else { return false }
        let ticket = beginDrop()
        let progress = provider.loadObject(ofClass: NSString.self) { [weak self] object, error in
            guard error == nil, let value = object as? String, value.utf8.count <= 1048576 else { return }
            DispatchQueue.main.async { [weak self] in
                guard let self, self.ownsDrop(ticket), self.scene?.drop == true else { return }
                self.send(-1, 11, value)
            }
        }
        trackDrop(progress, ticket)
        return true
    }
}

@MainActor
private struct FormDrop: DropDelegate {
    let surface: FormSurface
    let node: Int64
    @Binding var hovering: Bool

    func validateDrop(info: DropInfo) -> Bool {
        if info.hasItemsConforming(to: [.fileURL]) { return surface.acceptsFiles(node) }
        return node == -1 && surface.scene?.drop == true && info.hasItemsConforming(to: [.plainText])
    }

    private func highlight(_ active: Bool) {
        guard active != hovering else { return }
        hovering = active
        if surface.scene?.dragEvents == true {
            surface.send(node, 18, active ? "enter" : "leave")
        }
    }

    func dropEntered(info: DropInfo) {
        if info.hasItemsConforming(to: [.fileURL]) && surface.acceptsFiles(node) { highlight(true) }
    }
    func dropExited(info: DropInfo) { highlight(false) }
    func dropUpdated(info: DropInfo) -> DropProposal? {
        DropProposal(operation: validateDrop(info: info) ? .copy : .forbidden)
    }

    func performDrop(info: DropInfo) -> Bool {
        defer { highlight(false) }
        guard validateDrop(info: info) else { return false }
        let files = info.itemProviders(for: [.fileURL])
        if !files.isEmpty { return surface.receiveFiles(files, at: info.location, node: node) }
        guard let text = info.itemProviders(for: [.plainText]).first else { return false }
        return surface.receiveText(text)
    }
}

struct FormDropTarget: ViewModifier {
    @ObservedObject var surface: FormSurface
    let node: Int64
    @State private var hovering = false

    func body(content: Content) -> some View {
        let files = surface.acceptsFiles(node)
        let text = node == -1 && surface.scene?.drop == true
        if files || text {
            content.overlay {
                if hovering && files {
                    RoundedRectangle(cornerRadius: 10).stroke(Color.accentColor, lineWidth: 2)
                        .padding(2).allowsHitTesting(false).accessibilityHidden(true)
                }
            }.onDrop(of: files ? (text ? [UTType.fileURL, .plainText] : [.fileURL]) : [.plainText],
                     delegate: FormDrop(surface: surface, node: node, hovering: $hovering))
        } else { content }
    }
}

import SwiftUI
import UniformTypeIdentifiers

struct FormItem: Decodable, Identifiable {
    let id: String
    let depth: Int
    let cells: [String]
    let enabled, closable: Bool?
}

struct FormRowInfo: Decodable {
    let key, label: String
    let hint, accessibilityValue: String?
    let enabled, autofocus, submit, files, detach: Bool?
    let selection: String?
    let columns: [String]
    let items: [FormItem]
}

struct FormRequest: Decodable, Identifiable {
    let id: Int64
    let op, text: String
    let delay: Int
}

struct FormScene: Decodable {
    let title, identifier, theme: String
    let width, height, fontSize: Int
    let commands: [AppAction]
    let rows: [String: FormRowInfo]
    let requests: [FormRequest]
    let working, drop: Bool
    let files, dragEvents, quitRequest, openURL: Bool?

    func validate(_ tree: MountedSurface) throws {
        let controls = tree.ordered.filter { $0.kind == 2 }
        guard (320...8192).contains(width), (300...8192).contains(height),
              (10...48).contains(fontSize), ["dark", "light", "system"].contains(theme),
              Set(commands.map(\.id)).count == commands.count,
              Set(requests.map(\.id)).count == requests.count,
              controls.count == rows.count, Set(rows.values.map(\.key)).count == rows.count
        else { throw MountError.malformed }
        for request in requests {
            guard request.id > 0, (0...86400000).contains(request.delay),
                  ["focus", "copy", "paste", "confirm", "open", "save", "timer",
                   "openWindow", "openPanel", "openDocument", "closeWindow", "announce", "quit"].contains(request.op)
            else { throw MountError.malformed }
        }
        guard rows.values.filter({ $0.autofocus == true }).count <= 1 else { throw MountError.malformed }
        for row in controls {
            guard let info = rows[String(row.id)], !info.key.isEmpty, (1...12).contains(row.role),
                  row.role == 3 || (info.autofocus != true && info.submit != true),
                  (row.role == 10) == !info.columns.isEmpty,
                  row.role != 11 || row.id == controls.first?.id,
                  row.role >= 8 || info.items.isEmpty else { throw MountError.malformed }
            var seen = Set<String>()
            var previous = -1
            for item in info.items {
                guard !item.id.isEmpty, seen.insert(item.id).inserted,
                      item.cells.count == max(1, info.columns.count),
                      item.depth >= 0, item.depth <= min(previous + 1, 32),
                      row.role == 9 || item.depth == 0 else { throw MountError.malformed }
                previous = item.depth
            }
            if let selection = info.selection, !seen.contains(selection) { throw MountError.malformed }
            if row.role == 12 {
                guard info.items.allSatisfy({ $0.enabled != nil && $0.closable != nil && !$0.cells[0].isEmpty })
                else { throw MountError.malformed }
                let enabled = info.items.filter { $0.enabled == true }
                if enabled.isEmpty ? info.selection != nil : !enabled.contains(where: { $0.id == info.selection }) {
                    throw MountError.malformed
                }
            }
        }
    }
}

extension MountRow {
    var role: Int64 { (events >> 8) & 255 }
}

private struct TextFile: FileDocument {
    static var readableContentTypes: [UTType] { [.plainText] }
    var text: String
    init(_ text: String) { self.text = text }
    init(configuration: ReadConfiguration) throws {
        guard let contents = configuration.file.regularFileContents,
              let value = String(data: contents, encoding: .utf8) else { throw CocoaError(.fileReadCorruptFile) }
        text = value
    }
    func fileWrapper(configuration: WriteConfiguration) throws -> FileWrapper {
        FileWrapper(regularFileWithContents: Data(text.utf8))
    }
}

struct FormServices: ViewModifier {
    @ObservedObject var surface: FormSurface
    @Binding var focus: Int64?
    @State private var open = false
    @State private var save = false
    @State private var confirm = false
    @State private var warning: String?
    private var request: FormRequest? { surface.scene?.requests.first { $0.op != "timer" } }

    private func finish(_ id: Int64, _ value: String?) {
        guard surface.scene?.requests.contains(where: { $0.id == id }) == true else { return }
        surface.send(id, value == nil ? 8 : 7, value ?? "")
    }

    private func begin(_ item: FormRequest) {
        switch item.op {
        case "openWindow", "openPanel", "openDocument", "closeWindow", "quit":
            finish(item.id, surface.windowAction(item.op, item.text) ? item.text : nil)
        case "announce":
            AccessibilityNotification.Announcement(item.text).post()
            finish(item.id, "")
        case "open": open = true
        case "save": save = true
        case "confirm": confirm = true
        case "focus":
            focus = surface.tree.ordered.first {
                $0.role == 3 && surface.scene?.rows[String($0.id)]?.key == item.text
                    && surface.scene?.rows[String($0.id)]?.enabled != false
            }?.id
            finish(item.id, focus == nil ? nil : "")
        case "copy":
            #if os(macOS)
            NSPasteboard.general.clearContents()
            let ok = NSPasteboard.general.setString(item.text, forType: .string)
            finish(item.id, ok ? "" : nil)
            #else
            UIPasteboard.general.string = item.text
            finish(item.id, "")
            #endif
        case "paste":
            #if os(macOS)
            let value = NSPasteboard.general.string(forType: .string)
            #else
            let value = UIPasteboard.general.string
            #endif
            finish(item.id, value.flatMap { $0.utf8.count <= 1048576 ? $0 : nil })
        default: break
        }
    }

    private func imported(_ result: Result<URL, Error>, _ id: Int64) {
        guard case let .success(url) = result else { finish(id, nil); return }
        Task {
            do {
                let text = try await Task.detached {
                    let access = url.startAccessingSecurityScopedResource()
                    defer { if access { url.stopAccessingSecurityScopedResource() } }
                    let handle = try FileHandle(forReadingFrom: url)
                    defer { try? handle.close() }
                    let data = try handle.read(upToCount: 1048577) ?? Data()
                    guard data.count <= 1048576, let text = String(data: data, encoding: .utf8)
                    else { throw CocoaError(.fileReadCorruptFile) }
                    return text
                }.value
                finish(id, text)
            } catch {
                warning = "Choose a UTF-8 file up to 1 MiB."
                finish(id, nil)
            }
        }
    }

    func body(content: Content) -> some View {
        let item = request
        let timers = surface.scene?.requests.filter { $0.op == "timer" } ?? []
        let working = surface.scene?.working == true
        return content
            .background {
                ForEach(timers) { timer in
                    Color.clear.task {
                        do { try await Task.sleep(for: .milliseconds(timer.delay)) } catch { return }
                        finish(timer.id, "")
                    }
                }
            }
            .task(id: working) {
                while working && !Task.isCancelled {
                    do { try await Task.sleep(for: .milliseconds(40)) } catch { return }
                    guard surface.scene?.working == true else { return }
                    surface.send(-1, 10)
                }
            }
            .task(id: item?.id) {
                await Task.yield()
                if !Task.isCancelled, let item, item.id == request?.id { begin(item) }
            }
            .fileImporter(isPresented: $open, allowedContentTypes: [.plainText, .sourceCode],
                          allowsMultipleSelection: false) { result in
                guard let item else { return }
                imported(result.flatMap { urls in
                    guard let url = urls.first else { return .failure(CocoaError(.userCancelled)) }
                    return .success(url)
                }, item.id)
            } onCancellation: {
                if let item { finish(item.id, nil) }
            }
            .fileExporter(isPresented: $save, document: TextFile(item?.text ?? ""),
                          contentTypes: [.plainText], defaultFilename: "Document.txt") { result in
                if let item { finish(item.id, try? result.get().lastPathComponent) }
            } onCancellation: {
                if let item { finish(item.id, nil) }
            }
            .alert(item?.text ?? "", isPresented: $confirm) {
                Button("Continue") { if let item { finish(item.id, "yes") } }
                Button("Cancel", role: .cancel) { if let item { finish(item.id, nil) } }
            }
            .alert(warning ?? "", isPresented: Binding(get: { warning != nil }, set: { _ in warning = nil })) {}
            .modifier(FormDropTarget(surface: surface, node: -1))
    }
}

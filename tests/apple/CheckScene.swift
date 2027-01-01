import Foundation
import UniformTypeIdentifiers

// Replace FormWindow.swift in the test bundle. The engine is the same
// compiled Reading Room used in the interactive app.
@MainActor
@_cdecl("pcc_surface_present_v3")
public func checkReadingRoom(_ config: UnsafeRawPointer) -> Int32 {
    let handle = config.load(as: Int64.self)
    let callback = config.load(fromByteOffset: 8, as: FormDispatch.self)
    let app = FormSurface(handle: handle, dispatch: callback, application: true)
    app.send(-1, 0)
    func node(_ key: String) -> Int64? {
        app.tree.ordered.first { app.scene?.rows[String($0.id)]?.key == key }?.id
    }
    guard let field = node("title"), let heading = node("current"),
          let target = node("status"), let button = node("add"),
          app.scene?.rows[String(button)]?.enabled == false else { return 10 }
    app.send(button, 1)
    guard app.error == nil && app.tree.revision == 1 else { return 11 }
    app.send(field, 2, "海")
    guard app.scene?.rows[String(button)]?.enabled == true else { return 12 }
    app.send(field, 21, "海")
    guard app.tree.rows[heading]?.text == "海", app.tree.rows[field]?.text == "",
          app.scene?.requests.first?.op == "announce" else { return 13 }
    let urls = [URL(fileURLWithPath: "/tmp/book one.txt", isDirectory: false),
                URL(fileURLWithPath: "/tmp/本.txt", isDirectory: false)]
    let origin = CGPoint(x: 3.5, y: 9)
    guard FormFileBatch.encode([URL(string: "file://host/test")!], point: origin, modifiers: []) == nil,
          FormFileBatch.encode([URL(string: "https://example.org")!], point: origin, modifiers: []) == nil,
          FormFileBatch.encode(Array(repeating: urls[0], count: 129), point: origin, modifiers: []) == nil
    else { return 14 }
    let items = urls.map { url in
        let provider = NSItemProvider()
        provider.registerDataRepresentation(forTypeIdentifier: UTType.fileURL.identifier,
                                            visibility: .all) { complete in
            complete(url.dataRepresentation, nil)
            return nil
        }
        return provider
    }
    guard app.acceptsFiles(-1), !app.receiveFiles(items, at: origin, node: field),
          app.receiveFiles(items, at: origin, node: target) else { return 15 }
    app.changedScene = { _ in CFRunLoopStop(CFRunLoopGetMain()) }
    CFRunLoopRunInMode(.defaultMode, 3, false)
    guard app.error == nil, app.tree.rows[heading]?.text == "本.txt",
          app.tree.rows[target]?.text == "Added 2 file names" else { return 16 }
    guard app.receiveText(NSItemProvider(object: "One more" as NSString)) else { return 17 }
    CFRunLoopRunInMode(.defaultMode, 3, false)
    guard app.tree.rows[heading]?.text == "One more" else { return 18 }
    let revision = app.tree.revision
    guard app.receiveFiles(items, at: origin, node: -1) else { return 19 }
    app.retire()
    CFRunLoopRunInMode(.defaultMode, 0.05, false)
    guard app.tree.revision == revision else { return 20 }
    print("Reading Room scene and item providers passed")
    return 0
}

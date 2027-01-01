import SwiftUI

@MainActor
@_cdecl("pcc_surface_present")
public func presentSurface(_ config: UnsafeRawPointer) -> Int32 {
    runForm(config, flags: 0)
}

@MainActor
@_cdecl("pcc_surface_present_v2")
public func presentSurfaceV2(_ config: UnsafeRawPointer) -> Int32 {
    runForm(config, flags: config.load(fromByteOffset: 16, as: Int64.self))
}

@MainActor
@_cdecl("pcc_surface_present_v3")
public func presentSurfaceV3(_ config: UnsafeRawPointer) -> Int32 {
    runForm(config, flags: config.load(fromByteOffset: 16, as: Int64.self), application: true)
}

@MainActor
private func runForm(_ config: UnsafeRawPointer, flags: Int64, application: Bool = false) -> Int32 {
    let handle = config.load(as: Int64.self)
    let callback = config.load(fromByteOffset: 8, as: FormDispatch.self)
    let surface = FormSurface(handle: handle, dispatch: callback, application: application)
    surface.send(-1, 0)
    if let error = surface.error { NSLog("%@", error); return 1 }
    let size = CGSize(width: surface.scene?.width ?? 510, height: surface.scene?.height ?? 500)
    let app = AppleApplication(NativeForm(surface: surface), size: size,
                               minimum: CGSize(width: 320, height: 300))
    func request(_ id: Int64, _ kind: Int64) -> Int64 {
        var fields: [Int64] = [id, 0, -1, kind, 0, 0, 0, 0]
        let code = fields.withUnsafeMutableBytes { callback($0.baseAddress!) }
        return code == 0 ? fields[0] : -1
    }
    #if os(macOS)
    func make(_ view: FormSurface, _ id: Int64, _ owner: AppleApplication) -> WindowContent {
        let content = WindowContent(NativeForm(surface: view)) {
            view.retire()
            _ = request(id, 4)
        }
        content.restorationID = view.scene?.identifier ?? ""
        content.surface = id
        if let scene = view.scene {
            content.preferredSize = CGSize(width: scene.width, height: scene.height)
            content.showCommands = { view.palette = true }
            if scene.openURL == true {
                content.openURL = { url in
                    guard view.scene?.openURL == true, url.absoluteString.utf8.count <= 65536 else { return false }
                    view.send(-1, 24, url.absoluteString)
                    return true
                }
            }
            content.focusChanged = { active in _ = request(id, active ? 15 : 16) }
            view.windowAction = { [weak owner] operation, value in
                if operation == "openPanel" { return owner?.openPanel?(id, value) ?? false }
                return owner?.routeWindow?(operation, value) ?? false
            }
        }
        content.invoke = { view.send(-1, 5, $0) }
        content.permitClose = { view.permitClose() }
        view.changedScene = { [weak content] next in
            content?.title = next.title
            content?.commands = next.commands
            content?.changed()
        }
        if let scene = view.scene { view.changedScene(scene) }
        return content
    }
    app.firstWindow = make(surface, handle, app)
    func open(_ id: Int64, _ owner: AppleApplication) -> WindowContent? {
        guard id > 0 else { return nil }
        let view = FormSurface(handle: id, dispatch: callback, application: application)
        view.send(-1, 0)
        guard view.error == nil else { _ = request(id, 4); return nil }
        return make(view, id, owner)
    }
    if application {
        func createScene(_ owner: AppleApplication?, _ name: String, _ parent: Int64,
                         document: Bool = false) -> WindowContent? {
            guard let owner else { return nil }
            let kind: Int64 = document ? 25 : (parent < 0 ? 14 : 19)
            var fields: [Int64] = [handle, 0, parent, kind, 0, Int64(name.utf8.count), 0, 0]
            let code = name.utf8CString.withUnsafeBytes { bytes in
                fields[4] = Int64(Int(bitPattern: bytes.baseAddress!))
                return fields.withUnsafeMutableBytes { callback($0.baseAddress!) }
            }
            return code == 0 ? open(fields[0], owner) : nil
        }
        app.makeScene = { [weak app] name in createScene(app, name, -1) }
        app.makeDocument = { [weak app] payload in createScene(app, payload, -1, document: true) }
        app.makePanel = { [weak app] parent, name in createScene(app, name, parent) }
        if surface.scene?.quitRequest == true {
            app.permitQuit = { request(handle, 20) >= 0 }
        }
        app.lastWindowClosed = { _ = request(handle, 12) }
        app.reopened = { _ = request(handle, 13) }
    }
    if flags & 1 != 0 {
        app.quitMode = flags & 2 != 0 ? .explicit : .lastWindow
        app.makeWindow = { [weak app] in
            guard let app else { return nil }
            return open(request(handle, 3), app)
        }
    }
    #else
    app.firstWindow = WindowContent(NativeForm(surface: surface)) {
        surface.retire()
        _ = request(handle, 4)
    }
    app.firstWindow?.permitClose = { surface.permitClose() }
    if surface.scene?.openURL == true {
        app.firstWindow?.openURL = { url in
            guard surface.scene?.openURL == true, url.absoluteString.utf8.count <= 65536 else { return false }
            surface.send(-1, 24, url.absoluteString)
            return true
        }
    }
    #endif
    return app.run()
}

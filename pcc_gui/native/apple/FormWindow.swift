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
    func make(_ view: FormSurface, _ id: Int64) -> WindowContent {
        let content = WindowContent(NativeForm(surface: view)) {
            view.retire()
            _ = request(id, 4)
        }
        content.restorationID = view.scene?.identifier ?? ""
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
    app.firstWindow = make(surface, handle)
    if application {
        app.lastWindowClosed = { _ = request(handle, 12) }
        app.reopened = { _ = request(handle, 13) }
    }
    if flags & 1 != 0 {
        app.quitMode = flags & 2 != 0 ? .explicit : .lastWindow
        app.makeWindow = {
            let next = request(handle, 3)
            guard next > 0 else { return nil }
            let view = FormSurface(handle: next, dispatch: callback, application: application)
            view.send(-1, 0)
            guard view.error == nil else { _ = request(next, 4); return nil }
            return make(view, next)
        }
    }
    #else
    app.firstWindow = WindowContent(NativeForm(surface: surface)) {
        surface.retire()
        _ = request(handle, 4)
    }
    app.firstWindow?.permitClose = { surface.permitClose() }
    #endif
    return app.run()
}

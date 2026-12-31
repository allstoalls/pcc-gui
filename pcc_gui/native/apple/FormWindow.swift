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
private func runForm(_ config: UnsafeRawPointer, flags: Int64) -> Int32 {
    let handle = config.load(as: Int64.self)
    let callback = config.load(fromByteOffset: 8, as: FormDispatch.self)
    let surface = FormSurface(handle: handle, dispatch: callback)
    surface.send(-1, 0)
    if let error = surface.error { NSLog("%@", error); return 1 }
    let app = AppleApplication(NativeForm(surface: surface),
                               size: CGSize(width: 510, height: 500),
                               minimum: CGSize(width: 320, height: 300))
    #if os(macOS)
    if flags & 1 != 0 {
        func request(_ id: Int64, _ kind: Int64) -> Int64 {
            var fields: [Int64] = [id, 0, -1, kind, 0, 0, 0, 0]
            let code = fields.withUnsafeMutableBytes { callback($0.baseAddress!) }
            return code == 0 ? fields[0] : -1
        }
        app.initialRelease = { surface.retire(); _ = request(handle, 4) }
        app.quitMode = flags & 2 != 0 ? .explicit : .lastWindow
        app.makeWindow = {
            let next = request(handle, 3)
            guard next > 0 else { return nil }
            let view = FormSurface(handle: next, dispatch: callback)
            view.send(-1, 0)
            guard view.error == nil else { _ = request(next, 4); return nil }
            return WindowContent(NativeForm(surface: view)) {
                view.retire()
                _ = request(next, 4)
            }
        }
    }
    #endif
    return app.run()
}

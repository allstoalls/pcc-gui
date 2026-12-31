import SwiftUI

@MainActor
@_cdecl("pcc_surface_present")
public func presentSurface(_ config: UnsafeRawPointer) -> Int32 {
    let handle = config.load(as: Int64.self)
    let callback = config.load(fromByteOffset: 8, as: FormDispatch.self)
    let surface = FormSurface(handle: handle, dispatch: callback)
    surface.send(-1, 0)
    if let error = surface.error { NSLog("%@", error); return 1 }
    return AppleApplication(NativeForm(surface: surface),
                            size: CGSize(width: 510, height: 500),
                            minimum: CGSize(width: 320, height: 300)).run()
}

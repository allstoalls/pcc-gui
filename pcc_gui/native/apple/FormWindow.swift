import SwiftUI

#if os(iOS)
import UIKit

@MainActor
private var launching: FormSurface?

@MainActor
final class FormDelegate: UIResponder, UIApplicationDelegate {
    var window: UIWindow?
    func application(_ application: UIApplication,
                     didFinishLaunchingWithOptions options: [UIApplication.LaunchOptionsKey: Any]?) -> Bool {
        guard let surface = launching else { return false }
        launching = nil
        let window = UIWindow(frame: UIScreen.main.bounds)
        window.rootViewController = UIHostingController(rootView: NativeForm(surface: surface))
        self.window = window
        window.makeKeyAndVisible()
        return true
    }
}
#else
import AppKit

@MainActor
final class FormDelegate: NSObject, NSApplicationDelegate {
    let surface: FormSurface
    var window: NSWindow?
    init(_ surface: FormSurface) { self.surface = surface }
    func applicationDidFinishLaunching(_ note: Notification) {
        let menu = NSMenu()
        let app = menu.addItem(withTitle: "Application", action: nil, keyEquivalent: "")
        app.submenu = NSMenu()
        app.submenu?.addItem(withTitle: "Quit", action: #selector(NSApplication.terminate(_:)), keyEquivalent: "q")
        let edit = menu.addItem(withTitle: "Edit", action: nil, keyEquivalent: "")
        edit.submenu = NSMenu(title: "Edit")
        for (name, action, key) in [("Undo", "undo:", "z"), ("Cut", "cut:", "x"),
                                    ("Copy", "copy:", "c"), ("Paste", "paste:", "v"),
                                    ("Select All", "selectAll:", "a")] {
            edit.submenu?.addItem(withTitle: name, action: Selector(action), keyEquivalent: key)
        }
        NSApp.mainMenu = menu
        let window = NSWindow(contentViewController: NSHostingController(rootView: NativeForm(surface: surface)))
        window.title = Bundle.main.object(forInfoDictionaryKey: "CFBundleDisplayName") as? String ?? "PCC"
        window.styleMask = [.titled, .closable, .miniaturizable, .resizable]
        window.setContentSize(NSSize(width: 510, height: 500))
        window.contentMinSize = NSSize(width: 320, height: 300)
        window.center()
        window.isReleasedWhenClosed = false
        self.window = window
        window.makeKeyAndOrderFront(nil)
        NSApp.activate(ignoringOtherApps: true)
    }
    func applicationShouldTerminateAfterLastWindowClosed(_ app: NSApplication) -> Bool {
        app.stop(nil)
        return false
    }
}
#endif

@MainActor
@_cdecl("pcc_surface_present")
public func presentSurface(_ config: UnsafeRawPointer) -> Int32 {
    let handle = config.load(as: Int64.self)
    let callback = config.load(fromByteOffset: 8, as: FormDispatch.self)
    let surface = FormSurface(handle: handle, dispatch: callback)
    surface.send(-1, 0)
    if let error = surface.error { NSLog("%@", error); return 1 }
    #if os(iOS)
    launching = surface
    return UIApplicationMain(CommandLine.argc, CommandLine.unsafeArgv, nil, NSStringFromClass(FormDelegate.self))
    #else
    let app = NSApplication.shared
    let delegate = FormDelegate(surface)
    app.delegate = delegate
    app.setActivationPolicy(.regular)
    withExtendedLifetime(delegate) { app.run() }
    return 0
    #endif
}

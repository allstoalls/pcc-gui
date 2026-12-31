import SwiftUI

// One main-thread application owner. A closed window returns through the
// native entry so the Python caller can release its session and surface.
@MainActor
final class AppleApplication {
    let content: AnyView
    let initialSize: CGSize
    let minimumSize: CGSize
    let save: () -> Bool
    let shutdown: () -> Void
    private(set) var finished = false
    private var preparing = false

    init<V: View>(_ view: V, size: CGSize, minimum: CGSize,
                  save: @escaping () -> Bool = { true },
                  shutdown: @escaping () -> Void = {}) {
        content = AnyView(view)
        initialSize = size
        minimumSize = minimum
        self.save = save
        self.shutdown = shutdown
    }

    func permitClose() -> Bool {
        if finished { return true }
        guard !preparing else { return false }
        preparing = true
        defer { preparing = false }
        return save()
    }

    func finish() {
        guard !finished else { return }
        finished = true
        shutdown()
    }

    func run() -> Int32 {
        #if os(iOS)
        pendingApplication = self
        return UIApplicationMain(CommandLine.argc, CommandLine.unsafeArgv, nil,
                                 NSStringFromClass(AppleDelegate.self))
        #else
        let app = NSApplication.shared
        let delegate = AppleDelegate(self)
        app.delegate = delegate
        app.setActivationPolicy(.regular)
        withExtendedLifetime(delegate) { app.run() }
        app.delegate = nil
        finish()
        return 0
        #endif
    }
}

#if os(iOS)
import UIKit

@MainActor private var pendingApplication: AppleApplication?

@MainActor
final class AppleDelegate: UIResponder, UIApplicationDelegate {
    var window: UIWindow?
    private var owner: AppleApplication?

    func application(_ app: UIApplication, didFinishLaunchingWithOptions
                     options: [UIApplication.LaunchOptionsKey: Any]?) -> Bool {
        guard let owner = pendingApplication else { return false }
        pendingApplication = nil
        self.owner = owner
        let window = UIWindow(frame: UIScreen.main.bounds)
        window.rootViewController = UIHostingController(rootView: owner.content)
        self.window = window
        window.makeKeyAndVisible()
        return true
    }

    func applicationDidEnterBackground(_ app: UIApplication) { _ = owner?.save() }
    func applicationWillTerminate(_ app: UIApplication) {
        _ = owner?.save()
        owner?.finish()
    }
}
#else
import AppKit

@MainActor
final class AppleDelegate: NSObject, NSApplicationDelegate, NSWindowDelegate {
    private let owner: AppleApplication
    private var window: NSWindow?
    private let title = Bundle.main.object(forInfoDictionaryKey: "CFBundleDisplayName") as? String ?? "PCC"
    init(_ owner: AppleApplication) { self.owner = owner }

    func applicationDidFinishLaunching(_ note: Notification) {
        let menu = NSMenu()
        func section(_ title: String) -> NSMenu {
            let item = menu.addItem(withTitle: title, action: nil, keyEquivalent: "")
            let submenu = NSMenu(title: title)
            item.submenu = submenu
            return submenu
        }
        let app = section(title)
        app.addItem(withTitle: "About " + title, action: #selector(NSApplication.orderFrontStandardAboutPanel(_:)), keyEquivalent: "")
        app.addItem(.separator())
        app.addItem(withTitle: "Hide " + title, action: #selector(NSApplication.hide(_:)), keyEquivalent: "h")
        app.addItem(withTitle: "Quit " + title, action: #selector(quit(_:)), keyEquivalent: "q").target = self
        let file = section("File")
        file.addItem(withTitle: "Close Window", action: #selector(closeWindow(_:)), keyEquivalent: "w").target = self
        let edit = section("Edit")
        for (name, action, key) in [("Undo", "undo:", "z"), ("Redo", "redo:", "Z"),
                                    ("Cut", "cut:", "x"), ("Copy", "copy:", "c"),
                                    ("Paste", "paste:", "v"), ("Select All", "selectAll:", "a")] {
            edit.addItem(withTitle: name, action: Selector(action), keyEquivalent: key)
        }
        let windows = section("Window")
        windows.addItem(withTitle: "Minimize", action: #selector(NSWindow.performMiniaturize(_:)), keyEquivalent: "m")
        windows.addItem(withTitle: "Zoom", action: #selector(NSWindow.performZoom(_:)), keyEquivalent: "")
        NSApp.windowsMenu = windows
        NSApp.mainMenu = menu
        let window = NSWindow(contentViewController: NSHostingController(rootView: owner.content))
        window.title = title
        window.styleMask = [.titled, .closable, .miniaturizable, .resizable]
        window.setContentSize(owner.initialSize)
        window.contentMinSize = owner.minimumSize
        window.center()
        window.isReleasedWhenClosed = false
        window.delegate = self
        self.window = window
        window.makeKeyAndOrderFront(nil)
        NSApp.activate(ignoringOtherApps: true)
    }

    @objc func closeWindow(_ sender: Any?) {
        if let sheet = window?.attachedSheet { sheet.performClose(sender); return }
        window?.performClose(sender)
    }

    @objc func quit(_ sender: Any?) {
        guard owner.permitClose() else { return }
        if let sheet = window?.attachedSheet { window?.endSheet(sheet, returnCode: .cancel) }
        window?.close()
        stop()
    }

    func windowShouldClose(_ sender: NSWindow) -> Bool { owner.permitClose() }
    func windowWillClose(_ note: Notification) { stop() }
    func applicationShouldTerminate(_ app: NSApplication) -> NSApplication.TerminateReply {
        guard owner.permitClose() else { return .terminateCancel }
        owner.finish()
        return .terminateNow
    }

    private func stop() {
        guard !owner.finished else { return }
        owner.finish()
        NSApp.stop(nil)
        // Also wake a loop blocked waiting for an event after an AX close.
        if let event = NSEvent.otherEvent(with: .applicationDefined, location: .zero, modifierFlags: [],
                                         timestamp: 0, windowNumber: 0, context: nil, subtype: 0,
                                         data1: 0, data2: 0) {
            NSApp.postEvent(event, atStart: true)
        }
    }
}
#endif

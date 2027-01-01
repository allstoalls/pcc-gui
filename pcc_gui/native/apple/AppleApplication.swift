import SwiftUI

struct AppAction: Codable, Identifiable, Equatable {
    let id, title, menu, shortcut: String
    let toolbar, context, enabled: Bool
    var keywords: [String]? = nil
}

@MainActor
final class WindowContent {
    let view: AnyView
    let release: () -> Void
    var title = ""
    var restorationID = ""
    var sceneID = ""
    var belongsToMain = false
    var openURL: ((URL) -> Bool)?
    var surface: Int64?
    var preferredSize: CGSize?
    var focusChanged: (Bool) -> Void = { _ in }
    var showCommands: (() -> Void)?
    var commands: [AppAction] = []
    var invoke: (String) -> Void = { _ in }
    var permitClose: () -> Bool = { true }
    var changed: () -> Void = {}
    init<V: View>(_ view: V, release: @escaping () -> Void = {}) {
        self.view = AnyView(view)
        self.release = release
    }
}

enum QuitMode { case lastWindow, explicit }

// One main-thread application owner. A closed window returns through the
// native entry so the Python caller can release its session and surface.
@MainActor
final class AppleApplication {
    let content: AnyView
    let initialSize: CGSize
    let minimumSize: CGSize
    let save: () -> Bool
    let shutdown: () -> Void
    var initialRelease: () -> Void = {}
    var firstWindow: WindowContent?
    var makeWindow: (() -> WindowContent?)?
    var makeScene: ((String) -> WindowContent?)?
    var makeDocument: ((String) -> WindowContent?)?
    var openURL: ((URL) -> Bool)?
    var routeWindow: ((String, String) -> Bool)?
    var makePanel: ((Int64, String) -> WindowContent?)?
    var openPanel: ((Int64, String) -> Bool)?
    var permitQuit: () -> Bool = { true }
    var quitMode: QuitMode = .lastWindow
    var lastWindowClosed: () -> Void = {}
    var reopened: () -> Void = {}
    var initialWindowVisible = true
    var closingWorkspace = false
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

    func application(_ application: UIApplication, open url: URL,
                     options: [UIApplication.OpenURLOptionsKey: Any] = [:]) -> Bool {
        guard let owner, !owner.finished else { return false }
        return (owner.firstWindow?.openURL ?? owner.openURL)?(url) ?? false
    }

    func applicationDidEnterBackground(_ app: UIApplication) {
        _ = owner?.save()
        _ = owner?.firstWindow?.permitClose()
    }
    func applicationWillTerminate(_ app: UIApplication) {
        _ = owner?.save()
        _ = owner?.firstWindow?.permitClose()
        owner?.firstWindow?.release()
        owner?.finish()
    }
}
#else
import AppKit

@MainActor protocol AppleFieldTraversal: AnyObject {
    func moveFocus(_ step: Int) -> Bool
}

private final class AppleWindow: NSWindow {
    private func traverse(_ step: Int) -> Bool {
        guard let editor = firstResponder as? NSTextView, editor.isFieldEditor,
              !editor.hasMarkedText(), let field = editor.delegate as? AppleFieldTraversal
        else { return false }
        return field.moveFocus(step)
    }
    override func selectNextKeyView(_ sender: Any?) {
        if !traverse(1) { super.selectNextKeyView(sender) }
    }
    override func selectPreviousKeyView(_ sender: Any?) {
        if !traverse(-1) { super.selectPreviousKeyView(sender) }
    }
}

@MainActor
final class AppleDelegate: NSObject, NSApplicationDelegate, NSWindowDelegate, NSMenuItemValidation {
    private let owner: AppleApplication
    private var windows: [ObjectIdentifier: (NSWindow, WindowContent)] = [:]
    private var quitting = false
    private weak var primary: NSWindow?
    private var launched = false
    private var pendingURLs = [URL]()
    private var generated = [NSMenuItem]()
    private var displayed = [AppAction]()
    private var front: NSWindow? {
        if let active = NSApp.keyWindow, windows[ObjectIdentifier(active)] != nil { return active }
        return NSApp.orderedWindows.first { windows[ObjectIdentifier($0)] != nil }
    }
    private let title = Bundle.main.object(forInfoDictionaryKey: "CFBundleDisplayName") as? String ?? "PCC"
    init(_ owner: AppleApplication) { self.owner = owner }

    func applicationDidFinishLaunching(_ note: Notification) {
        owner.routeWindow = { [weak self] operation, value in
            self?.route(operation, value) ?? false
        }
        owner.openPanel = { [weak self] parent, name in
            self?.presentPanel(parent, name) ?? false
        }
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
        if owner.makeWindow != nil {
            file.addItem(withTitle: "New Window", action: #selector(newWindow(_:)), keyEquivalent: "n").target = self
        }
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
        if owner.initialWindowVisible {
            show(owner.firstWindow ?? WindowContent(owner.content, release: owner.initialRelease))
            owner.firstWindow = nil
        }
        launched = true
        if !pendingURLs.isEmpty {
            let urls = pendingURLs
            pendingURLs.removeAll()
            application(NSApp, open: urls)
        }
    }

    func application(_ application: NSApplication, open urls: [URL]) {
        guard !quitting, !owner.finished, !urls.isEmpty else { return }
        guard launched else { pendingURLs.append(contentsOf: urls); return }
        if windows.isEmpty { newWindow(nil) }
        let receiver = active?.openURL ?? primary.flatMap { windows[ObjectIdentifier($0)]?.1.openURL }
            ?? owner.openURL ?? windows.values.compactMap { $0.1.openURL }.first
        for url in urls { _ = receiver?(url) }
    }

    private func show(_ content: WindowContent, parent: NSWindow? = nil) {
        let window = AppleWindow(contentViewController: NSHostingController(rootView: content.view))
        window.title = content.title.isEmpty ? title : content.title
        window.styleMask = [.titled, .closable, .miniaturizable, .resizable]
        window.setContentSize(content.preferredSize ?? owner.initialSize)
        window.contentMinSize = owner.minimumSize
        window.center()
        if let previous = front {
            let topLeft = NSPoint(x: previous.frame.minX + 22, y: previous.frame.maxY - 22)
            window.setFrameTopLeftPoint(topLeft)
        }
        if !content.restorationID.isEmpty {
            let used = Set(windows.values.map { $0.0.frameAutosaveName })
            for slot in 0...windows.count {
                let key = content.restorationID + "." + String(slot)
                guard !used.contains(key), window.setFrameAutosaveName(key) else { continue }
                _ = window.setFrameUsingName(key)
                break
            }
        }
        window.isReleasedWhenClosed = false
        if primary == nil && parent == nil && !content.belongsToMain { primary = window }
        window.delegate = self
        windows[ObjectIdentifier(window)] = (window, content)
        content.changed = { [weak self, weak window, weak content] in
            guard let self, let window, let content else { return }
            window.title = content.title.isEmpty ? self.title : content.title
            if window.isKeyWindow { self.updateMenu(content.commands) }
        }
        // During cold launch AppKit can post the key notification before
        // keyWindow points to this window. Install the initial commands now.
        parent?.addChildWindow(window, ordered: .above)
        updateMenu(content.commands)
        window.makeKeyAndOrderFront(nil)
        NSApp.activate(ignoringOtherApps: true)
    }

    private var active: WindowContent? {
        guard let window = NSApp.keyWindow, window.attachedSheet == nil else { return nil }
        return windows[ObjectIdentifier(window)]?.1
    }

    func windowDidBecomeKey(_ notification: Notification) {
        guard let window = notification.object as? NSWindow,
              let content = windows[ObjectIdentifier(window)]?.1 else { return }
        updateMenu(content.commands)
        content.focusChanged(true)
    }

    func windowDidResignKey(_ notification: Notification) {
        guard let window = notification.object as? NSWindow else { return }
        windows[ObjectIdentifier(window)]?.1.focusChanged(false)
    }

    private func presentPanel(_ surface: Int64, _ name: String) -> Bool {
        guard !quitting, !owner.finished, !name.isEmpty,
              let parent = windows.values.first(where: { $0.1.surface == surface })?.0,
              parent.attachedSheet == nil else { return false }
        if let existing = children(of: parent).first(where: { $0.1.sceneID == name }) {
            existing.0.deminiaturize(nil)
            existing.0.makeKeyAndOrderFront(nil)
            return true
        }
        guard let content = owner.makePanel?(surface, name) else { return false }
        content.sceneID = name
        show(content, parent: parent)
        return true
    }

    private func children(of parent: NSWindow) -> [(NSWindow, WindowContent)] {
        var result = (parent.childWindows ?? []).compactMap { windows[ObjectIdentifier($0)] }
        if parent === primary { result += windows.values.filter { $0.1.belongsToMain } }
        return result
    }

    private func route(_ operation: String, _ value: String) -> Bool {
        guard !quitting, !owner.finished else { return false }
        if operation == "quit" {
            quit(nil)
            return quitting
        }
        if operation == "openDocument", let content = owner.makeDocument?(value) {
            show(content)
            return true
        }
        if operation == "closeScene", !value.isEmpty,
           let (window, _) = windows.values.first(where: { $0.0.parent == nil && $0.1.sceneID == value }) {
            window.performClose(nil)
            return windows[ObjectIdentifier(window)] == nil
        }
        if operation == "openWindow", !value.isEmpty {
            if let (existing, _) = windows.values.first(where: { $0.0.parent == nil && $0.1.sceneID == value }) {
                existing.deminiaturize(nil)
                existing.makeKeyAndOrderFront(nil)
                return true
            }
            guard let content = owner.makeScene?(value) else { return false }
            content.sceneID = value
            show(content)
            return true
        }
        if operation == "closeWindow", let handle = Int64(value),
           let (window, _) = windows.values.first(where: { $0.1.surface == handle }) {
            guard window.attachedSheet == nil else { return false }
            window.performClose(nil)
            return windows[ObjectIdentifier(window)] == nil
        }
        return false
    }

    private func updateMenu(_ commands: [AppAction]) {
        guard displayed != commands, let main = NSApp.mainMenu else { return }
        for item in generated.reversed() { item.menu?.removeItem(item) }
        generated.removeAll()
        displayed = commands
        if !commands.isEmpty, !commands.contains(where: { $0.shortcut == "cmd+shift+p" }),
           let edit = main.item(withTitle: "Edit")?.submenu {
            let palette = edit.addItem(withTitle: "Show Commands…", action: #selector(showCommands(_:)),
                                       keyEquivalent: "p")
            palette.keyEquivalentModifierMask = [.command, .shift]
            palette.target = self
            generated.append(palette)
        }
        for command in commands {
            let group: NSMenu
            if let existing = main.item(withTitle: command.menu)?.submenu {
                group = existing
            } else {
                let root = NSMenuItem(title: command.menu, action: nil, keyEquivalent: "")
                group = NSMenu(title: command.menu)
                main.addItem(root)
                root.submenu = group
                generated.append(root)
            }
            let keys = command.shortcut.split(separator: "+")
            let item = NSMenuItem(title: command.title, action: #selector(invokeCommand(_:)),
                                  keyEquivalent: keys.last.map(String.init) ?? "")
            var mask: NSEvent.ModifierFlags = []
            if keys.contains("cmd") { mask.insert(.command) }
            if keys.contains("ctrl") { mask.insert(.control) }
            if keys.contains("shift") { mask.insert(.shift) }
            if keys.contains("alt") { mask.insert(.option) }
            item.keyEquivalentModifierMask = mask
            item.representedObject = command.id
            item.target = self
            group.addItem(item)
            generated.append(item)
        }
    }

    func validateMenuItem(_ item: NSMenuItem) -> Bool {
        if item.action == #selector(showCommands(_:)) { return active?.showCommands != nil }
        guard item.action == #selector(invokeCommand(_:)) else { return true }
        guard let id = item.representedObject as? String else { return false }
        return active?.commands.contains { $0.id == id && $0.enabled } == true
    }

    @objc private func showCommands(_ sender: Any?) { active?.showCommands?() }

    @objc private func invokeCommand(_ item: NSMenuItem) {
        guard let id = item.representedObject as? String, validateMenuItem(item) else { return }
        active?.invoke(id)
    }

    @objc func newWindow(_ sender: Any?) {
        guard !quitting, !owner.finished, let next = owner.makeWindow?() else { return }
        show(next)
    }

    func applicationShouldHandleReopen(_ app: NSApplication, hasVisibleWindows flag: Bool) -> Bool {
        guard !quitting, !owner.finished else { return false }
        owner.reopened()
        if let first = front ?? windows.values.first?.0 {
            first.deminiaturize(nil)
            first.makeKeyAndOrderFront(nil)
        } else { newWindow(nil) }
        return false
    }

    @objc func closeWindow(_ sender: Any?) {
        if let sheet = front?.attachedSheet { sheet.performClose(sender); return }
        front?.performClose(sender)
    }

    @objc func quit(_ sender: Any?) {
        guard !quitting, canQuit() else { return }
        closeAll()
        stop()
    }

    private func closeAll() {
        quitting = true
        owner.closingWorkspace = true
        for (window, _) in Array(windows.values) where window.parent == nil && windows[ObjectIdentifier(window)] != nil {
            if let sheet = window.attachedSheet { window.endSheet(sheet, returnCode: .cancel) }
            window.close()
        }
    }

    private func canQuit() -> Bool {
        owner.permitQuit() && owner.permitClose() && windows.values.allSatisfy { $0.1.permitClose() }
    }

    func windowShouldClose(_ sender: NSWindow) -> Bool {
        owner.permitClose() && canCloseFamily(sender)
    }

    private func canCloseFamily(_ window: NSWindow) -> Bool {
        guard let content = windows[ObjectIdentifier(window)]?.1 else { return true }
        return window.attachedSheet == nil && children(of: window).allSatisfy { canCloseFamily($0.0) }
            && content.permitClose()
    }
    func windowWillClose(_ note: Notification) {
        guard let window = note.object as? NSWindow, windows[ObjectIdentifier(window)] != nil else { return }
        let previous = owner.closingWorkspace
        if window === primary { owner.closingWorkspace = true }
        defer { owner.closingWorkspace = previous }
        window.delegate = nil
        // Keep the parent addressable until every child has released its session.
        for (child, _) in children(of: window) {
            if let sheet = child.attachedSheet { child.endSheet(sheet, returnCode: .cancel) }
            child.close()
        }
        window.parent?.removeChildWindow(window)
        if window === primary { primary = nil }
        guard let (_, content) = windows.removeValue(forKey: ObjectIdentifier(window)) else { return }
        if !window.frameAutosaveName.isEmpty {
            window.saveFrame(usingName: window.frameAutosaveName)
            // Release this slot even when AppKit retains the closed window.
            _ = window.setFrameAutosaveName("")
        }
        content.changed = {}
        content.release()
        if windows.isEmpty {
            updateMenu([])
            owner.lastWindowClosed()
            if !quitting && owner.quitMode == .lastWindow { stop() }
        }
    }
    func applicationShouldTerminate(_ app: NSApplication) -> NSApplication.TerminateReply {
        guard canQuit() else { return .terminateCancel }
        closeAll()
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

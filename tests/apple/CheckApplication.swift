import SwiftUI
import AppKit

// A local AppKit fixture with private frame names. No keyboard-layout,
// clipboard or accessibility preference changes are needed.
@main
@MainActor
struct CheckApplication {
    static func main() {
        let app = NSApplication.shared
        app.setActivationPolicy(.accessory)
        let choices = [
            AppAction(id: "open", title: "Open", menu: "File", shortcut: "cmd+o",
                      toolbar: true, context: false, enabled: true),
            AppAction(id: "skip", title: "Archive", menu: "File", shortcut: "",
                      toolbar: false, context: true, enabled: false),
            AppAction(id: "notes", title: "Notes", menu: "Window", shortcut: "cmd+j",
                      toolbar: false, context: false, enabled: true, keywords: ["Journal"]),
        ]
        var picker = Palette()
        precondition(picker.current(choices) == "open")
        picker.move(1, choices)
        precondition(picker.current(choices) == "notes")
        picker.move(1, choices)
        precondition(picker.current(choices) == "open")
        picker.move(-1, choices)
        precondition(picker.current(choices) == "notes")
        picker.query = "JOUR window"
        precondition(picker.results(choices).map(\.id) == ["notes"])
        picker.query = "Archive"
        precondition(picker.current(picker.results(choices)) == nil)
        picker.query = "no results"
        precondition(picker.results(choices).isEmpty)
        precondition(picker.clear() && !picker.clear())
        let key = "PCC-QA-" + UUID().uuidString
        defer {
            NSWindow.removeFrame(usingName: key + ".0")
            NSWindow.removeFrame(usingName: key + ".1")
        }
        let owner = AppleApplication(EmptyView(), size: CGSize(width: 480, height: 360),
                                     minimum: CGSize(width: 320, height: 300))
        var retired = 0, reopened = 0
        owner.quitMode = .explicit
        owner.reopened = { reopened += 1 }
        func make(_ name: String) -> WindowContent {
            let view = WindowContent(EmptyView()) { retired += 1 }
            view.title = key + name
            view.restorationID = key
            view.commands = [AppAction(id: name, title: name, menu: "File",
                                       shortcut: "cmd+o", toolbar: false, context: false, enabled: true)]
            return view
        }
        owner.firstWindow = make("Import")
        owner.makeWindow = { make("Other") }
        let delegate = AppleDelegate(owner)
        delegate.applicationDidFinishLaunching(Notification(name: NSApplication.didFinishLaunchingNotification))
        let menu = app.mainMenu!.item(withTitle: "File")!.submenu!
        precondition(menu.item(withTitle: "Import")?.keyEquivalent == "o")
        let window = app.windows.first { $0.title == key + "Import" }!
        let firstSlot = window.frameAutosaveName
        precondition(firstSlot == key + ".0")
        window.setContentSize(CGSize(width: 595, height: 413))
        let saved = window.frame
        var created = 0
        owner.makeScene = { name in
            created += 1
            let result = make("Named")
            result.surface = Int64(100 + created)
            result.restorationID = ""
            return result
        }
        precondition(owner.routeWindow?("openWindow", "notes") == true)
        precondition(owner.routeWindow?("openWindow", "notes") == true && created == 1)
        precondition(owner.routeWindow?("closeWindow", "101") == true)
        precondition(owner.routeWindow?("openWindow", "notes") == true && created == 2)
        precondition(owner.routeWindow?("closeWindow", "101") == false)
        precondition(owner.routeWindow?("closeWindow", "102") == true)
        precondition(retired == 2)
        retired = 0
        window.makeKeyAndOrderFront(nil)

        var focus: Int64?
        var edits: [String] = []
        let state = Binding<Int64?>(get: { focus }, set: { focus = $0 })
        let first = FormEditor(id: 7, text: "", label: "Book", focus: state) { edits.append($0) }
        let second = FormEditor(id: 8, text: "", label: "Author", focus: state) { _ in }
        let host = NSHostingView(rootView: VStack { first; second }.padding())
        window.contentView = host
        host.layoutSubtreeIfNeeded()
        func fields(_ root: NSView) -> [NSTextField] {
            if let field = root as? NSTextField { return [field] }
            return root.subviews.flatMap { fields($0) }
        }
        let inputs = fields(host)
        precondition(inputs.count == 2 && inputs[0].accessibilityLabel() == "Book")
        window.recalculateKeyViewLoop()
        precondition(window.makeFirstResponder(inputs[0]))
        let editor = inputs[0].currentEditor() as! NSTextView
        let note = Notification(name: NSControl.textDidChangeNotification, object: inputs[0])
        let observer = inputs[0].delegate as! FormEditor.Coordinator
        editor.setMarkedText("ni", selectedRange: NSRange(location: 2, length: 0),
                             replacementRange: NSRange(location: NSNotFound, length: 0))
        observer.controlTextDidChange(note)
        precondition(editor.hasMarkedText() && edits.isEmpty)
        editor.insertText("你", replacementRange: editor.markedRange())
        observer.controlTextDidChange(note)
        precondition(!editor.hasMarkedText() && edits == ["你"])
        window.selectNextKeyView(nil)
        precondition(inputs[1].currentEditor() != nil && edits == ["你"],
                     "After Tab: \(String(describing: window.firstResponder)), \(inputs.map { $0.currentEditor() != nil }), \(edits)")
        window.selectPreviousKeyView(nil)
        precondition(inputs[0].currentEditor() != nil && edits == ["你"])
        delegate.newWindow(nil)
        precondition(menu.item(withTitle: "Import") == nil && menu.item(withTitle: "Other") != nil)
        let extra = app.windows.first { $0.title == key + "Other" }!
        precondition(extra.frameAutosaveName == key + ".1")
        delegate.windowDidBecomeKey(Notification(name: NSWindow.didBecomeKeyNotification, object: window))
        precondition(menu.item(withTitle: "Import") != nil)
        extra.close()
        window.close()
        precondition(retired == 2 && menu.item(withTitle: "Import") == nil)
        _ = delegate.applicationShouldHandleReopen(app, hasVisibleWindows: false)
        let restored = app.windows.first { $0.title == key + "Other" && $0.isVisible }!
        precondition(reopened == 1 && restored.frameAutosaveName == firstSlot)
        precondition(abs(restored.frame.width - saved.width) <= 1
                     && abs(restored.frame.height - saved.height) <= 1,
                     "Restored \(restored.frame) expected \(saved)")
        restored.close()
        precondition(retired == 3)
        print("Initial menus, marked text, Tab, release and reopen passed")
    }
}

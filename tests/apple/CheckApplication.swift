import SwiftUI
import AppKit

// A local AppKit fixture with private frame names. No keyboard-layout,
// clipboard or accessibility preference changes are needed.
@main
@MainActor
struct CheckApplication {
    static func main() {
        checkDocking()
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
        owner.firstWindow?.surface = 10
        var opened = [URL]()
        owner.firstWindow?.openURL = { opened.append($0); return true }
        owner.makeWindow = { make("Other") }
        let delegate = AppleDelegate(owner)
        let local = URL(fileURLWithPath: "/tmp/One book.py")
        let link = URL(string: "notes://open?name=week")!
        delegate.application(app, open: [local])
        precondition(opened.isEmpty)
        delegate.applicationDidFinishLaunching(Notification(name: NSApplication.didFinishLaunchingNotification))
        delegate.application(app, open: [link])
        precondition(opened == [local, link])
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
        var submits = [String]()
        let first = FormEditor(id: 7, text: "", label: "Book", focus: state, hint: "Add a title",
                               submit: { submits.append($0) }) { edits.append($0) }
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
        precondition(inputs[0].accessibilityHelp() == "Add a title")
        window.recalculateKeyViewLoop()
        precondition(window.makeFirstResponder(inputs[0]))
        let editor = inputs[0].currentEditor() as! NSTextView
        let note = Notification(name: NSControl.textDidChangeNotification, object: inputs[0])
        let observer = inputs[0].delegate as! FormEditor.Coordinator
        editor.setMarkedText("ni", selectedRange: NSRange(location: 2, length: 0),
                             replacementRange: NSRange(location: NSNotFound, length: 0))
        observer.controlTextDidChange(note)
        precondition(editor.hasMarkedText() && edits.isEmpty)
        let newline = #selector(NSResponder.insertNewline(_:))
        precondition(!observer.control(inputs[0], textView: editor, doCommandBy: newline))
        precondition(submits.isEmpty && edits.isEmpty)
        editor.insertText("你", replacementRange: editor.markedRange())
        observer.controlTextDidChange(note)
        precondition(!editor.hasMarkedText() && edits == ["你"])
        precondition(observer.control(inputs[0], textView: editor, doCommandBy: newline))
        precondition(submits == ["你"] && edits == ["你"])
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
        var panels = 0, released = 0, savedPanel = false
        owner.makePanel = { parent, name in
            precondition(parent == 10 && name == "notes")
            panels += 1
            let panel = WindowContent(EmptyView()) {
                precondition(retired == 1)
                released += 1
            }
            panel.surface = 200
            panel.permitClose = { savedPanel }
            return panel
        }
        precondition(owner.openPanel?(99, "notes") == false)
        precondition(owner.openPanel?(10, "notes") == true)
        precondition(owner.openPanel?(10, "notes") == true && panels == 1)
        precondition(window.childWindows?.count == 1)
        precondition(!delegate.windowShouldClose(window))
        savedPanel = true
        precondition(delegate.windowShouldClose(window))
        owner.permitQuit = { false }
        precondition(owner.routeWindow?("quit", "") == false && retired == 0 && released == 0)
        extra.close()
        window.performClose(nil)
        precondition(released == 1 && owner.openPanel?(10, "notes") == false)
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

    static func checkDocking() {
        var layout = DocumentLayout()
        for name in ["one", "two", "three"] { layout.open(name) }
        precondition(layout.move("one", toSecond: false, onto: "three"))
        precondition(layout.first.ids == ["two", "three", "one"] && layout.selected == "three")
        precondition(layout.move("two", toSecond: true))
        precondition(layout.second.ids == ["two"] && layout.selected == "two")
        let unchanged = layout
        precondition(!layout.move("three", toSecond: true, onto: "missing") && layout == unchanged)
        layout.stacked = true
        layout.fraction = 0.6
        let encoded = try! JSONEncoder().encode(layout)
        var restored = try! JSONDecoder().decode(DocumentLayout.self, from: encoded)
        precondition(restored == layout)
        restored.first.ids += ["one", "missing"]
        restored.fraction = 3
        restored.restore(available: ["two", "one"])
        precondition(restored.all == ["one", "two"] && restored.fraction == 0.75)
        restored.merge()
        precondition(restored.selected == "two" && restored.second.ids.isEmpty)
        restored.close("two")
        precondition(restored.selected == "one")
    }
}

import SwiftUI

// Keep native selection and marked text until the input method commits.
@MainActor
struct FormEditor {
    let id: Int64
    let text: String
    let label: String
    @Binding var focus: Int64?
    var hint = ""
    var submit: ((String) -> Void)? = nil
    let changed: (String) -> Void

    @MainActor
    class Coordinator: NSObject {
        var parent: FormEditor
        private var lastCommitted: String
        init(_ parent: FormEditor) {
            self.parent = parent
            lastCommitted = parent.text
        }

        func synchronize(_ next: FormEditor) {
            parent = next
            lastCommitted = next.text
        }

        func editing(_ active: Bool) {
            if active { parent.focus = parent.id }
            else if parent.focus == parent.id { parent.focus = nil }
        }

        func commit(_ text: String) {
            guard lastCommitted != text else { return }
            lastCommitted = text
            parent.changed(text)
        }
    }
    func makeCoordinator() -> Coordinator { Coordinator(self) }
}

#if os(macOS)
// A hosting view can make each representable a separate key loop. Keep
// the fields ordered by the current native hierarchy across keyed inserts.
private final class FormTextField: NSTextField, AppleFieldTraversal {
    func moveFocus(_ step: Int) -> Bool {
        guard let window, let root = window.contentView else { return false }
        var fields = [FormTextField]()
        func collect(_ view: NSView) {
            guard !view.isHidden else { return }
            if let field = view as? FormTextField {
                if field.isEnabled && field.isEditable { fields.append(field) }
            } else {
                for child in view.subviews { collect(child) }
            }
        }
        collect(root)
        guard let index = fields.firstIndex(of: self), fields.indices.contains(index + step) else {
            return false
        }
        return window.makeFirstResponder(fields[index + step])
    }
}

extension FormEditor.Coordinator: NSTextFieldDelegate {
    func control(_ control: NSControl, textView: NSTextView, doCommandBy selector: Selector) -> Bool {
        guard control.isEnabled, !textView.hasMarkedText() else { return false }
        if selector == #selector(NSResponder.insertNewline(_:)), let submit = parent.submit {
            let value = textView.string
            commit(value)
            submit(value)
            return true
        }
        guard let field = control as? AppleFieldTraversal else { return false }
        if selector == #selector(NSResponder.insertTab(_:)) { return field.moveFocus(1) }
        if selector == #selector(NSResponder.insertBacktab(_:)) { return field.moveFocus(-1) }
        return false
    }
    func controlTextDidBeginEditing(_ note: Notification) { editing(true) }
    func controlTextDidEndEditing(_ note: Notification) {
        if let field = note.object as? NSTextField { commit(field.stringValue) }
        editing(false)
    }
    func controlTextDidChange(_ note: Notification) {
        guard let field = note.object as? NSTextField,
              (field.currentEditor() as? NSTextView)?.hasMarkedText() != true else { return }
        commit(field.stringValue)
    }
}

extension FormEditor: NSViewRepresentable {
    func makeNSView(context: Context) -> NSTextField {
        let field = FormTextField(string: text)
        field.delegate = context.coordinator
        field.isBordered = false
        field.focusRingType = .none
        field.drawsBackground = false
        field.lineBreakMode = .byTruncatingTail
        field.setContentCompressionResistancePriority(.defaultLow, for: .horizontal)
        return field
    }

    func updateNSView(_ field: NSTextField, context: Context) {
        context.coordinator.synchronize(self)
        field.isEnabled = context.environment.isEnabled
        field.setAccessibilityLabel(label)
        field.setAccessibilityHelp(hint.isEmpty ? nil : hint)
        field.placeholderString = label
        if field.stringValue != text, (field.currentEditor() as? NSTextView)?.hasMarkedText() != true {
            field.stringValue = text
        }
        if focus == id && field.currentEditor() == nil {
            DispatchQueue.main.async { [weak field] in
                guard let field, field.isEnabled, focus == id else { return }
                field.window?.makeFirstResponder(field)
            }
        }
    }
}
#else
extension FormEditor.Coordinator: UITextFieldDelegate {
    @objc func edit(_ field: UITextField) {
        guard field.markedTextRange == nil else { return }
        commit(field.text ?? "")
    }
    func textFieldDidBeginEditing(_ field: UITextField) { editing(true) }
    func textFieldDidEndEditing(_ field: UITextField) { edit(field); editing(false) }
    func textFieldShouldReturn(_ field: UITextField) -> Bool {
        guard field.isEnabled, field.markedTextRange == nil else { return false }
        let value = field.text ?? ""
        commit(value)
        parent.submit?(value)
        field.resignFirstResponder()
        return true
    }
}

extension FormEditor: UIViewRepresentable {
    func makeUIView(context: Context) -> UITextField {
        let field = UITextField()
        field.delegate = context.coordinator
        field.font = .preferredFont(forTextStyle: .body)
        field.adjustsFontForContentSizeCategory = true
        field.setContentCompressionResistancePriority(.defaultLow, for: .horizontal)
        field.addTarget(context.coordinator, action: #selector(Coordinator.edit(_:)), for: .editingChanged)
        return field
    }

    func updateUIView(_ field: UITextField, context: Context) {
        context.coordinator.synchronize(self)
        field.isEnabled = context.environment.isEnabled
        field.placeholder = label
        field.accessibilityLabel = label
        field.accessibilityHint = hint.isEmpty ? nil : hint
        if field.markedTextRange == nil && field.text != text { field.text = text }
        if focus == id && !field.isFirstResponder {
            DispatchQueue.main.async { [weak field] in
                if focus == id, field?.isEnabled == true { field?.becomeFirstResponder() }
            }
        }
    }
}
#endif

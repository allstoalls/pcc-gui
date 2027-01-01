import SwiftUI

// Keep native selection and marked text until the input method commits.
@MainActor
struct FormEditor {
    let id: Int64
    let text: String
    let label: String
    @Binding var focus: Int64?
    let changed: (String) -> Void

    @MainActor
    class Coordinator: NSObject {
        var parent: FormEditor
        init(_ parent: FormEditor) { self.parent = parent }

        func editing(_ active: Bool) {
            if active { parent.focus = parent.id }
            else if parent.focus == parent.id { parent.focus = nil }
        }

        func commit(_ text: String) {
            if parent.text != text { parent.changed(text) }
        }
    }
    func makeCoordinator() -> Coordinator { Coordinator(self) }
}

#if os(macOS)
extension FormEditor.Coordinator: NSTextFieldDelegate {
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
        let field = NSTextField(string: text)
        field.delegate = context.coordinator
        field.isBordered = false
        field.focusRingType = .none
        field.drawsBackground = false
        field.lineBreakMode = .byTruncatingTail
        field.setContentCompressionResistancePriority(.defaultLow, for: .horizontal)
        return field
    }

    func updateNSView(_ field: NSTextField, context: Context) {
        context.coordinator.parent = self
        field.setAccessibilityLabel(label)
        field.placeholderString = label
        if field.stringValue != text, (field.currentEditor() as? NSTextView)?.hasMarkedText() != true {
            field.stringValue = text
        }
        if focus == id && field.currentEditor() == nil {
            DispatchQueue.main.async { [weak field] in
                guard let field, focus == id else { return }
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
        context.coordinator.parent = self
        field.placeholder = label
        field.accessibilityLabel = label
        if field.markedTextRange == nil && field.text != text { field.text = text }
        if focus == id && !field.isFirstResponder {
            DispatchQueue.main.async { [weak field] in
                if focus == id { field?.becomeFirstResponder() }
            }
        }
    }
}
#endif

import Foundation

// Link this as the native host for examples/kernel_surfaces/focus_form.py.
// Drive the real Python callback, node storage, revision checks and renderer.
@MainActor
@_cdecl("pcc_surface_present_v2")
public func checkForm(_ config: UnsafeRawPointer) -> Int32 {
    let handle = config.load(as: Int64.self)
    let dispatch = config.load(fromByteOffset: 8, as: FormDispatch.self)
    let app = FormSurface(handle: handle, dispatch: dispatch)
    app.send(-1, 0)
    let rows = app.tree.ordered
    guard rows.count == 8, app.changed == 8 else { return 11 }
    let field = rows[3].id, summary = rows[4].id, bar = rows[5].id, button = rows[6].id
    app.send(field, 2, "学习 Python")
    guard app.changed == 2, app.tree.rows[summary]?.text == "学习 Python · 0 of 4" else { return 12 }
    for count in 1...4 {
        app.send(button, 1)
        guard app.changed == (count == 4 ? 3 : 2),
              app.tree.rows[bar]?.text == String(count * 25) else { return 13 }
    }
    app.send(button, 1)
    guard app.changed == 0, app.tree.revision == 7 else { return 14 }
    app.send(rows[7].id, 1)
    guard app.tree.rows[bar]?.text == "0", app.tree.rows[field]?.text == "学习 Python" else { return 15 }
    let stale = FormSurface(handle: handle, dispatch: dispatch)
    stale.send(-1, 0)
    guard stale.error != nil, stale.tree.revision == 0 else { return 16 }
    var create: [Int64] = [handle, 0, -1, 3, 0, 0, 0, 0]
    guard create.withUnsafeMutableBytes({ dispatch($0.baseAddress!) }) == 0,
          create[0] > 0, create[0] != handle else { return 17 }
    let other = FormSurface(handle: create[0], dispatch: dispatch)
    other.send(-1, 0)
    guard other.tree.ordered.count == 8, other.tree.ordered[3].text == "Learn Python" else { return 18 }
    create[3] = 4
    guard create.withUnsafeMutableBytes({ dispatch($0.baseAddress!) }) == 0,
          create.withUnsafeMutableBytes({ dispatch($0.baseAddress!) }) < 0 else { return 19 }
    app.send(button, 1)
    guard app.tree.rows[bar]?.text == "25", app.tree.rows[field]?.text == "学习 Python" else { return 20 }
    print("Native form passed", app.tree.revision, app.changed)
    return 0
}

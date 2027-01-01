# Build an Apple app

Use an Apple silicon Mac, full Xcode and sibling checkouts of
[pcc](https://github.com/allstoalls/pcc) and [pcc-gui](https://github.com/allstoalls/pcc-gui).
Read the repository instructions. Identify the actual compiler checkout,
existing archive, target triple and Python version. Use a fresh output path.

The installed skills are portable. Resolve paths on the current machine.
Set `PCC_GUI_ROOT` and `APP_ROOT` to absolute paths. Check the toolchain
before packaging. The CLI can compile an engine and package it in one step.

```sh
cd "$PCC_GUI_ROOT"
xcrun --find swiftc
env -u LC_ALL uv run python -c 'import pcc; print(pcc.__file__)'
env -u LC_ALL uv run python tools/package_apple.py --help
```

The archive is target-specific. Point `PCC_RUNTIME_ARCHIVE` at the matching
`libpy_runtime_pcc_py.a` with its adjacent manifest and symbol inventory.
The compiler verifies the target, sources and build settings. Follow the
compiler project's provisioning rules. Reuse a verified archive or obtain
one from the build coordinator. If a build is authorized, use the owning
[archive builder](https://github.com/allstoalls/pcc/blob/main/scripts/build_runtime_archive.py).
Never disguise a mismatch by changing a manifest.

| Packager target | PCC runtime | Minimum application platform |
| --- | --- | --- |
| mac | arm64-apple-darwin | macOS 14 |
| simulator | arm64-apple-ios17.0-simulator | iOS Simulator 17 |
| device | arm64-apple-ios17.0 | iOS 17 |

Set `TARGET` to `mac` or `simulator`, `BUNDLE_ID` to a unique reverse-DNS
identifier, and `OUT` to the new absolute .app path. Choose a different
archive and destination for each target.

```sh
env -u LC_ALL uv run python tools/package_apple.py \
  --target "$TARGET" --identifier "$BUNDLE_ID" \
  --entry "$APP_ROOT/main.py" --out "$OUT"
codesign --verify --deep --strict "$OUT"
```

For Mac, launch the built bundle. For a simulator choose a booted iPhone
UDID and ensure the identifier belongs to this test app.

```sh
xcrun simctl list devices booted
xcrun simctl install "$UDID" "$OUT"
xcrun simctl launch "$UDID" "$BUNDLE_ID"
```

For physical hardware inspect the packager's identity, provisioning profile
and entitlement parameters. Report signing, installation and execution
separately. An ad hoc signature cannot establish a device run. The packager
uses host pcc0 with the self backend for Python and Xcode for the Swift
host. An app bundle alone does not establish a native pcc1 bootstrap.

## Troubleshooting

- Missing callback symbol. Check the actual entry point, module-level
  native host import and the compiler's search path for `pcc_gui_apple`.
- Missing framework. Launch the app bundle with its matching PCCSurface
  framework and check both signatures.
- Surface failure. Reduce the form to the failing control. Check stable
  keys, selected ids, nonempty labels, display revision and the 1 MiB
  scene and batch limits. Keep large files out of control metadata.
- Frozen UI. Check for blocking handlers, worker calls into UI state,
  callbacks after retirement and an uninterruptible native dependency.

# dsl-plugin-development

Use this guide when modifying the Designer plugin.

## Boundaries

- Keep lexer, parser, semantic analysis, and Graph IR logic in Rust.
- Keep Designer API calls and PySide6 widgets in Python.
- `compiler.py` may only load the `dsl_compiler` extension; never evaluate DSL
  source with `eval` or `exec`.
- Keep all Graph API mutations on Designer's main thread. Pure Rust compilation
  may later move to a worker, but node creation and UI updates must return to
  the main thread.

## Graph lifecycle

- Preserve the graph-scoped managed Frame contract in `source_storage.py`.
- Save current source before compile and retain the last successful source and
  Graph IR for inspection.
- Mark generated nodes with the DSL description marker and delete only nodes
  recognized by that marker or known DSL definitions.
- Lower into a replacement set first; on any validation, layout, or Designer
  error, remove only newly created nodes and leave the previous graph intact.
- Keep source Frame updates and duplicate cleanup limited to plugin-owned Frames.

## Compatibility and diagnostics

Use `DesignerApi.compatibility_report()` at startup. Missing version-sensitive
APIs should produce a console diagnostic and disable only the DSL toolbar
registration, not crash Designer. Lowering errors must retain their `DSL3001`
family code and surface through the editor diagnostics panel.

## Help synchronization

- Every new public built-in must be added to `help_content.py` with Chinese and English signatures, descriptions, and a minimal example so it appears in Supported functions and hover help.
- Update the Syntax reference when a function changes language constraints or evaluation semantics.
- Add matching source and packaged `.dsl` examples plus an `EXAMPLE_TITLES` entry when the feature benefits from an executable example.
- Built-in signatures flow into the Agent context from Rust metadata. When a function adds side effects, literal-only arguments, or special evaluation order, also update the Agent contract in `editor.py` and `docs/AGENT.md`.
- Regenerate built-in documentation and keep help-completeness tests passing; a compiler built-in without help content is incomplete.

## Verification and release

Run Python host tests and Rust tests before an integration smoke test. Check
`cargo fmt --check` and Python syntax compilation. Build with
`scripts/build-native.ps1`; package with `scripts/package-plugin.ps1`.
Install only the generated `.sdplugin` and verify its SHA-256 from
`dist/SHA256SUMS.txt`. The package must contain forward-slash ZIP entries, the
native `.pyd`, and no `__pycache__`, `.pyc`, tests, or internal skills.

See `docs/PLUGIN_DEVELOPMENT.md` for the full pipeline and API boundaries.

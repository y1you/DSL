"""External entry point for the packaged DSL graph layout debugger."""

from pathlib import Path
import sys


ROOT = Path(__file__).resolve().parents[1]
PACKAGE_ROOT = ROOT / "designer_plugin" / "DSL"
if str(PACKAGE_ROOT) not in sys.path:
    sys.path.insert(0, str(PACKAGE_ROOT))

from DSL.layout_debug import main  # noqa: E402


if __name__ == "__main__":
    main()

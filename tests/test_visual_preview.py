"""Preview host resolution fails closed when a graph is ambiguous."""

from __future__ import annotations

from pathlib import Path
import sys
import unittest
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "designer_plugin" / "DSL"))

from DSL.visual_preview import _find_hosts  # noqa: E402


class _Graph:
    def __init__(self, name, nodes=()):
        self.name = name
        self.nodes = tuple(nodes)
        self.mHandle = name

    def getClassName(self): return "SDSBSCompGraph" if self.name.startswith("root") else "SDSBSFunctionGraph"
    def getNodes(self): return self.nodes
    def getChildrenResources(self, _recursive): return self.nodes


class _Node:
    def __init__(self, child): self.child = child
    def getDefinition(self): return self
    def getId(self): return "sbs::compositing::pixelprocessor"
    def getProperties(self, category): return (_Prop(),) if category == "Input" else ()
    def getPropertyGraph(self, _prop): return self.child
    def getReferencedResource(self): return None


class _Prop:
    def getId(self): return "perpixel"


class PreviewHostTests(unittest.TestCase):
    def test_resolves_one_marked_function_to_its_outer_host(self):
        child = _Graph("child")
        host = _Node(child)
        root = _Graph("root-a", (host,))
        package = _Graph("package", (root,))
        with patch("DSL.visual_preview.read_key", side_effect=lambda graph: "marker:target" if graph is child else None):
            self.assertEqual(_find_hosts(package, "marker:target", ("Input", "Output")), [(root, host)])

    def test_preserves_two_host_matches_for_caller_to_reject(self):
        one = _Graph("child-one")
        two = _Graph("child-two")
        first, second = _Node(one), _Node(two)
        root = _Graph("root-a", (first, second))
        package = _Graph("package", (root,))
        with patch("DSL.visual_preview.read_key", return_value="marker:target"):
            self.assertEqual(len(_find_hosts(package, "marker:target", ("Input",))), 2)


if __name__ == "__main__":
    unittest.main()

"""aihub.py's request handlers have a local variable called `remote` (a peer to proxy to), which
hides a module of the same name inside them: /api/state and /api/projects crashed with
"'NoneType' object has no attribute 'viewer'" on 28 Nov. The module goes by `remote_links`."""
import ast
import pathlib
import unittest

SRC = (pathlib.Path(__file__).resolve().parent.parent / "aihub.py").read_text()


class RemoteModuleName(unittest.TestCase):
    def test_imported_as_remote_links(self):
        self.assertIn("import remote as remote_links", SRC)

    def test_no_function_uses_remote_as_the_module(self):
        for node in ast.walk(ast.parse(SRC)):
            if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name) and node.value.id == "remote":
                self.fail(f"line {node.lineno}: remote.{node.attr} (use remote_links.{node.attr})")


if __name__ == "__main__":
    unittest.main()

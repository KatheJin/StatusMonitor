"""Smoke-build exactly the Python source list used by the desktop packager."""
import ast
from contextlib import closing
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import unittest

from demo.offline.archive import add, create


class Manifest(unittest.TestCase):
    def test_offline_desktop_sources(self):
        root = Path(__file__).resolve().parents[1]
        config = ast.parse((root/"desktop/build.py").read_bytes())
        modules = next(ast.literal_eval(node.value) for node in config.body
                       if isinstance(node, ast.Assign) and node.targets[0].id == "MODULES")
        with tempfile.TemporaryDirectory() as tmp:
            self.assertFalse(any(package.startswith("demo") for package in modules))
            for package, items in modules.items():
                folder = Path(tmp)/package
                folder.mkdir()
                for name in items.split():
                    shutil.copyfile(root/package/(name+".py"), folder/(name+".py"))
            path = Path(tmp)/"series.db"
            create(path)
            with closing(sqlite3.connect(path)) as db, db:
                add(db)
            child = subprocess.run([sys.executable, "-I", "-B", "-S", "-c", SMOKE],
                                   cwd=tmp, timeout=10, capture_output=True)
            self.assertEqual(child.returncode, 0, child.stderr.decode(errors="replace"))


SMOKE = """
import sys, os
sys.path.insert(0, os.getcwd())
from desktop.history_read import Archive
from desktop.history_compare import contrast, daily, around
from desktop.history_stdio import tools
assert len(tools()) == 6
from pathlib import Path
a=Archive(Path.cwd()/'series.db')
assert a.summary(a.select('0'*31+'1'))['pair']['rounds']==4
assert not set(sys.modules) & {'desktop.monitor','reporting.agent','socket','mcp','openai'}
from desktop.diagnosis import analyze
s = a.select('0'*31+'1')
result = analyze(a.path, dict(question='when', key='0'*31+'1', start=s.origin, end=s.stop))
assert result['state'] == 'success' and result['facts'][1]['groups'][0]['rounds'] == 4
assert not set(sys.modules) & {'desktop.monitor','reporting.agent.responses_fixture','mcp','openai','httpx'}
assert not any(name.startswith('demo.model_eval') for name in sys.modules)
"""

"""The launcher must refuse stale native ownership or controller dependencies."""
import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"tools/poopreign"))
from validate_native_package import validate
from native_encounters import digest


class Preflight(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name)
        self.file=self.root/"data/poopreign/native_manifest.json";self.file.parent.mkdir(parents=True)
        source=self.root/"bosses/Fixture/boss.json";source.parent.mkdir(parents=True);source.write_text("{}")
        installed=self.root/"mod/event/fixture.emevd.dcx";installed.parent.mkdir(parents=True);installed.write_bytes(b"native events")
        for model in ("c1","c2"):
            for suffix in (".chrbnd.dcx",".anibnd.dcx",".behbnd.dcx","_h.texbnd.dcx"):
                p=self.root/"mod/chr"/(model+suffix);p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(b"bundled character"*2)
        self.manifest=dict(installed=True,registry_files={"bosses/Fixture/boss.json":digest(source)},
            package_files={"mod/event/fixture.emevd.dcx":digest(installed)},encounters=[dict(members=[dict(registry="parent")])],
            controller_eligibility={"parent":dict(controller_loaded=True,model="c1",dependencies=["child"]),
                                    "child":dict(controller_loaded=True,model="c2",dependencies=[])})

    def check(self):
        self.file.write_text(json.dumps(self.manifest))
        return validate(self.root,export=False)

    def test_valid_complete_package(self):self.assertEqual(self.check(),[])

    def test_incomplete_summon_dependency_blocks_launch(self):
        self.manifest["controller_eligibility"]["child"]["controller_loaded"]=False
        self.assertIn("No functional combat controller: child",self.check())

    def test_changed_source_or_owned_file_blocks_launch_without_rewriting(self):
        native=self.root/"mod/event/fixture.emevd.dcx"
        native.write_bytes(b"owner edit")
        (self.root/"bosses/Fixture/boss.json").write_text('{"controller":"changed"}')
        errors=self.check()
        self.assertIn("Missing or changed: mod/event/fixture.emevd.dcx",errors)
        self.assertIn("Missing or changed: bosses/Fixture/boss.json",errors)
        self.assertEqual(native.read_bytes(),b"owner edit")


if __name__=="__main__":unittest.main()

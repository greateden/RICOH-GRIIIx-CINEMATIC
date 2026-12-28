"""Negative tests for the read-only GR IIIx bench. No SD card, device or output files."""
from pathlib import Path
import unittest
from grlab.reader import GR3X, GR4, inspect, read_file
from grlab.video171 import (BIAS, ND, VIDEO, loc, apply_group, experiment, movie_only,
                      compare_ranges, check_links, assemble, preflight)
from grlab.bench import observe


INPUTS = Path(__file__).resolve().parents[1] / "local" / "inputs"
iii = INPUTS / "gr3x_v171.zip"
iv = INPUTS / "gr4_v121.zip"


class Regression(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.s,_=inspect(iii,GR3X)
        cls.v,_=experiment(cls.s)
        cls.code=movie_only()
        cls.g=apply_group(cls.s,cls.v,ND,cls.code)

    def test_reversed_inputs(self):
        for path,model in [(iii,GR4),(iv,GR3X)]:
            with self.assertRaisesRegex(ValueError,"Unexpected member"):
                read_file(path,model)

    def test_reject_nonstock(self):
        with self.assertRaisesRegex(ValueError,"Only GR IIIx"):
            preflight(self.v)
        with self.assertRaises(ValueError):
            preflight(self.s[:-4])

    def test_collision_in_each_nd_region(self):
        for name in ND:
            v=bytearray(self.v)
            v[loc(name)-BIAS]^=1
            with self.assertRaisesRegex(ValueError,"Collision"):
                apply_group(self.s,v,ND,self.code)

    def test_bad_or_missing_baseline(self):
        with self.assertRaisesRegex(ValueError,"video base"):
            apply_group(self.s,self.s,ND,self.code)
        with self.assertRaisesRegex(ValueError,"untouched"):
            apply_group(self.s,self.v,VIDEO,self.code)

    def test_do_not_apply_twice(self):
        with self.assertRaisesRegex(ValueError,"Collision"):
            apply_group(self.s,self.g,ND,self.code)

    def test_legacy_table_refused(self):
        with self.assertRaisesRegex(ValueError,"fingerprint"):
            apply_group(self.s,self.v,ND,assemble(160))

    def test_broken_call(self):
        x=bytearray(self.g)
        x[loc('nd_get_site')-BIAS]^=1
        with self.assertRaisesRegex(ValueError,"Unexpected call"):
            check_links(x)

    def test_unrelated_change_detected(self):
        x=bytearray(self.g)
        x[-5]^=1
        with self.assertRaisesRegex(ValueError,"Stray change"):
            compare_ranges(self.v,x,ND,self.code)
        x=bytearray(self.v)
        x[-5]^=1
        with self.assertRaisesRegex(ValueError,"Unrecognised ND input"):
            apply_group(self.s,x,ND,self.code)

    def test_return_to_stills(self):
        for fixed in (True,False):
            before=0
            for movie,selection in [(1,1),(1,2),(1,1),(0,2)]:
                choice=dict(fixed=fixed,movie=movie,setting=selection,saved=0,current=before)
                got=observe(self.g,**choice)
                if movie:
                    self.assertEqual(got,(int(selection==1),1))
                else:
                    self.assertEqual(got,observe(self.s,**choice))
                # The test, not a device, acknowledges the preceding request.
                before=got[0]

    def test_unknown_movie_flag(self):
        for path in (True,False):
            for flag in (2,255):
                case=dict(fixed=path,movie=flag,setting=1,saved=0,current=0)
                self.assertEqual(observe(self.g,**case),observe(self.s,**case))

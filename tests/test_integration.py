"""Extra tests that do not require a device. Use the original stock zip files."""
import unittest
from pathlib import Path
from grlab.reader import inspect,GR3X,GR4
from grlab.imaging import View, ImageTest, SITE, TEMP
from grlab.recipes import build,CM3,MA3,Plan,END
from grlab.logv2 import generate,decoder
from grlab.liveview import byte_count,mode_check
from grlab.budget import backlog
from grlab.checks import check_selector,check_color
from grlab.video171 import loc


INPUTS = Path(__file__).resolve().parents[1] / "local" / "inputs"
iii = INPUTS / "gr3x_v171.zip"
iv = INPUTS / "gr4_v121.zip"


class Checks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.u=View(inspect(iii,GR3X)[0],'IIIx')
        cls.v=View(inspect(iv,GR4)[0],'IV')
        cls.log=generate(cls.u)
        cls.layout,cls.rgb,cls.ep,cls.n,cls.m=build(cls.u,cls.v,cls.log)
        cls.z=View(cls.layout.apply(cls.u.image),'IIIx')

    def test_substitution_twice(self):
        with self.assertRaises(ValueError):self.layout.apply(self.z.image)

    def test_reserved_region(self):
        p=Plan(self.u)
        with self.assertRaises(ValueError):p.add(bytes(8192),'over')

    def test_no_overlap_manual(self):
        p=Plan(self.u);p.put(loc('manual'),bytes(4),'bad')
        with self.assertRaisesRegex(ValueError,'Video overlap'):p.apply(self.u.image)

    def test_curve_overlap(self):
        p=Plan(self.u)
        p.put(SITE,bytes(4),'A');p.put(SITE,bytes(4),'B')
        with self.assertRaisesRegex(ValueError,'Overlap'):p.apply(self.u.image)

    def test_preserve_other_tables(self):
        for s in set(range(24))-{12,18,19,22,23}:
            for tab in (MA3,CM3):
                self.assertEqual(self.z.w(tab+4*s),self.u.w(tab+4*s))

    def test_bad_curve(self):
        b=bytearray(self.z.image);b[self.z.offset(self.rgb[2][0])]^=1
        with self.assertRaisesRegex(ValueError,'RGB'):
            check_selector(View(b,'IIIx'),self.rgb,self.ep,self.n,self.m,self.log)

    def test_bad_parameters(self):
        b=bytearray(self.z.image)
        b[self.z.offset(self.z.w(self.z.w(self.z.w(MA3+18*4)+8)+16))]^=1
        with self.assertRaisesRegex(ValueError,'MA fetch'):
            check_color(View(b,'IIIx'),self.v,self.m)

    def test_decoder(self):
        for standard in (False,True):
            arr=[decoder(self.log,x/4096,standard) for x in range(4097)]
            self.assertEqual(arr,sorted(arr))
            self.assertAlmostEqual(arr[0],0)
            self.assertAlmostEqual(arr[-1],1)
        self.assertAlmostEqual(decoder(self.log,self.log[3]['mid_gray'],True),.46,places=4)

    def test_guard(self):
        t=ImageTest(self.u,[(SITE,SITE+4)])
        with self.assertRaisesRegex(ValueError,'control flow'):t.run(SITE+8)
        with self.assertRaisesRegex(ValueError,'store'):t.write(SITE,4,0)

    def test_bayer(self):
        for w in (1080,1200,1500,1920,2000):
            self.assertEqual(byte_count(self.u,5,w),3*w//2)
            for mode in (6,8):self.assertEqual(byte_count(self.u,mode,w),2*w)
            self.assertIsNone(byte_count(self.u,4,w))
        self.assertNotIn('18',mode_check(self.u))

    def test_stall(self):
        self.assertEqual(backlog(1440000,57,pause_ms=100),(4.335,0))
        self.assertAlmostEqual(backlog(3110400,57)[1],1058.976)

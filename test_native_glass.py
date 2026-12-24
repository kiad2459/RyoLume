import unittest
from native_glass import backdrop_mode
class NativeGlassTests(unittest.TestCase):
    def test_native_policy(self):
        for (source,m,b),expected in {
            ("default",0,0):"clear",("default",6,50):"clear",("default",6,100):"acrylic",
            ("default",52,50):"acrylic",("default",52,0):"clear",
            ("default",100,100):"opaque",("global",6,100):"opaque",("split",52,50):"opaque",
        }.items():self.assertEqual(backdrop_mode(source,m,b),expected)
    def test_acrylic_independent_of_opacity(self):
        for n in (0,1,6,25,50,75,99):
            self.assertEqual(backdrop_mode("default",n,50,True),"acrylic")
            self.assertEqual(backdrop_mode("default",n,50,False),"clear")
        self.assertEqual(backdrop_mode("default",100,50,True),"opaque")
    def test_invalid(self):
        for vals in [("bad",0,0),("default",-1,0),("default",0,101),("default",True,0),("default",0,float("nan"))]:
            with self.assertRaises(ValueError):backdrop_mode(*vals)

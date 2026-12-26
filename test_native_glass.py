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

class NativeCompositionTests(unittest.TestCase):
    class FakeDwm:
        def __init__(self, failed_attributes=(), failed_margins=()):
            self.attributes=[]; self.margins=[]
            self.failed_attributes=failed_attributes; self.failed_margins=failed_margins
        def DwmSetWindowAttribute(self, hwnd, attr, arg, size):
            self.attributes.append((attr,arg._obj.value))
            return -1 if attr in self.failed_attributes else 0
        def DwmExtendFrameIntoClientArea(self, hwnd, arg):
            value=arg._obj.left; self.margins.append(value)
            return -1 if value in self.failed_margins else 0

    def test_clear_and_opaque_reset_native_frame(self):
        from native_glass import _apply
        dwm=self.FakeDwm()
        self.assertEqual(_apply(11,"clear",True,dwm),{"mode":"clear"})
        self.assertIn((20,1),dwm.attributes); self.assertIn((38,1),dwm.attributes); self.assertIn((34,-2),dwm.attributes)
        self.assertEqual(dwm.margins,[-1])
        self.assertEqual(_apply(11,"opaque",False,dwm),{"mode":"opaque"})
        self.assertEqual(dwm.margins,[-1,0]); self.assertIn((20,0),dwm.attributes); self.assertIn((34,-1),dwm.attributes)

    def test_acrylic_falls_back_to_clear_then_readable_opaque(self):
        from native_glass import _apply
        dwm=self.FakeDwm(failed_attributes=(38,))
        self.assertEqual(_apply(11,"acrylic",True,dwm),{"mode":"clear","fallback":True})
        self.assertEqual(dwm.margins,[-1]); self.assertIn((17,0),dwm.attributes)
        dwm=self.FakeDwm(failed_margins=(-1,))
        self.assertEqual(_apply(11,"clear",False,dwm),{"mode":"opaque","fallback":True})
        self.assertEqual(dwm.margins,[-1,0])

    def test_acrylic_uses_verified_system_glass(self):
        from native_glass import _apply
        dwm=self.FakeDwm()
        self.assertEqual(_apply(11,"acrylic",False,dwm),{"mode":"acrylic"})
        self.assertEqual(dwm.attributes,[(20,0),(34,-2),(17,1),(38,3)])
        self.assertEqual(dwm.margins,[-1])

class NativeDwmIsolationTests(unittest.TestCase):
    @unittest.skipUnless(__import__("sys").platform == "win32", "Windows DWM ABI")
    def test_glass_does_not_mutate_other_window_library_abi(self):
        import ctypes
        from native_glass import apply_native_material
        shared=ctypes.windll.dwmapi.DwmExtendFrameIntoClientArea
        before=shared.argtypes
        try:
            # A deliberate invalid HWND prevents changing any actual window.
            apply_native_material(1,"clear")
            self.assertEqual(shared.argtypes,before)
        finally:
            shared.argtypes=before

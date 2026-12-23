import unittest
from platform_adapter import fit_startup_bounds

class BoundsTests(unittest.TestCase):
    def test_startup_fits_small_offcenter_monitors(self):
        self.assertEqual(fit_startup_bounds((0,0,800,600),(1120,760),(700,520)),(0,0,800,600))
        self.assertEqual(fit_startup_bounds((-1920,30,1920,1000),(1120,760),(700,520)),(-1520,150,1120,760))
        left,top,w,h=fit_startup_bounds((0,0,1001,801),(1120,760),(700,520))
        self.assertEqual((left,top,w,h),(0,20,1001,760))
        self.assertLessEqual(abs(2*top+h-801),1)

"""Locate the right-aligned swatch without depending on card position or color."""
import unittest
from checks import find_swatches


class SwatchEvidence(unittest.TestCase):
    def test_rounded_bordered_swatch_changes_run_width(self):
        rows=[bytearray([31,31,31]*700) for _ in range(200)]
        for y in range(120,142):
            inset=3 if y in (120,141) else 1 if y in (121,122,139,140) else 0
            left,right=529+inset,559-inset
            rows[y][left*3:right*3]=bytes([68,68,68])*(right-left)
        points=find_swatches(700,200,3,rows,0,0,1)
        self.assertEqual(len(points),1)
        self.assertTrue(120<points[0][1]<142)

    def test_swatches_move_with_tabs_and_right_aligned_rows(self):
        for scale in (1,2):
            for left in (30,220,580):
                width,height=700*scale,240*scale
                rows=[bytearray([31,31,31]*width) for _ in range(height)]
                for y in range(120*scale,144*scale):
                    rows[y][left*scale*3:(left+32)*scale*3]=bytes([59,164,203])*32*scale
                points=find_swatches(width,height,3,rows,0,0,scale)
                self.assertEqual(len(points),1)
                x,y=points[0]
                self.assertTrue(left*scale<x<(left+32)*scale)
                self.assertTrue(120*scale<y<144*scale)

    def test_background_and_wide_controls_do_not_count_as_swatch(self):
        rows=[bytearray([31,31,31]*400) for _ in range(180)]
        for y in range(80,104):rows[y][100*3:250*3]=bytes([60,60,60])*150
        self.assertEqual(find_swatches(400,180,3,rows,0,0,1),[])


if __name__=='__main__':unittest.main()

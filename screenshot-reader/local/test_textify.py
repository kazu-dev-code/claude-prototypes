import unittest

from textify import to_text


def line(x, y, w, h, s, order, kind="本文", conf=.9):
    return f'<LINE TYPE="{kind}" X="{x}" Y="{y}" WIDTH="{w}" HEIGHT="{h}" CONF="{conf}" ORDER="{order}" STRING="{s}"/>'


def page(*blocks):
    return '<PAGE WIDTH="1000" HEIGHT="2000">' + "".join(f"<TEXTBLOCK>{b}</TEXTBLOCK>" for b in blocks) + "</PAGE>"


class Test(unittest.TestCase):
    def test_vertical_page(self):
        text = to_text(page(
            line(40, 30, 100, 40, "9:41", 0), line(400, 120, 200, 30, "吾輩は猫である", 1),
            line(800, 340, 40, 1200, "吾輩は猫である。名前は", 2) + line(845, 400, 15, 60, "わがはい", 3)
            + line(720, 300, 40, 400, "まだ無い。", 4) + line(640, 340, 40, 1240, "どこで生れたかとんと", 5)
            + line(640, 340, 40, 1240, "どこで生れたかとんと", 6, conf=.3) + line(560, 300, 40, 1280, "見当がつかぬ。何でも薄", 7),
            line(40, 1900, 120, 30, "12ページ", 8)))
        self.assertEqual(text, "吾輩は猫である。名前はまだ無い。\nどこで生れたかとんと見当がつかぬ。何でも薄")

    def test_horizontal_page(self):
        text = to_text(page(line(40, 30, 100, 40, "9:41", 0),
                            line(100, 300, 800, 40, "これは横書きの文章で、", 1) + line(100, 360, 300, 40, "続きです。", 2)
                            + line(140, 420, 760, 40, "次の段落が始まります。", 3)))
        self.assertEqual(text, "これは横書きの文章で、続きです。\n次の段落が始まります。")

    def test_blank(self):
        self.assertEqual(to_text(page()), "")


if __name__ == "__main__":
    unittest.main()

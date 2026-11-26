from django.test import SimpleTestCase

from sop import text


class SanitizeTests(SimpleTestCase):
    def test_scripts_and_event_handlers_are_removed(self):
        out = text.sanitize('<p onclick="x()">Hi</p><script>alert(1)</script><img src=x onerror=alert(1)>')
        self.assertEqual(out, "<p>Hi</p>")

    def test_style_and_iframe_content_dropped(self):
        out = text.sanitize("<style>p{color:red}</style><iframe>bad</iframe><p>ok</p>")
        self.assertEqual(out, "<p>ok</p>")

    def test_javascript_links_are_dropped_but_text_kept(self):
        out = text.sanitize('<a href="javascript:alert(1)">click</a>')
        self.assertNotIn("javascript", out)
        self.assertIn("click", out)

    def test_obfuscated_javascript_link_is_dropped(self):
        out = text.sanitize('<a href="  JaVa\tScRiPt:alert(1)">x</a>')
        self.assertNotIn("href", out)

    def test_https_and_mailto_links_kept(self):
        out = text.sanitize('<a href="https://example.com/a?b=1&c=2">x</a><a href="mailto:a@b.co">m</a>')
        self.assertIn('href="https://example.com/a?b=1&amp;c=2"', out)
        self.assertIn('href="mailto:a@b.co"', out)
        self.assertIn('rel="noopener noreferrer"', out)

    def test_text_is_escaped(self):
        self.assertEqual(text.sanitize("<p>1 < 2 & 3</p>"), "<p>1 &lt; 2 &amp; 3</p>")

    def test_word_style_tags_are_renamed(self):
        out = text.sanitize("<b>a</b><i>b</i><div>c</div><h1>T</h1>")
        self.assertEqual(out, "<strong>a</strong><em>b</em><p>c</p><h2>T</h2>")

    def test_unclosed_tags_are_closed(self):
        self.assertEqual(text.sanitize("<p><strong>bold"), "<p><strong>bold</strong></p>")

    def test_unknown_tags_unwrapped_and_attributes_removed(self):
        out = text.sanitize('<span style="color:red"><font color="red">Hello</font></span>')
        self.assertEqual(out, "Hello")

    def test_table_spans_are_kept_only_as_numbers(self):
        out = text.sanitize('<table><tr><td colspan="2" style="x">a</td><td colspan="evil">b</td></tr></table>')
        self.assertIn('<td colspan="2">a</td>', out)
        self.assertIn("<td>b</td>", out)

    def test_html_comments_dropped(self):
        self.assertEqual(text.sanitize("<p>a<!-- secret --></p>"), "<p>a</p>")

    def test_empty_input(self):
        self.assertEqual(text.sanitize(None), "")
        self.assertEqual(text.sanitize(""), "")


class ReadingTests(SimpleTestCase):
    def test_to_text_one_line_per_block(self):
        self.assertEqual(text.to_text("<h2>A</h2><p>B  c</p><ul><li>d</li><li>e</li></ul>"), "A\nB c\nd\ne")

    def test_split_parts_at_each_h2(self):
        parts = text.split_parts("<h2>Purpose</h2><p>One</p><h2>Scope</h2><p>Two</p>")
        self.assertEqual([h for h, _ in parts], ["Purpose", "Scope"])
        self.assertIn("One", parts[0][1])

    def test_text_before_first_heading_is_its_own_part(self):
        parts = text.split_parts("<p>Intro</p><h2>Purpose</h2><p>One</p>")
        self.assertEqual(parts[0][0], "")
        self.assertEqual(parts[1][0], "Purpose")

    def test_no_headings_gives_one_part(self):
        self.assertEqual(len(text.split_parts("<p>Only</p>")), 1)

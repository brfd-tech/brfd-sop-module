from django.test import TestCase

from sop import search, services
from sop.testutils import make_person, published_sop


class SearchTests(TestCase):
    def setUp(self):
        self.admin = make_person("900001", "Ada", "Admin", admin=True)
        self.ric = published_sop(self.admin, "Rapid Intervention Crew", old_numbers=["4.2.10"],
                                 body="<h2>Purpose</h2><p>A crew stands by at a structure fire with tools and radios.</p>")
        self.hose = published_sop(self.admin, "Hose Operations",
                                  body="<h2>Purpose</h2><p>How to advance a hose line to the fire floor.</p>")

    def numbers(self, q, **kw):
        return [r["sop"].number for r in search.search(q, **kw)]

    def test_title_word(self):
        self.assertEqual(self.numbers("rapid"), [self.ric.number])

    def test_words_in_the_text(self):
        self.assertEqual(self.numbers("radios"), [self.ric.number])

    def test_all_words_must_match(self):
        self.assertEqual(self.numbers("hose radios"), [])

    def test_new_number_and_old_number(self):
        self.assertEqual(self.numbers(self.ric.number)[0], self.ric.number)
        results = search.search("4.2.10")
        self.assertEqual(results[0]["sop"].number, self.ric.number)
        self.assertEqual(results[0]["formerly"], "4.2.10")

    def test_synonyms(self):
        services.save_synonyms(self.admin, "RIC = rapid intervention crew")
        self.assertIn(self.ric.number, self.numbers("ric"))

    def test_retired_hidden_unless_asked(self):
        services.retire(self.admin, self.hose)
        self.assertEqual(self.numbers("hose"), [])
        self.assertEqual(self.numbers("hose", include_retired=True), [self.hose.number])

    def test_drafts_are_never_found(self):
        services.create_sop(self.admin, self.ric.section, "Secret Draft Title")
        self.assertEqual(self.numbers("secret"), [])

    def test_section_filter(self):
        self.assertEqual(self.numbers("hose", section=5), [])
        self.assertEqual(self.numbers("hose", section=4), [self.hose.number])

    def test_empty_query_gives_nothing(self):
        self.assertEqual(search.search("  "), [])

    def test_snippet_is_escaped_and_highlighted(self):
        s = published_sop(self.admin, "Tricky", body="<h2>Purpose</h2><p>Use the &lt;b&gt;bold&lt;/b&gt; tag carefully.</p>")
        results = search.search("tag")
        html = str(results[0]["snippet"])
        self.assertIn("<mark>tag</mark>", html)
        self.assertNotIn("<b>", html)

    def test_find_by_number(self):
        self.assertEqual(search.find_by_number("4.2.10"), (self.ric, "4.2.10"))
        self.assertEqual(search.find_by_number(self.ric.number), (self.ric, None))
        self.assertEqual(search.find_by_number("9.9"), (None, None))

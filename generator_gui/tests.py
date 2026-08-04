from django.test import SimpleTestCase

from generator_gui.services.citations import (
    CitationReport,
    build_cite_key,
    build_citekey_map,
    resolve_citations,
)


class FakePaper:
    """Stands in for ScrapedPaper — citations.py only reads these three fields."""

    def __init__(self, id, title="", arxiv_id=None):
        self.id = id
        self.title = title
        self.arxiv_id = arxiv_id


class BuildCiteKeyTests(SimpleTestCase):
    def test_arxiv_id_is_sanitised(self):
        paper = FakePaper(1, "An Image is Worth 16x16 Words", arxiv_id="2010.11929v2")
        self.assertEqual(build_cite_key(paper), "arxiv_2010_11929v2")

    def test_falls_back_to_first_title_word_and_pk(self):
        paper = FakePaper(7, "Attention Is All You Need")
        self.assertEqual(build_cite_key(paper), "attention_7")

    def test_punctuation_is_stripped_from_title_fallback(self):
        paper = FakePaper(9, "Deep-Learning: A Survey")
        self.assertEqual(build_cite_key(paper), "deeplearning_9")

    def test_blank_title_does_not_crash(self):
        self.assertEqual(build_cite_key(FakePaper(3, "   ")), "paper_3")
        self.assertEqual(build_cite_key(FakePaper(4, None)), "paper_4")

    def test_key_is_stable_across_calls(self):
        # Keys are embedded in section text at drafting time and resolved much
        # later at export — instability silently breaks every citation.
        paper = FakePaper(1, "Attention Is All You Need", arxiv_id="1706.03762")
        self.assertEqual(build_cite_key(paper), build_cite_key(paper))


class BuildCitekeyMapTests(SimpleTestCase):
    def test_maps_every_paper_id(self):
        papers = [FakePaper(1, arxiv_id="1706.03762"), FakePaper(2, "BERT Pretraining")]
        self.assertEqual(
            build_citekey_map(papers),
            {1: "arxiv_1706_03762", 2: "bert_2"},
        )

    def test_collisions_are_disambiguated(self):
        # A duplicate key is a hard BibTeX error, not a cosmetic issue.
        papers = [FakePaper(1, arxiv_id="1706.03762"), FakePaper(2, arxiv_id="1706.03762")]
        keys = list(build_citekey_map(papers).values())
        self.assertEqual(len(set(keys)), 2)


class ResolveCitationsTests(SimpleTestCase):
    valid = {"arxiv_2010_11929", "attention_7"}

    def test_single_marker_becomes_cite(self):
        text = "ViT splits images into patches [@arxiv_2010_11929]."
        self.assertEqual(
            resolve_citations(text, self.valid),
            "ViT splits images into patches \\cite{arxiv_2010_11929}.",
        )

    def test_grouped_markers_become_one_cite(self):
        text = "Both report gains [@arxiv_2010_11929; @attention_7]."
        self.assertEqual(
            resolve_citations(text, self.valid),
            "Both report gains \\cite{arxiv_2010_11929,attention_7}.",
        )

    def test_key_matching_is_case_insensitive(self):
        text = "Claim [@ARXIV_2010_11929]."
        self.assertEqual(resolve_citations(text, self.valid), "Claim \\cite{arxiv_2010_11929}.")

    def test_unknown_key_is_reported_and_left_visible(self):
        report = CitationReport()
        text = resolve_citations("Claim [@smith2019fake].", self.valid, report)

        # Left verbatim: deleting it would strip the claim's only attribution
        # and make an unsourced draft look sourced.
        self.assertIn("[@smith2019fake]", text)
        self.assertEqual(report.unknown_keys, {"smith2019fake"})
        self.assertFalse(report.ok)

    def test_numeric_markers_are_reported(self):
        report = CitationReport()
        resolve_citations("Transformers dominate [1], [2, 3].", self.valid, report)

        self.assertEqual(report.numeric_markers, {"[1]", "[2, 3]"})
        self.assertFalse(report.ok)

    def test_report_tracks_which_papers_were_cited(self):
        report = CitationReport()
        resolve_citations("A [@attention_7]. B [@attention_7].", self.valid, report)

        self.assertEqual(report.cited_keys, {"attention_7"})
        self.assertEqual(report.marker_count, 2)
        self.assertTrue(report.ok)

    def test_clean_text_passes_through_unchanged(self):
        report = CitationReport()
        text = "Accuracy reached $92\\%$ on ADNI."

        self.assertEqual(resolve_citations(text, self.valid, report), text)
        self.assertTrue(report.ok)

    def test_empty_content_is_safe(self):
        self.assertEqual(resolve_citations("", self.valid), "")
        self.assertEqual(resolve_citations(None, self.valid), "")

    def test_summary_reports_coverage(self):
        report = CitationReport()
        resolve_citations("A [@attention_7].", self.valid, report)

        self.assertEqual(report.as_dict(total_papers=30)["summary"], "1 of 30 papers cited")

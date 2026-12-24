"""T-112: selected collection only, entirely offline tests."""
from datetime import date
import unittest

from wyniki_news import build
from wyniki_news.fetch_selected import validate_selection, fetch_selected, project_statuses

URL = "https://portal.pzt.pl/TournamentResults.aspx?TournamentID=TEST"
TODAY = date(2026, 11, 21)


def fixture():
    return {
        "known": {
            URL: {"url": URL, "zrodlo": "PZT TOP", "nazwa": "Testowy turniej",
                  "data_od": "2026-03-27", "data_do": "2026-04-02"}
        },
        "results": {}, "attempts": {},
    }


def result(matches):
    return {"id": "pzt:test", "zrodlo": "PZT TOP", "url": URL,
            "data_od": "2026-03-27", "data_do": "2026-04-02",
            "mecze": matches, "gotowy": False, "uwagi": ["wiele kategorii"]}


class SelectedFetchTests(unittest.TestCase):
    def test_plt_card_matches_only_its_results_tab_and_round(self):
        base = "https://polskaligatenisa.pl/turnieje/turnieje-plt/test-321"
        for link, rid, expected in [(base + "/wyniki", "plt:321", "FETCHED"),
                                    (base + "/wyniki", "plt:322", "ERROR"),
                                    (base.replace("321", "322") + "/wyniki", "plt:321", "ERROR")]:
            archive = fixture()
            archive["known"][base] = dict(archive["known"][URL], url=base, zrodlo="PLT")
            response = dict(result([{"zakonczony": True}]), zrodlo="PLT", id=rid, url=link)
            rows = fetch_selected(archive, [base], session=None, today=TODAY,
                                  adapters={"PLT": lambda item, session: response})
            self.assertEqual(rows[0]["status"], expected)
            self.assertEqual(bool(archive["results"]), expected == "FETCHED")

    def test_source_catalog_includes_unfetched_turnament(self):
        catalog = build.project_result_catalog(fixture())
        self.assertEqual(len(catalog["items"]), 1)
        self.assertEqual(catalog["items"][0]["status"], "UNCHECKED")
        self.assertEqual(catalog["items"][0]["name"], "Testowy turniej")
        self.assertNotIn("mecze", catalog["items"][0])

    def test_catalog_marks_old_archive_results_fetched(self):
        state = fixture()
        state["results"]["pzt:test"] = result([{"zakonczony": True}])
        catalog = build.project_result_catalog(state)
        self.assertEqual(catalog["items"][0]["status"], "FETCHED")
        self.assertEqual(catalog["items"][0]["matches_count"], 1)

    def test_2026_pre_july_is_eligible_for_sport_not_news(self):
        self.assertEqual(len(validate_selection(fixture(), [URL], today=TODAY)), 1)
        self.assertFalse(build.eligible_news_result(result([{"zakonczony": True}])))
        self.assertTrue(build.eligible_news_result(
            {"data_od": "2026-08-08", "data_do": "2026-08-14"}))

    def test_missing_and_unknown_targets_rejected_before_network(self):
        with self.assertRaisesRegex(ValueError, "znanego kalendarza"):
            validate_selection(fixture(), ["https://unknown.test/turniej"], today=TODAY)
        with self.assertRaisesRegex(ValueError, "powtórzony"):
            validate_selection(fixture(), [URL, URL], today=TODAY)
        with self.assertRaisesRegex(ValueError, "1 do 10"):
            validate_selection(fixture(), [], today=TODAY)
        with self.assertRaisesRegex(ValueError, "poza zakresem"):
            d = fixture()
            d["known"][URL]["data_od"] = "2025-12-31"
            validate_selection(d, [URL], today=TODAY)

    def test_complete_matches_are_fetched_even_if_not_ready_for_news(self):
        archive = fixture()
        rows = fetch_selected(archive, [URL], session=object(), today=TODAY,
                              adapters={"PZT TOP": lambda item, session: result(
                                  [{"zakonczony": True}])})
        self.assertEqual(rows[0]["status"], "FETCHED")
        self.assertIn("pzt:test", archive["results"])
        self.assertEqual(archive["attempts"][URL]["matches_count"], 1)

    def test_no_published_results_is_not_a_fetch_error(self):
        archive = fixture()
        rows = fetch_selected(archive, [URL], session=object(), today=TODAY,
                              adapters={"PZT TOP": lambda item, session: result([])})
        self.assertEqual(rows[0]["status"], "NO_RESULTS")
        self.assertFalse(archive["results"])
        self.assertEqual(archive["attempts"][URL]["status"], "NO_RESULTS")

    def test_failed_or_regressed_retry_preserves_previous_raw(self):
        archive = fixture()
        archive["results"]["pzt:test"] = result([
            {"zakonczony": True}, {"zakonczony": True}])
        rows = fetch_selected(archive, [URL], session=object(), today=TODAY,
                              adapters={"PZT TOP": lambda item, session: result([
                                  {"zakonczony": True}])})
        self.assertEqual(rows[0]["status"], "PARTIAL")
        self.assertEqual(len(archive["results"]["pzt:test"]["mecze"]), 2)

        def fails(item, session):
            raise ConnectionError("offline test")
        rows = fetch_selected(archive, [URL], session=object(), today=TODAY,
                              adapters={"PZT TOP": fails})
        self.assertEqual(rows[0]["status"], "ERROR")
        self.assertEqual(len(archive["results"]["pzt:test"]["mecze"]), 2)

    def test_status_projection_contains_only_metadata_and_merges_previous(self):
        a = fixture()
        fetch_selected(a, [URL], session=object(), today=TODAY,
                       adapters={"PZT TOP": lambda item, session: result([
                           {"zakonczony": True, "zawodnik": "TEST PERSON"}])})
        projected = project_statuses(
            {"schema_version": 1, "entries": {"https://example.test/old": {
                "status": "FETCHED"}}}, a, [URL])
        self.assertEqual(projected["schema_version"], 1)
        self.assertIn("https://example.test/old", projected["entries"])
        self.assertEqual(projected["entries"][URL]["matches_count"], 1)
        self.assertNotIn("TEST PERSON", str(projected))
        self.assertEqual(set(projected["entries"][URL]),
                         {"status", "checked_at", "date", "matches_count"})

    def test_ongoing_match_marks_partial_but_keeps_raw(self):
        archive = fixture()
        rows = fetch_selected(archive, [URL], session=object(), today=TODAY,
                              adapters={"PZT TOP": lambda item, session: result([
                                  {"zakonczony": False}])})
        self.assertEqual(rows[0]["status"], "PARTIAL")
        self.assertIn("pzt:test", archive["results"])


if __name__ == "__main__":
    unittest.main()

import copy
import json
import unittest
from unittest.mock import Mock
from wyniki_news import plt
from wyniki_news.build import unique_jobs
from datetime import date
from wyniki_news.plt import parse
from wyniki_news.build import eligible, article

ITEM = {'url': 'https://polskaligatenisa.pl/turnieje/cykl/test-123/wyniki', 'nazwa': 'Test', 'data_od': '2026-07-04', 'data_do': '2026-07-05', 'kategoria': '1. Liga'}


def player(id):
    return {'data': {'id': id, 'name': 'Imię', 'surname': str(id), 'email': 'NEVER_EXPORT', 'phone': 'NEVER_EXPORT'}}


def payload():
    return {'data': {'id': 123, 'slug': 'test-123', 'title': 'Turniej <script>alert(1)</script>', 'is_cup_phase': True,
        'groups': {'data': [{'id': 55, 'name': 'FINAŁ', 'type_id': 2, 'resultMatches': {'data': [{
            'id': 11, 'firstPlayer': player(1), 'secondPlayer': player(2), 'winner_id': 2,
            'score': json.dumps({'set_1_1': 3, 'set_1_2': 6, 'set_2_1': 4, 'set_2_2': 6})} ]}}]}}}


class ResultsTest(unittest.TestCase):
    def test_plt_calendar_and_results_urls(self):
        base = ITEM['url'].removesuffix('/wyniki')
        jobs = []
        for suffix in ('', '/', '/wyniki', '/wyniki/', '?a=1#tab'):
            item = dict(ITEM, url=base + suffix, zrodlo='PLT')
            jobs.append(item)
            session = Mock()
            session.get.return_value.json.return_value = payload()
            result = plt.fetch(item, session)
            self.assertEqual(session.get.call_args.args[0], 'https://api.polskaligatenisa.pl/api/V1/rounds/test-123')
            self.assertEqual(result['url'], ITEM['url'])
            self.assertEqual(result['id'], 'plt:123')
            self.assertTrue(result['gotowy'])
            self.assertEqual(item['url'], base + suffix)
        self.assertEqual(list(unique_jobs(jobs)), jobs[:1])

    def test_reject_invalid_plt_url_before_request(self):
        session = Mock()
        for url in (ITEM['url'].replace('polskaligatenisa.pl', 'example.org'), ITEM['url'] + '/extra'):
            with self.assertRaises(ValueError):
                plt.fetch(dict(ITEM, url=url), session)
        session.get.assert_not_called()

    def test_boundary_and_future(self):
        for end, expected in [('2026-07-01', False), ('2026-07-02', True), ('2026-09-10', False), ('bad', False)]:
            self.assertEqual(eligible(dict(ITEM, data_do=end), date(2026, 9, 10)), expected)

    def test_final_and_privacy(self):
        t = parse(payload(), ITEM)
        self.assertTrue(t['gotowy']); self.assertEqual(t['mecze'][0]['zwyciezca'], 'b')
        self.assertNotIn('NEVER_EXPORT', json.dumps(t))
        post = article(t)
        self.assertNotIn('<script>', post['content'])
        self.assertIn('3:6, 4:6', post['content'])
        self.assertEqual(post['fingerprint'], article(t)['fingerprint'])

    def test_conflicting_winner_blocks_publish(self):
        p = payload(); p['data']['groups']['data'][0]['resultMatches']['data'][0]['winner_id'] = 1
        self.assertFalse(parse(p, ITEM)['gotowy'])

    def test_missing_opponent_and_score_block(self):
        for key in ['secondPlayer', 'score', 'winner_id']:
            p = payload(); del p['data']['groups']['data'][0]['resultMatches']['data'][0][key]
            self.assertFalse(parse(p, ITEM)['gotowy'])

    def test_walkover_without_numeric_score(self):
        p = payload(); m = p['data']['groups']['data'][0]['resultMatches']['data'][0]
        m['score'] = None; m['is_walkover'] = 1
        self.assertTrue(parse(p, ITEM)['gotowy'])

    def test_pairs_winner_is_pair_not_person(self):
        p = payload(); m = p['data']['groups']['data'][0]['resultMatches']['data'][0]
        for label, pid in [('first', 50), ('second', 60)]:
            m[label + 'Player'] = {'data': []}
            m[label + 'Pair'] = {'data': {'id': pid, 'leadPlayer': player(pid+1), 'secondPlayer': player(pid+2)}}
        m['winner_id'] = 60
        t = parse(p, ITEM); self.assertTrue(t['gotowy'])
        self.assertEqual(t['mecze'][0]['strona_b']['id'], 'para:60')
        self.assertEqual(len(t['mecze'][0]['strona_b']['zawodnicy']), 2)

    def test_groups_are_not_final(self):
        p = payload(); p['data']['groups']['data'][0]['name'] = 'Grupa A'; p['data']['groups']['data'][0]['type_id'] = 1
        self.assertFalse(parse(p, ITEM)['gotowy'])
        p['data']['is_cup_phase'] = False
        self.assertTrue(parse(p, ITEM)['gotowy'])
        self.assertIsNone(parse(p, ITEM)['final_id'])

    def test_duplicate_and_wrong_event(self):
        p = payload(); p['data']['groups']['data'].append(copy.deepcopy(p['data']['groups']['data'][0]))
        self.assertFalse(parse(p, ITEM)['gotowy'])
        p = payload(); p['data']['slug'] = 'wrong'
        with self.assertRaises(ValueError): parse(p, ITEM)


if __name__ == '__main__': unittest.main()


class PLTSeasonTest(unittest.TestCase):
    def test_calendar_to_result(self):
        from plt import parse_card
        from normalizacja import normalize_game_types
        from wyniki_news.build import metadata_for_result

        base = 'https://polskaligatenisa.pl/turnieje/turnieje-plt/test-123'
        row = dict(url=base, title='Finał rankingu 2026', city='Testowo',
                   place='Testowo · Korty', months=['tc-month--1', 'tc-month2--1'],
                   days=['16'], rank='PLT 1500')
        for n in [100, 150, 175, 250, 500, 1000, 1500, 2000]:
            item = parse_card(dict(row, rank=f'PLT {n}'), 2027)
            self.assertEqual(item['data_od'], '2027-01-16')
            self.assertEqual(item['miejsce'], 'Korty')
            item['kategoria_zrodla'] = item.pop('kategoria')
            self.assertEqual(normalize_game_types(item), ['singiel'])
            session = Mock()
            session.get.return_value.json.return_value = payload()
            info = dict(item, url=base + '/informacje?ref=1')
            result = plt.fetch(info, session)
            self.assertEqual(result['source_rank'], n)
            self.assertEqual(result['url'], base + '/wyniki')
            self.assertEqual(metadata_for_result(result, {info['url']: info}), info)
            self.assertIn(f'PLT {n}', article(result)['title'])
            self.assertEqual(list(unique_jobs([item, info, dict(ITEM, zrodlo='PLT')])), [item])
        for kind in ['Puchar PLT', 'Deble i miksty']:
            self.assertEqual(parse_card(dict(row, rank=kind), 2027)['ranga'], '')
        other = parse_card(dict(row, url=base.replace('123', '124')), 2027)
        self.assertEqual(len(list(unique_jobs([item, other]))), 2)
        with self.assertRaises(ValueError):
            parse(dict(payload(), data=dict(payload()['data'], id=999)), ITEM)
        with self.assertRaises(ValueError):
            parse_card(dict(row, rank=''), 2027)
        winter = parse_card(dict(row, months=['tc-month--12', 'tc-month2--1'],
                                 days=['31', '1']), 2027)
        self.assertEqual(winter['data_do'], '2028-01-01')

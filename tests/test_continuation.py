import unittest

from posterwalk.desk import Desk, principal
from posterwalk.primitives import Problem
from tests import Workspace


class TestContinuation(Workspace):
    """The crew already posted some stops; the answer must be the next dispatchable leg."""

    def answer(self, facts=None, at=None, query=None, request='crews-next-leg'):
        message = {**self.case['normal'], 'request': request,
                   'at': self.at if at is None else at,
                   'facts': {**self.case['normal']['facts'], **(facts or {})}}
        if query is not None:
            message['query'] = query
        return self.desk.lookup(message, self.reader)

    def test_posted_stop_is_not_dispatched_but_still_covers_its_block(self):
        self.install_catalog()
        result = self.answer(facts={'posted_stops': ['desk-b']})
        boards = [step['board'] for step in result['business_result']['steps']]
        self.assertEqual(boards, ['desk-a'])
        self.assertEqual(result['business_result']['covered_by_posted'], ['market'])
        self.assertEqual(result['business_result']['missing_neighborhoods'], [])
        self.assertEqual(result['filters'].get('POSTED_ALREADY'), 1)
        continuation = result['business_checks']['posting_authority']['continuation']
        self.assertEqual(continuation['already_posted'], ['desk-b'])
        self.assertEqual(continuation['already_posted_minutes'], 21)
        self.assertEqual(continuation['remaining_minutes'], 17)

    def test_remaining_leg_left_blank_when_budget_is_spent(self):
        self.install_catalog()
        result = self.answer(facts={'posted_stops': ['desk-b'], 'max_minutes': 30})
        self.assertEqual(result['business_result']['steps'], [])
        self.assertEqual(result['business_result']['total_minutes'], 21)
        self.assertEqual(result['business_result']['missing_neighborhoods'], ['square'])

    def test_posted_record_survives_a_later_block(self):
        self.install_catalog()
        self.desk.update({'event': 'close-b', 'kind': 'block', 'target': 'desk-b',
                          'revision': 1, 'at': self.at + 5, 'data': {}})
        result = self.answer(facts={'posted_stops': ['desk-b']}, at=self.at + 6)
        self.assertEqual([step['board'] for step in result['business_result']['steps']], ['desk-a'])
        self.assertEqual(result['business_result']['covered_by_posted'], ['market'])
        self.assertEqual(result['business_result']['missing_neighborhoods'], [])

    def test_unposted_stop_blocked_mid_route_is_avoided(self):
        self.install_catalog()
        self.desk.update({'event': 'close-b', 'kind': 'block', 'target': 'desk-b',
                          'revision': 1, 'at': self.at + 5, 'data': {}})
        result = self.answer(at=self.at + 6)
        self.assertEqual([step['board'] for step in result['business_result']['steps']], ['desk-a'])
        self.assertNotIn('desk-b', {row['key'] for row in result['rows']})
        self.assertEqual(result['business_result']['missing_neighborhoods'], ['market'])

    def test_booking_is_kept_when_it_does_not_crowd_out_required_block(self):
        self.install_catalog()
        result = self.answer(facts={'essential': ['square'], 'max_stops': 2,
                                    'reserved_stops': ['desk-b']})
        boards = [step['board'] for step in result['business_result']['steps']]
        self.assertCountEqual(boards, ['desk-a', 'desk-b'])
        self.assertEqual(result['business_result']['reserved_kept'], ['desk-b'])

    def test_required_block_outranks_a_booking_when_time_is_short(self):
        self.install_catalog()
        result = self.answer(facts={'essential': ['square'], 'max_stops': 2, 'max_minutes': 30,
                                    'reserved_stops': ['desk-b']})
        self.assertEqual([step['board'] for step in result['business_result']['steps']], ['desk-a'])
        self.assertEqual(result['business_result']['reserved_kept'], [])
        self.assertEqual(result['business_result']['missing_neighborhoods'], [])

    def test_successful_outcome_counts_as_posted(self):
        self.install_catalog()
        self.desk.update({'event': 'done-b', 'kind': 'outcome', 'target': 'desk-b', 'revision': 1,
                          'at': self.at, 'data': {'receipt': 'r-1', 'success': True}})
        result = self.answer(at=self.at + 1)
        self.assertEqual([step['board'] for step in result['business_result']['steps']], ['desk-a'])
        self.assertEqual(result['business_result']['already_posted'], ['desk-b'])

    def test_live_reservation_keeps_the_appointment(self):
        self.install_catalog()
        self.desk.update({'event': 'slot-b', 'kind': 'reservation', 'target': 'desk-b', 'revision': 1,
                          'at': self.at, 'data': {'opens': self.at, 'closes': self.at + 3600, 'request': 'q-b'}})
        result = self.answer(facts={'essential': [], 'max_minutes': 30, 'max_stops': 2}, at=self.at + 1)
        self.assertEqual([step['board'] for step in result['business_result']['steps']], ['desk-b'])
        self.assertEqual(result['business_result']['reserved_kept'], ['desk-b'])

    def test_blocked_booking_cannot_be_honoured(self):
        self.install_catalog()
        self.desk.update({'event': 'close-b', 'kind': 'block', 'target': 'desk-b',
                          'revision': 1, 'at': self.at + 5, 'data': {}})
        result = self.answer(facts={'essential': [], 'max_minutes': 30, 'max_stops': 2,
                                    'reserved_stops': ['desk-b']}, at=self.at + 6)
        self.assertNotIn('desk-b', {step['board'] for step in result['business_result']['steps']})
        self.assertEqual(result['business_result']['reserved_kept'], [])

    def test_unknown_posted_board_is_reported_not_silently_counted(self):
        self.install_catalog()
        result = self.answer(facts={'posted_stops': ['no-such-board']})
        continuation = result['business_checks']['posting_authority']['continuation']
        self.assertEqual(continuation['unknown_posted'], ['no-such-board'])
        self.assertEqual(continuation['already_posted'], [])
        self.assertEqual(continuation['already_posted_minutes'], 0)

    def test_dictionary_update_recalls_a_board_into_the_continuation(self):
        self.install_catalog()
        staged = self.desk.stage(self.case['delta'])
        self.desk.release({'expected': 1, 'batch': staged['batch'],
                           'aliases': self.case['aliases_next'], 'at': self.at + 150})
        result = self.answer(facts={'posted_stops': ['desk-b']}, at=self.at + 150)
        self.assertEqual(set(result['versions'].values()), {2})
        self.assertIn('复核', result['query']['effective'])
        self.assertEqual([step['board'] for step in result['business_result']['steps']], ['desk-a'])

    def test_every_candidate_still_has_one_disposition(self):
        self.install_catalog()
        result = self.answer(facts={'posted_stops': ['desk-b']})
        self.assertEqual(result['metrics']['considered'],
                         result['metrics']['eligible'] + result['metrics']['withheld'])

    def test_unrecognized_continuation_fact_is_rejected(self):
        self.install_catalog()
        with self.assertRaisesRegex(Problem, 'UNKNOWN_QUERY_FACT'):
            self.answer(facts={'visited': ['desk-a']})

    def test_followup_carries_the_continuation(self):
        self.install_catalog()
        first = self.answer(facts={'posted_stops': ['desk-b'], 'reserved_stops': ['desk-a']}, request='leg-one')
        more = self.desk.lookup({**self.case['normal'], 'request': 'leg-two', 'query': '还有呢',
                                 'follows': 'leg-one',
                                 'facts': {**self.case['normal']['facts'], 'posted_stops': ['desk-b'],
                                           'reserved_stops': ['desk-a']}}, self.reader)
        self.assertEqual(more['business_result']['already_posted'], first['business_result']['already_posted'])
        self.assertEqual(more['business_result']['reserved_kept'], ['desk-a'])

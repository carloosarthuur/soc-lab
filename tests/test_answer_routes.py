import json
import tempfile
import time
import unittest
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

from simulator.core.evaluator import Evaluator
from simulator.core.flow import SimulationFlow
from simulator.core.run_manager import RunManager
from simulator.core.scenario import SimulationScenario


ISOLATE = 'isolate_host:pc-02'
REMOVE = 'remove_email:msg-42'
FLAG = 'SOC{unit_test_only}'


def routed_flow():
    return SimulationFlow('recovery', [event(60, 'recovery')],
        evaluation={'type': 'automatic', 'answers': {ISOLATE: 'isolated', REMOVE: 'removed'}},
        transitions={'isolated': 'remove', 'removed': 'isolate', 'timeout': 'failure'})


def event(delay, message):
    return dict(delay=delay, user='lab', source_ip='192.0.2.1', outcome='success', message=message)


def recovery_scenario():
    flows = [
        SimulationFlow('first_removal', [event(0, 'second infection')],
            {'type': 'automatic', 'expected': REMOVE}, {'correct': 'flag', 'timeout': 'recovery'}),
        routed_flow(),
        SimulationFlow('remove', [event(60, 'email still present')],
            {'type': 'automatic', 'expected': REMOVE}, {'correct': 'flag', 'timeout': 'failure'}),
        SimulationFlow('isolate', [event(60, 'host still infected')],
            {'type': 'automatic', 'expected': ISOLATE}, {'correct': 'flag', 'timeout': 'failure'}),
        SimulationFlow('flag', [event(0, FLAG)]),
        SimulationFlow('failure', [event(0, 'incident not contained')]),
    ]
    return SimulationScenario('recovery_test', 'Recovery test', flows, 'first_removal')


class TestAnswerRoutes(unittest.TestCase):
    def test_exact_answers_return_distinct_results(self):
        flow = routed_flow()
        evaluator = Evaluator()
        self.assertEqual(evaluator.evaluate(flow, ISOLATE), 'isolated')
        self.assertEqual(evaluator.evaluate(flow, REMOVE), 'removed')
        for answer in ('isolate_host:wrong', 'timeout', 'complete', {'action': 'isolate'}, None, 42, [ISOLATE]):
            self.assertEqual(evaluator.evaluate(flow, answer), 'incorrect')

    def test_legacy_expected_and_manual_unchanged(self):
        evaluator = Evaluator()
        flow = SimulationFlow('legacy', [], {'type': 'automatic', 'expected': {'action': 'block'}})
        self.assertEqual(evaluator.evaluate(flow, {'action': 'block'}), 'correct')
        self.assertEqual(evaluator.evaluate(flow, 'block'), 'incorrect')
        self.assertEqual(evaluator.evaluate(SimulationFlow('manual', [], {'type': 'manual'}), 'x'), 'manual')

    def test_invalid_routes_rejected_at_creation(self):
        cases = [
            {'type': 'automatic', 'answers': {}},
            {'type': 'automatic', 'answers': []},
            {'type': 'automatic', 'answers': {'': 'isolated'}},
            {'type': 'automatic', 'answers': {1: 'isolated'}},
            {'type': 'automatic', 'answers': {ISOLATE: 'unknown'}},
            {'type': 'automatic', 'answers': {ISOLATE: []}},
            {'type': 'automatic', 'answers': {ISOLATE: 'timeout'}},
            {'type': 'automatic', 'answers': {ISOLATE: 'manual'}},
            {'type': 'automatic', 'answers': {ISOLATE: 'complete'}},
            {'type': 'automatic', 'answers': {ISOLATE: 'incorrect'}},
            {'type': 'automatic', 'expected': ISOLATE, 'answers': {ISOLATE: 'isolated'}},
            {'type': 'manual', 'answers': {ISOLATE: 'isolated'}},
        ]
        for evaluation in cases:
            with self.subTest(evaluation=evaluation), self.assertRaises(ValueError):
                SimulationFlow('bad', [], evaluation, {'isolated': None, 'timeout': None,
                                                       'manual': None, 'complete': None, 'incorrect': None})

    def test_named_result_can_end_run(self):
        flow = SimulationFlow('final', [], {'type': 'automatic', 'answers': {'done': 'resolved'}}, {'resolved': None})
        self.assertEqual(Evaluator().evaluate(flow, 'done'), 'resolved')

    def run_manager(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        manager = RunManager(instance_dir=tmp.name)
        def cleanup():
            manager.stop()
            manager.wait()
        self.addCleanup(cleanup)
        manager.start(recovery_scenario())
        return manager, Path(tmp.name) / 'events/simulated_events.jsonl'

    def wait_flow(self, manager, flow_id):
        deadline = time.monotonic() + 2
        while time.monotonic() < deadline:
            state = manager.get_public_status()
            if state['flow_id'] == flow_id and state['accepting_actions']:
                return state['run_id']
            time.sleep(0.001)
        self.fail(f'Fluxo não ficou disponível: {flow_id}')

    def assert_order(self, first, remaining_flow, second):
        manager, path = self.run_manager()
        run = self.wait_flow(manager, 'recovery')
        self.assertEqual(manager.submit_result(run, 'recovery', 'wrong'), {'accepted': True, 'action': 'stay'})
        self.assertEqual(manager.submit_result(run, 'recovery', first)['action'], 'transition_requested')
        self.wait_flow(manager, remaining_flow)
        self.assertNotIn(FLAG, path.read_text())
        self.assertEqual(manager.submit_result(run, remaining_flow, first)['action'], 'stay')
        self.assertEqual(manager.submit_result(run, remaining_flow, second)['action'], 'transition_requested')
        manager.wait()
        self.assertEqual(manager.get_status(), 'completed')
        messages = [json.loads(line)['message'] for line in path.read_text().splitlines()]
        self.assertEqual(messages.count(FLAG), 1)

    def test_isolate_then_remove(self):
        self.assert_order(ISOLATE, 'remove', REMOVE)

    def test_remove_then_isolate(self):
        self.assert_order(REMOVE, 'isolate', ISOLATE)

    def test_simultaneous_answers_only_one_transition(self):
        manager, path = self.run_manager()
        run = self.wait_flow(manager, 'recovery')
        barrier = Barrier(2)
        def submit(answer):
            barrier.wait(2)
            return manager.submit_result(run, 'recovery', answer)
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(submit, [ISOLATE, REMOVE]))
        self.assertEqual(sum(r.get('action') == 'transition_requested' for r in results), 1)
        remaining = 'remove' if results[0].get('action') == 'transition_requested' else 'isolate'
        self.wait_flow(manager, remaining)
        self.assertNotIn(FLAG, path.read_text())
        final_answer = REMOVE if remaining == 'remove' else ISOLATE
        self.assertEqual(manager.submit_result(run, remaining, final_answer)['action'], 'transition_requested')
        manager.wait()
        self.assertIn(FLAG, path.read_text())

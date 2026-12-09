import tempfile
import time
import unittest
from pathlib import Path
from threading import Event, Lock, Thread
from unittest.mock import patch

from simulator.core.engine import run_flow
from simulator.core.flow import SimulationFlow
from simulator.core.run_manager import RunManager
from simulator.core.scenario import SimulationScenario


def event(message, delay=0):
    return dict(user='lab', source_ip='192.0.2.1', outcome='success', message=message, delay=delay)


def flow(name, group=None, duration=None, *, events=None, correct=None, timeout=None):
    return SimulationFlow(name, [] if events is None else events,
                          {'type': 'automatic', 'expected': 'yes'},
                          {'correct': correct, 'timeout': timeout},
                          timeout_group=group, timeout_seconds=duration)


def scenario(*flows):
    return SimulationScenario('shared_test', 'Shared deadlines', list(flows), flows[0].id)


class TestSharedTimeouts(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def manager(self, team='01'):
        manager = RunManager(instance_dir=self.root / team)
        def cleanup():
            manager.stop()
            manager.wait()
        self.addCleanup(cleanup)
        return manager

    def wait_flow(self, manager, flow_id):
        end = time.monotonic() + 2
        while time.monotonic() < end:
            state = manager.get_public_status()
            if state['flow_id'] == flow_id and state['accepting_actions']:
                return state['run_id']
            time.sleep(0.001)
        self.fail(f'Fluxo não ficou disponível: {flow_id}')

    def test_bad_configuration_rejected(self):
        for group, seconds in [(None, 5), ('g', None), ('', 5), ('g', 0), ('g', -1),
                               ('g', float('nan')), ('g', float('inf')), ('g', True), ('g', '5')]:
            with self.subTest(group=group, seconds=seconds), self.assertRaises(ValueError):
                flow('bad', group, seconds)

    def test_inconsistent_group_durations_rejected_before_start(self):
        manager = self.manager()
        with self.assertRaises(ValueError):
            manager.start(scenario(flow('a', 'g', 1, correct='b'), flow('b', 'g', 2)))
        self.assertEqual(manager.get_status(), 'idle')
        self.assertIsNone(manager.get_run_info())

    def test_shared_deadline_does_not_reset_on_transition(self):
        manager = self.manager()
        manager.start(scenario(flow('a', 'exfil', 1.0, events=[event('a')], correct='b'),
                               flow('b', 'exfil', 1.0, events=[event('b')], timeout='failure'),
                               flow('failure', events=[event('exfiltrated')])))
        run = self.wait_flow(manager, 'a')
        initial = manager._flow_deadline
        self.assertEqual(manager.submit_result(run, 'a', 'yes')['action'], 'transition_requested')
        self.wait_flow(manager, 'b')
        self.assertEqual(manager._flow_deadline, initial)
        self.assertEqual(manager._group_deadlines, {'exfil': initial})
        manager.wait()
        self.assertEqual(manager.get_status(), 'completed')
        events = (self.root/'01/events/simulated_events.jsonl').read_text()
        self.assertIn('exfiltrated', events)

    def test_different_group_starts_new_deadline(self):
        manager = self.manager()
        manager.start(scenario(flow('a', 'g1', 3, correct='b'), flow('b', 'g2', 4, correct='c'),
                               flow('c', 'g1', 3)))
        run = self.wait_flow(manager, 'a')
        first = manager._flow_deadline
        manager.submit_result(run, 'a', 'yes')
        self.wait_flow(manager, 'b')
        self.assertGreater(manager._flow_deadline, first)
        manager.submit_result(run, 'b', 'yes')
        self.wait_flow(manager, 'c')
        self.assertEqual(manager._flow_deadline, first)

    def test_late_answer_rejected_even_before_engine_finishes(self):
        manager = self.manager()
        manager.start(scenario(flow('a', 'g', 3)))
        run = self.wait_flow(manager, 'a')
        deadline = manager._flow_deadline
        # Simula uma requisição após o prazo enquanto a thread ainda não finalizou.
        with patch('simulator.core.run_manager.monotonic', return_value=deadline + 0.001):
            self.assertFalse(manager.get_public_status()['accepting_actions'])
            self.assertEqual(manager.submit_result(run, 'a', 'yes'),
                             {'accepted': False, 'reason': 'flow_timeout'})
        self.assertIsNone(manager.flow_controller.pending_flow_id)
        self.assertEqual(manager.flow_controller.status, 'running')

    def test_expired_deadline_during_evaluation_rejects_result(self):
        manager = self.manager()
        manager.start(scenario(flow('a', 'g', 3)))
        run = self.wait_flow(manager, 'a')
        deadline = manager._flow_deadline
        with patch('simulator.core.run_manager.monotonic', side_effect=[deadline - 0.01, deadline + 0.01]):
            self.assertEqual(manager.submit_result(run, 'a', 'yes'),
                             {'accepted': False, 'reason': 'flow_timeout'})

    def test_finishing_events_does_not_close_shared_window(self):
        wrote, stop, transitioned, started, finished = Event(), Event(), Event(), Event(), Event()
        result = []
        def worker():
            result.append(run_flow(flow('a', events=[event('evidence')]), stop, transitioned,
                                   Lock(), started, finished, event_sink=lambda _: wrote.set(),
                                   deadline=time.monotonic() + 3))
        thread = Thread(target=worker)
        thread.start()
        try:
            self.assertTrue(wrote.wait(2))
            self.assertTrue(started.is_set())
            self.assertFalse(finished.is_set())
            self.assertTrue(thread.is_alive())
        finally:
            transitioned.set()
            thread.join(2)
        self.assertEqual(result, ['interrupted'])

    def test_events_scheduled_after_deadline_are_not_emitted(self):
        written = []
        finished = Event()
        result = run_flow(flow('a', events=[event('too late', delay=60)]), Event(), Event(),
                          Lock(), Event(), finished, event_sink=written.append,
                          deadline=time.monotonic() + 0.025)
        self.assertEqual(result, 'completed')
        self.assertEqual(written, [])
        self.assertTrue(finished.is_set())

    def test_legacy_flow_finishes_immediately_after_events(self):
        written = []
        finished = Event()
        result = run_flow(flow('legacy', events=[event('evidence')]), Event(), Event(), Lock(), Event(),
                          finished, event_sink=written.append)
        self.assertEqual(result, 'completed')
        self.assertTrue(finished.is_set())
        self.assertEqual(len(written), 1)

    def test_stop_interrupts_wait_and_restart_resets_deadline(self):
        manager = self.manager()
        sample = scenario(flow('a', 'g', 30))
        manager.start(sample)
        self.wait_flow(manager, 'a')
        original = manager._flow_deadline
        manager.stop()
        manager.wait()
        self.assertEqual(manager.get_status(), 'stopped')
        manager.start(sample)
        self.wait_flow(manager, 'a')
        self.assertGreater(manager._flow_deadline, original)
        self.assertEqual(manager._group_deadlines, {'g': manager._flow_deadline})

    def test_instances_have_independent_clocks(self):
        a, b = self.manager('01'), self.manager('02')
        sample = scenario(flow('a', 'g', 3))
        a.start(sample)
        self.wait_flow(a, 'a')
        old = a._flow_deadline
        b.start(sample)
        self.wait_flow(b, 'a')
        self.assertIsNot(a._group_deadlines, b._group_deadlines)
        self.assertGreater(b._flow_deadline, old)
        a.stop(); a.wait()
        self.assertEqual(b.get_status(), 'running')
        self.assertEqual(a._flow_deadline, old)

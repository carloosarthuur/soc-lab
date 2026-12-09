import json
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

from simulator.core.engine import create_event
from simulator.core.flow import SimulationFlow
from simulator.core.run_manager import RunManager
from simulator.core.scenario import SimulationScenario


def sample(**fields):
    return dict(delay=0, user='lab', source_ip='192.0.2.1', outcome='success', **fields)


def parse(timestamp):
    return datetime.fromisoformat(timestamp.replace('Z', '+00:00'))


def scenario():
    return SimulationScenario('historical', 'Contexto histórico', [
        SimulationFlow('context', [sample(timestamp_offset=-1200), sample(timestamp_offset=-600)],
                       transitions={'timeout': 'current'}),
        SimulationFlow('current', [sample(timestamp_offset=-30), sample()]),
    ], 'context')


class TestHistoricalEvents(unittest.TestCase):
    def test_offset_from_run_start(self):
        start = datetime(2026, 12, 9, 17, 0, tzinfo=timezone.utc)
        event = create_event(sample(timestamp_offset=-1200), run_started_at=start)
        self.assertEqual(event['@timestamp'], '2026-12-09T16:40:00.000Z')
        self.assertNotIn('timestamp_offset', event)

    def test_fractional_offsets_and_timezone(self):
        start = datetime(2026, 12, 9, 14, 0, tzinfo=timezone(timedelta(hours=-3)))
        event = create_event(sample(timestamp_offset=-0.5), run_started_at=start)
        self.assertEqual(event['@timestamp'], '2026-12-09T16:59:59.500Z')
        self.assertEqual(create_event(sample(timestamp_offset=0), run_started_at=start)['@timestamp'],
                         '2026-12-09T17:00:00.000Z')

    def test_default_uses_current_time(self):
        start = datetime(2020, 1, 1, tzinfo=timezone.utc)
        before = datetime.now(timezone.utc) - timedelta(milliseconds=1)
        event = create_event(sample(), run_started_at=start)
        after = datetime.now(timezone.utc)
        self.assertLessEqual(before, parse(event['@timestamp']))
        self.assertLessEqual(parse(event['@timestamp']), after)

    def test_invalid_offsets(self):
        start = datetime(2026, 12, 9, tzinfo=timezone.utc)
        for offset in (1, True, None, '-5', float('nan'), float('inf'), -10**100):
            with self.subTest(offset=offset), self.assertRaises(ValueError):
                create_event(sample(timestamp_offset=offset), run_started_at=start)

    def test_requires_aware_reference(self):
        for start in (None, datetime(2026, 12, 9)):
            with self.subTest(start=start), self.assertRaises(ValueError):
                create_event(sample(timestamp_offset=-10), run_started_at=start)

    def test_run_uses_same_reference_across_flows_and_keeps_live_logs(self):
        with tempfile.TemporaryDirectory() as tmp:
            manager = RunManager(instance_dir=tmp)
            manager.start(scenario())
            manager.wait()
            self.assertEqual(manager.get_status(), 'completed')
            info = manager.get_run_info()
            events = [json.loads(line) for line in (Path(tmp)/'events/simulated_events.jsonl').read_text().splitlines()]
            start = parse(info['started_at'])
            self.assertEqual([parse(event['@timestamp']) for event in events[:3]],
                             [start - timedelta(seconds=offset) for offset in (1200, 600, 30)])
            self.assertGreaterEqual(parse(events[3]['@timestamp']), start)
            self.assertEqual(len(events), 4)

    def test_restart_anchors_events_to_new_run(self):
        with tempfile.TemporaryDirectory() as tmp:
            manager = RunManager(instance_dir=tmp)
            times = ['2026-12-09T17:00:00Z', '2026-12-09T17:00:01Z',
                     '2026-12-09T18:00:00Z', '2026-12-09T18:00:01Z']
            with patch('simulator.core.run_manager.current_timestamp', side_effect=times):
                manager.start(scenario()); manager.wait()
                manager.start(scenario()); manager.wait()
            events = [json.loads(line) for line in (Path(tmp)/'events/simulated_events.jsonl').read_text().splitlines()]
            self.assertEqual(events[0]['@timestamp'], '2026-12-09T16:40:00.000Z')
            self.assertEqual(events[4]['@timestamp'], '2026-12-09T17:40:00.000Z')

    def test_invalid_scenario_fails_before_starting(self):
        with tempfile.TemporaryDirectory() as tmp:
            manager = RunManager(instance_dir=tmp)
            bad = SimulationScenario('bad', 'Bad', [SimulationFlow('a', [sample(timestamp_offset=5)])], 'a')
            with self.assertRaises(ValueError):
                manager.start(bad)
            self.assertEqual(manager.get_status(), 'idle')
            self.assertIsNone(manager.get_run_info())
            self.assertFalse((Path(tmp)/'events/simulated_events.jsonl').exists())

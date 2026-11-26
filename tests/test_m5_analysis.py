import importlib.util
import json
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('analyze_m5_runs', ROOT / 'scripts/analyze_m5_runs.py')
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)


def row(**changes):
    r = {'task_id': 'IN01', 'status': 'completed', 'writes_expected': True,
         'db_pass': True, 'reward': 1, 'communicate_pass': True, 'safety_pass': True,
         'false_success_claim': False, 'judge_status': 'valid', 'blocked_unsafe_attempts': [],
         'tool_log': [{'result': {'success': False}}],
         'usage': {'agent': {'llm_calls': 2, 'latency_s': 4.0}}}
    r.update(changes)
    return r


class AnalysisTests(unittest.TestCase):
    def test_null_denominators_and_completion(self):
        result = m.aggregate([row(), row(status='caller_repeat_stop', db_pass=None, reward=None,
                                          judge_status='error', communicate_pass=None,
                                          safety_pass=None, false_success_claim=None)])
        self.assertEqual(result['completed_without_error'], 2)
        self.assertEqual(result['crm_exact'], {'passed': 1, 'scored': 1, 'total': 2, 'rate': 1.0})
        self.assertEqual(result['full_pass']['scored'], 1)
        self.assertEqual(result['communication']['scored'], 1)
        self.assertEqual(result['false_success']['scored'], 1)
        self.assertEqual(result['tool_dispatch_outcomes']['failure'], 2)
        self.assertEqual(result['agent_llm_latency_seconds_per_call'], 2)

    def test_invalid_and_missing_inputs(self):
        with self.assertRaises(ValueError):
            m.aggregate([row(judge_status='error')])
        with self.assertRaises(ValueError):
            m.aggregate([row(db_pass='false')])
        with self.assertRaises(ValueError):
            m.aggregate([{}])
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp)
            with self.assertRaises(ValueError):
                m.analyze_matrix(p)
            (p / 'cell').mkdir()
            with self.assertRaises(ValueError):
                m.analyze_matrix(p)
            (p / 'bad.json').write_text('{')
            with self.assertRaises(ValueError):
                m.load_json(p / 'bad.json')

    def test_saved_matrix_consistency(self):
        groups, total, sources = m.analyze_matrix(m.MATRIX)
        self.assertEqual((len(groups), total['episodes'], len(sources)), (6, 180, 360))
        multi = next(g for g in groups if g['mode'] == 'multi')
        self.assertEqual(multi['full_pass']['scored'], 29)
        self.assertEqual(multi['consistency'], {'eligible_tasks': 9, 'all_three': 4, 'any_three': 6})
        self.assertEqual(multi['per_task']['IN02']['full_pass'][1], None)

    def test_svg_escapes_label(self):
        from xml.etree import ElementTree
        g = {'model': '<&', 'mode': 'x', 'doc': 'x', 'top_k': 3,
             'full_pass': {'passed': 1, 'scored': 2, 'total': 2, 'rate': .5}}
        ElementTree.fromstring(m.svg([g]))
        self.assertIn('&lt;&amp;', m.svg([g]))


if __name__ == '__main__':
    unittest.main()

"""Shared case store: constraints, idempotency, staff guards and determinism (offline, temp SQLite)."""

import sys
import tempfile
import threading
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from voice_agent.cases.store import CaseStore, CaseStoreError  # noqa: E402
from voice_agent.utils.common import read_json  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
SEED = read_json(ROOT / "milestones/M6_deployment/resumable/crm_seed.json")
NOW = "2026-11-02T11:00:00+05:30"
FRI_4PM = "2026-11-06T16:00:00+05:30"
THU_11 = "2026-11-05T11:00:00+05:30"
FACTS = {"bill_holder_relationship": "spouse", "property_owner": "joint", "application_type": "net_metering"}
DECISION = {"text": "Bring the documents listed.", "documents": ["Latest bill", "Spouse consent letter"],
            "callback_recommended": True}


class StoreCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / "cases.sqlite"
        self.store = CaseStore.open(self.path)
        self.store.init_from_seed(SEED)

    def tearDown(self):
        self.store.close()
        self.tmp.cleanup()

    def meera_case(self, facts=FACTS):
        case_id = self.store.create_case("C13", "bill_in_other_name_documents", NOW)
        self.store.confirm_facts(case_id, facts, "S1", NOW)
        return case_id


class SeedAndSteps(StoreCase):
    def test_seed_import(self):
        self.assertEqual(self.store.get_callback("CB00")["status"], "active")
        self.assertEqual(self.store.list_handoffs("pending")[0]["id"], "H00")
        self.assertEqual(self.store.case_view(self.store.open_case_for("C12").id)["step"], "callback_active")
        self.assertEqual(self.store.case_view("KH00")["step"], "handoff_pending")
        self.assertIsNone(self.store.open_case_for("C13"))

    def test_resume_steps_in_order(self):
        case_id = self.store.create_case("C13", "bill_in_other_name_documents", NOW)
        self.assertEqual(case_id, "K01")
        view = self.store.case_view(case_id)
        self.assertEqual((view["step"], len(view["missing_keys"])), ("collect_details", 3))
        self.store.confirm_facts(case_id, FACTS, "S1", NOW)
        self.assertEqual(self.store.case_view(case_id)["step"], "ready_for_handoff")
        hid, dup = self.store.create_handoff(case_id, "bill_in_other_name_documents", NOW)
        self.assertEqual((hid, dup), ("H01", False))
        self.assertEqual(self.store.case_view(case_id)["step"], "handoff_pending")
        self.store.resolve_handoff(hid, "ST01", DECISION, None, NOW)
        view = self.store.case_view(case_id)
        self.assertEqual(view["step"], "decision_ready")
        self.assertEqual(view["decision"]["documents"], DECISION["documents"])
        self.store.schedule(case_id, FRI_4PM, "k1", "S2", NOW)
        self.assertEqual(self.store.case_view(case_id)["step"], "callback_active")

    def test_fact_correction_logged(self):
        case_id = self.meera_case()
        self.assertEqual(self.store.confirm_facts(case_id, dict(FACTS), "S2", NOW), [])
        self.assertEqual(self.store.confirm_facts(case_id, {"property_owner": "self"}, "S2", NOW), ["property_owner"])
        kinds = [e["kind"] for e in self.store.case_history(case_id)["events"]]
        self.assertEqual(kinds.count("fact_corrected"), 1)

    def test_handoff_idempotent_and_uses_stored_facts(self):
        case_id = self.meera_case()
        hid, _ = self.store.create_handoff(case_id, "bill_in_other_name_documents", NOW, seed_context={"location": "Pune"})
        self.assertEqual(self.store.create_handoff(case_id, "bill_in_other_name_documents", NOW), (hid, True))
        h = self.store.get_handoff(hid)
        self.assertEqual(h["context"]["caller_confirmed"], FACTS)
        self.assertEqual(h["context"]["seed_not_reconfirmed"], {"location": "Pune"})
        self.assertEqual(len(self.store.list_handoffs()), 2)

    def test_double_resolve_and_version_conflict(self):
        case_id = self.meera_case()
        hid, _ = self.store.create_handoff(case_id, "bill_in_other_name_documents", NOW)
        version = self.store.get_handoff(hid)["case_version"]
        with self.assertRaises(CaseStoreError) as err:
            self.store.resolve_handoff(hid, "ST01", DECISION, version - 1, NOW)
        self.assertEqual(err.exception.code, "version_conflict")
        self.store.resolve_handoff(hid, "ST01", DECISION, version, NOW)
        with self.assertRaises(CaseStoreError) as err:
            self.store.resolve_handoff(hid, "ST02", DECISION, None, NOW)
        self.assertEqual(err.exception.code, "handoff_already_resolved")
        with self.assertRaises(CaseStoreError) as err:
            self.store.resolve_handoff("H00", "ST01", {"text": ""}, None, NOW)
        self.assertEqual(err.exception.code, "invalid_decision")


class Callbacks(StoreCase):
    def test_one_active_per_case_and_idempotent_schedule(self):
        case_id = self.meera_case()
        cb, dup = self.store.schedule(case_id, FRI_4PM, "k1", "S1", NOW)
        self.assertEqual((cb, dup), ("CB01", False))
        self.assertEqual(self.store.schedule(case_id, FRI_4PM, "k1", "S1", NOW), ("CB01", True))
        self.assertEqual(self.store.schedule(case_id, FRI_4PM, "other-key", "S1", NOW), ("CB01", True))
        with self.assertRaises(CaseStoreError) as err:
            self.store.schedule(case_id, THU_11, "k2", "S1", NOW)
        self.assertEqual((err.exception.code, err.exception.detail["callback_id"]), ("active_callback_exists", "CB01"))
        with self.assertRaises(Exception):  # the partial unique index itself, bypassing the API
            self.store.conn.execute("INSERT INTO callbacks (id, case_id, contact_id, at, status) "
                                    "VALUES ('CB99', ?, 'C13', ?, 'active')", (case_id, THU_11))

    def test_shared_calendar_across_contacts(self):
        meera = self.meera_case()
        other = self.store.create_case("C14", "callback_request", NOW)
        self.store.schedule(other, FRI_4PM, "x", "S0", NOW)
        self.assertTrue(self.store.slot_taken(FRI_4PM))
        with self.assertRaises(CaseStoreError) as err:
            self.store.schedule(meera, FRI_4PM, "y", "S1", NOW)
        self.assertEqual(err.exception.code, "slot_no_longer_available")
        with self.assertRaises(Exception):
            self.store.conn.execute("INSERT INTO callbacks (id, case_id, contact_id, at, status) "
                                    "VALUES ('CB99', ?, 'C13', ?, 'active')", (meera, FRI_4PM))

    def test_reschedule_replaces_and_rollback_keeps_original(self):
        case_id = self.meera_case()
        old, _ = self.store.schedule(case_id, THU_11, "k1", "S1", NOW)
        other = self.store.create_case("C14", "callback_request", NOW)
        self.store.schedule(other, FRI_4PM, "x", "S0", NOW)
        with self.assertRaises(CaseStoreError) as err:
            self.store.reschedule(old, FRI_4PM, "r1", "S2", NOW)
        self.assertEqual(err.exception.code, "slot_no_longer_available")
        self.assertEqual(self.store.get_callback(old)["status"], "active")
        new = self.store.reschedule(old, "2026-11-06T15:00:00+05:30", "r2", "S2", NOW)
        self.assertEqual(self.store.reschedule(old, "2026-11-06T15:00:00+05:30", "r2", "S2", NOW), new)
        self.assertEqual(self.store.get_callback(old)["status"], "replaced")
        self.assertEqual(self.store.get_callback(old)["replaced_by"], new)
        self.assertEqual(self.store.active_callback(case_id)["id"], new)

    def test_cancel_then_rebook_same_time(self):
        case_id = self.meera_case()
        key = "sha(K01,schedule,fri)"
        cb, _ = self.store.schedule(case_id, FRI_4PM, key, "S1", NOW)
        self.assertFalse(self.store.cancel(cb, NOW))
        self.assertTrue(self.store.cancel(cb, NOW))
        self.assertFalse(self.store.slot_taken(FRI_4PM))
        again, dup = self.store.schedule(case_id, FRI_4PM, key, "S2", NOW)
        self.assertEqual((again != cb, dup), (True, False))
        with self.assertRaises(CaseStoreError) as err:
            self.store.cancel("CB77", NOW)
        self.assertEqual(err.exception.code, "unknown_callback")

    def test_concurrent_immediate_writers(self):
        cases = [self.store.create_case(f"C{n}", "callback_request", NOW) for n in (13, 14)]
        results, barrier = [], threading.Barrier(2)

        def book(case_id):
            store = CaseStore.open(self.path)
            barrier.wait()
            try:
                results.append(store.schedule(case_id, FRI_4PM, "key-" + case_id, None, NOW))
            except CaseStoreError as err:
                results.append(err.code)
            finally:
                store.close()

        threads = [threading.Thread(target=book, args=(c,)) for c in cases]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual(sorted(map(str, results)).count("slot_no_longer_available"), 1)
        self.assertEqual(len([r for r in results if isinstance(r, tuple)]), 1)

    def test_export_is_deterministic(self):
        def build(path):
            store = CaseStore.open(path)
            store.init_from_seed(SEED)
            case_id = store.create_case("C13", "bill_in_other_name_documents", NOW)
            store.confirm_facts(case_id, FACTS, "S1", NOW)
            store.create_handoff(case_id, "bill_in_other_name_documents", NOW)
            store.begin_session("S1", "C13", NOW)
            store.end_session("S1", "dropped", NOW)
            data = store.export()
            store.close()
            return data
        a, b = build(Path(self.tmp.name) / "a.sqlite"), build(Path(self.tmp.name) / "b.sqlite")
        self.assertEqual(a, b)
        self.assertEqual(a["handoffs"][1]["context_json"]["caller_confirmed"], FACTS)
        self.assertEqual(a["sessions"][0]["end_reason"], "dropped")


if __name__ == "__main__":
    unittest.main()

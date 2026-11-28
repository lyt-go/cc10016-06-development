"""分样领用凭据的业务断言。

覆盖题目场景：一份 5 毫升母样、留样 2 毫升，两笔申请（2 毫升、3 毫升）同时到达；
核对总领取量、未获配申请及下次受理，用获配凭据登记研究成果，再重复提交同一送检编号。
"""
from __future__ import annotations

import sys
import threading
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.aliquot_store import aliquot_store
from app.cross_module import link_genetic_to_research
from app.services.aliquot import aliquot_service
from app.services.research_output import ResearchOutputService
from app.store import store


class AliquotScenarioBase(unittest.TestCase):
    MOTHER_ID = 4

    def setUp(self) -> None:
        aliquot_store.reset()
        mother = store.find("genetic_sample", self.MOTHER_ID)
        mother["母样余量"] = 5.0
        mother["留样量"] = 2.0
        mother["status"] = "已入库"
        # 清掉其他测试可能追加的成果，避免计数干扰。
        store.rows("research_output")[:] = store.rows("research_output")[:3]


class TestConcurrentRequests(AliquotScenarioBase):
    def test_total_allocated_and_rejected_request(self):
        first = aliquot_service.request(
            sample_id=self.MOTHER_ID, submission_no="SUB-A", amount=2, team="甲组")
        second = aliquot_service.request(
            sample_id=self.MOTHER_ID, submission_no="SUB-B", amount=3, team="乙组")

        self.assertTrue(first["ok"])
        self.assertEqual(first["本次扣减量"], 2)
        self.assertFalse(second["ok"])
        self.assertTrue(second["未获配"])
        self.assertEqual(second["本次扣减量"], 0)
        self.assertEqual(second["结论"], "需重新申请")
        self.assertEqual(second["下次受理"]["可受理量"], 1)
        self.assertEqual(second["下次受理"]["需补足"], 2)
        self.assertEqual(first["已签出总量"], 2)
        self.assertEqual(first["剩余可领用量"], 1)

        mother = store.find("genetic_sample", self.MOTHER_ID)
        self.assertEqual(mother["母样余量"], 3)
        self.assertGreaterEqual(mother["母样余量"], mother["留样量"])

    def test_repeated_request_deducts_once(self):
        aliquot_service.request(
            sample_id=self.MOTHER_ID, submission_no="SUB-A", amount=2, team="甲组")
        again = aliquot_service.request(
            sample_id=self.MOTHER_ID, submission_no="SUB-A", amount=2, team="甲组")
        self.assertTrue(again["ok"])
        self.assertTrue(again["重复提交"])
        self.assertEqual(again["本次扣减量"], 0)
        self.assertEqual(again["已签出总量"], 2)
        self.assertEqual(store.find("genetic_sample", self.MOTHER_ID)["母样余量"], 3)
        self.assertEqual(len(aliquot_store.rows()), 1)

    def test_concurrent_requests_never_break_reserve(self):
        results: list[dict] = []

        def submit(submission_no: str) -> None:
            results.append(aliquot_service.request(
                sample_id=self.MOTHER_ID, submission_no=submission_no, amount=3))

        threads = [threading.Thread(target=submit, args=(f"SUB-{i}",)) for i in range(4)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()

        self.assertEqual(sum(1 for item in results if item["ok"]), 1)
        mother = store.find("genetic_sample", self.MOTHER_ID)
        self.assertGreaterEqual(mother["母样余量"] + 1e-9, mother["留样量"])
        self.assertEqual(mother["母样余量"], 2)


class TestCertificateBindingAndReview(AliquotScenarioBase):
    def test_certificate_bound_to_its_mother(self):
        issued = aliquot_service.request(
            sample_id=self.MOTHER_ID, submission_no="SUB-A", amount=2)
        cert_no = issued["凭据"]["凭据编号"]
        other = aliquot_service.request(
            sample_id=3, submission_no="SUB-OTHER", amount=1)
        self.assertTrue(other["ok"])
        cert, reason = aliquot_service.valid_certificate(cert_no, sample_id=3)
        self.assertIsNone(cert)
        self.assertIn("只对应母样", reason)

    def test_review_uses_issue_snapshot_after_rule_change(self):
        issued = aliquot_service.request(
            sample_id=self.MOTHER_ID, submission_no="SUB-A", amount=2)
        cert_no = issued["凭据"]["凭据编号"]

        mother = store.find("genetic_sample", self.MOTHER_ID)
        mother["留样量"] = 3.0  # 提高留样线后，按新规则 3 毫升余量已不足
        cert, reason = aliquot_service.valid_certificate(
            cert_no, sample_id=self.MOTHER_ID, amount=2)
        self.assertIsNotNone(cert, reason)
        verified = aliquot_service.verify(cert_no, sample_id=self.MOTHER_ID, amount=2)
        self.assertTrue(verified["ok"])
        self.assertEqual(verified["签发时留样量"], 2)
        self.assertEqual(verified["当前留样量"], 3)

    def test_amount_mismatch_rejected(self):
        issued = aliquot_service.request(
            sample_id=self.MOTHER_ID, submission_no="SUB-A", amount=2)
        cert, reason = aliquot_service.valid_certificate(
            issued["凭据"]["凭据编号"], sample_id=self.MOTHER_ID, amount=3)
        self.assertIsNone(cert)
        self.assertIn("领取量不一致", reason)

    def test_duplicate_submission_on_other_mother_rejected(self):
        aliquot_service.request(sample_id=self.MOTHER_ID, submission_no="SUB-A", amount=2)
        result = aliquot_service.request(sample_id=3, submission_no="SUB-A", amount=1)
        self.assertFalse(result["ok"])
        self.assertIn("只能用于对应的实物母样", result["message"])


class TestResearchOutputRequiresCertificate(AliquotScenarioBase):
    def _send_for_test(self) -> None:
        store.find("genetic_sample", self.MOTHER_ID)["status"] = "已送检"

    def test_research_without_certificate_rejected(self):
        self._send_for_test()
        service = ResearchOutputService()
        entry, missing = service.create_entry({
            "成果标题": "无凭据成果", "研究主题": "遗传", "作者团队": "甲组",
        })
        self.assertIsNone(entry)
        self.assertEqual(missing, [])
        self.assertIn("分样领用凭据", service.last_create_error or "")

    def test_cross_link_without_certificate_rejected(self):
        self._send_for_test()
        result = link_genetic_to_research(self.MOTHER_ID)
        self.assertIn("error", result)

    def test_research_records_original_mother_and_amount(self):
        self._send_for_test()
        issued = aliquot_service.request(
            sample_id=self.MOTHER_ID, submission_no="SUB-A", amount=2)
        cert_no = issued["凭据"]["凭据编号"]

        result = link_genetic_to_research(
            self.MOTHER_ID, certificate_no=cert_no, amount=2)
        self.assertTrue(result.get("created"))
        output = result["research_output"]
        self.assertEqual(output["分样凭据编号"], cert_no)
        self.assertEqual(output["引用母样id"], self.MOTHER_ID)
        self.assertEqual(output["引用领取量"], 2)

    def test_research_can_be_reviewed_after_rule_change(self):
        self._send_for_test()
        issued = aliquot_service.request(
            sample_id=self.MOTHER_ID, submission_no="SUB-A", amount=2)
        cert_no = issued["凭据"]["凭据编号"]
        store.find("genetic_sample", self.MOTHER_ID)["留样量"] = 4.9
        result = link_genetic_to_research(
            self.MOTHER_ID, certificate_no=cert_no, amount=2)
        self.assertTrue(result.get("created"), result.get("error"))


class TestWarehouseTakeover(AliquotScenarioBase):
    def test_takeover_and_release_pending_certificate(self):
        issued = aliquot_service.request(
            sample_id=self.MOTHER_ID, submission_no="SUB-A", amount=2)
        cert_id = issued["凭据"]["id"]
        self.assertEqual(issued["凭据"]["status"], "待发放")

        cert, message = aliquot_service.takeover(cert_id, "库管王")
        self.assertIsNotNone(cert)
        self.assertEqual(cert["接管人"], "库管王")

        cert, message = aliquot_service.release(cert_id, "库管王")
        self.assertIsNotNone(cert)
        self.assertEqual(cert["status"], "已发放")
        self.assertEqual(cert["发放人"], "库管王")

        # 已发放不能再接管
        cert, message = aliquot_service.takeover(cert_id, "库管李")
        self.assertIsNone(cert)

    def test_availability_reports_reserve_line(self):
        availability = aliquot_service.availability(self.MOTHER_ID)
        self.assertEqual(availability["可领用量"], 3)
        self.assertEqual(availability["留样线满足"], True)

    def test_immature_sample_cannot_issue(self):
        mother = store.find("genetic_sample", 1)
        mother["母样余量"] = 5.0
        mother["留样量"] = 2.0
        result = aliquot_service.request(
            sample_id=1, submission_no="SUB-EARLY", amount=1)
        self.assertFalse(result["ok"])
        self.assertIn("尚未采集", result["message"])

    def test_request_must_be_positive(self):
        result = aliquot_service.request(
            sample_id=self.MOTHER_ID, submission_no="SUB-ZERO", amount=0)
        self.assertFalse(result["ok"])


class TestRegistryStillIntact(unittest.TestCase):
    def test_aliquot_is_not_a_business_module(self):
        self.assertNotIn("aliquot", store.module_names())
        self.assertEqual(len(store.module_names()), 18)


if __name__ == "__main__":
    unittest.main(verbosity=2)

"""Offline tests for the paperdesk-agy kit (no agy, no PaperDesk server needed)."""
import importlib
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))

import agy_session  # noqa: E402
import pd_deliver  # noqa: E402
import prompts  # noqa: E402

SLUG = "loopdrive_0123abcd"


def valid_summary(extra=""):
    body = "이 절은 방법을 설명한다. 모델은 입력 영상을 받아 궤적을 출력한다(§3.1 · PDF 3쪽).\n" * 12
    sections = "\n".join(f"## {n}. 절 {n}\n\n{body}" for n in range(1, 7))
    return (
        "## [ 30초 아침 브리핑 ]\n\n"
        "- 분야: 자율주행 계획\n"
        "- 주제: 반복 트랜스포머 플래너의 모듈별 가중치 공유가 성능에 미치는 영향 평가\n"
        "- 방법론:\n"
        "  - 인코더를 증류·동결하고 저랭크 적응 학습을 수행함\n"
        "  - 세 가지 벤치마크에서 비교함\n\n"
        f"요약 문장이다(표 1 · PDF 5쪽).\n\n{sections}\n{extra}"
    )


class CheckSummaryTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        os.environ["PDAGY_EXTRACTED_ROOT"] = self.tmp.name

    def tearDown(self):
        self.tmp.cleanup()
        os.environ.pop("PDAGY_EXTRACTED_ROOT", None)

    def errors(self, md):
        return pd_deliver.check_summary(md)[0]

    def test_valid_summary_passes_and_reads_calendar(self):
        errors, _, cal = pd_deliver.check_summary(valid_summary())
        self.assertEqual(errors, [])
        self.assertEqual(cal["field"], "자율주행 계획")
        self.assertEqual(len(cal["method"]), 2)

    def test_line_starting_with_number_is_rejected(self):
        md = valid_summary("1. 증류: 블록을 증류한다(§D · PDF 17쪽).\n")
        self.assertTrue(any("section heading" in e for e in self.errors(md)))

    def test_step_bullet_is_accepted(self):
        md = valid_summary("- 1단계(증류): 블록을 증류한다(§D · PDF 17쪽).\n")
        self.assertEqual(self.errors(md), [])

    def test_bad_citations_are_rejected(self):
        for cite in ("PDF 3, 7쪽", "표 5b · PDF 7쪽", "표 4"):
            with self.subTest(cite=cite):
                self.assertTrue(self.errors(valid_summary(f"근거가 있다({cite}).\n")))

    def test_two_digit_table_citation_is_accepted(self):
        self.assertEqual(self.errors(valid_summary("근거가 있다(표 13 · PDF 23쪽).\n")), [])

    def test_backtick_math_is_rejected(self):
        self.assertTrue(self.errors(valid_summary("식은 `\\(x\\)`이다.\n")))

    def test_missing_figure_file_is_rejected(self):
        md = valid_summary(f"![그림 2 · PDF 4쪽](/figures/{SLUG}/figures/fig_02_p04.png)\n")
        self.assertTrue(any("Figure file not found" in e for e in self.errors(md)))

    def test_existing_figure_file_is_accepted(self):
        fig = Path(self.tmp.name) / SLUG / "figures"
        fig.mkdir(parents=True)
        (fig / "fig_02_p04.png").write_bytes(b"\x89PNG")
        md = valid_summary(f"![그림 2 · PDF 4쪽](/figures/{SLUG}/figures/fig_02_p04.png)\n")
        self.assertEqual(self.errors(md), [])

    def test_strict_length_is_tighter(self):
        long_md = valid_summary("추가 설명 문장이다. " * 250)
        self.assertEqual(pd_deliver.check_summary(long_md, strict_length=False)[0], [])
        self.assertTrue(pd_deliver.check_summary(long_md, strict_length=True)[0])


class SettingsAndPromptsTest(unittest.TestCase):
    def test_session_settings_deny_network_and_mcp(self):
        settings = agy_session.build_settings(["command(python x)"], ["read_file(C:\\Users)"])
        self.assertEqual(settings["toolPermission"], "request-review")
        self.assertIn("read_url(*)", settings["permissions"]["deny"])
        self.assertIn("mcp(*)", settings["permissions"]["deny"])
        self.assertIn("read_file(C:\\Users)", settings["permissions"]["deny"])
        self.assertEqual(settings["permissions"]["allow"], ["command(python x)"])

    def test_model_and_executable_come_from_environment(self):
        with mock.patch.dict(os.environ, {"PDAGY_MODEL": "my-model", "PDAGY_AGY": "agy-test"}):
            module = importlib.reload(agy_session)
            self.assertEqual(module.MODEL, "my-model")
            self.assertEqual(module.AGY, "agy-test")
        importlib.reload(agy_session)

    def test_prompts_have_no_placeholders_left(self):
        for template in (prompts.DRAFT, prompts.VERIFY, prompts.DELIVER):
            text = prompts.render(template, r"C:\tools")
            for token in ("{SCOPE}", "{RULES}", "{META_RULES}", "{T}", "{AUDIENCE}"):
                self.assertNotIn(token, text)
        self.assertIn("1단계", prompts.RULES)

    def test_no_personal_paths_in_scripts(self):
        for path in SCRIPTS.glob("*.py"):
            text = path.read_text(encoding="utf-8")
            for needle in ("ADMIN", "Dropbox", "OpenSource"):
                self.assertNotIn(needle, text, f"{needle} in {path.name}")


class DataDirTest(unittest.TestCase):
    def test_data_and_extractor_dirs(self):
        import paperdesk_agy

        with mock.patch.dict(os.environ, {"PAPERDESK_DATA_DIR": r"D:\pd", "PDAGY_EXTRACTOR_DIR": ""}, clear=False):
            data = paperdesk_agy.default_data_dir()
            self.assertEqual(data, Path(r"D:\pd"))
            with mock.patch.dict(os.environ, {"PAPERDESK_APP_ROOT": r"E:\app"}):
                self.assertEqual(paperdesk_agy.default_extractor_dir(data), Path(r"E:\app") / "extractor")
        with mock.patch.dict(os.environ, {"PDAGY_EXTRACTOR_DIR": r"F:\ex"}):
            self.assertEqual(paperdesk_agy.default_extractor_dir(Path("x")), Path(r"F:\ex"))


if __name__ == "__main__":
    unittest.main()

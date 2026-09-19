from pathlib import Path

from modgen_lite.pipeline import classify_and_select


ROOT = Path(__file__).resolve().parents[1]
CATALOG = ROOT / "config" / "template_catalog.json"
PROFILE = ROOT / "config" / "generic_profile.json"


def test_current_mirror_is_selected_without_layout_side_effects():
    result = classify_and_select(
        ROOT / "examples" / "synthetic_current_mirror.sp",
        catalog_path=CATALOG,
        profile_path=PROFILE,
    )

    assert result["report"]["graphSummary"]["structuresByType"] == {
        "current_mirror": 1
    }
    assert result["selection"]["status"] == "OK"
    assert result["selection"]["candidateCount"] == 1
    assert result["selection"]["candidates"][0]["templateId"] == (
        "current_mirror_demo_v0"
    )


def test_diff_pair_is_selected_with_a_separate_template():
    result = classify_and_select(
        ROOT / "examples" / "synthetic_diff_pair.sp",
        catalog_path=CATALOG,
        profile_path=PROFILE,
    )

    assert result["report"]["graphSummary"]["structuresByType"] == {"diff_pair": 1}
    assert result["selection"]["candidateCount"] == 1
    assert result["selection"]["candidates"][0]["templateId"] == "diff_pair_demo_v0"

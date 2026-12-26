import codegen_chat as cg
import codegen_check as CC
import codegen_llm as CL
import codegen_worker as CW
import engine_config

SPEC = cg.make_spec("m1", {})


def test_small_talk_and_view_requests_never_rewrite_a_model():
    for text in ("thanks", "nice, thank you", "that looks great", "explode it", "can you explode the car?"):
        assert cg.chat_only(text, True), text
    for text in ("make the door bigger", "thanks, now add a spoiler", "ok make it red", "yes", "add an engine"):
        assert cg.chat_only(text, True) is None, text


def test_edits_help_and_new_vehicles_are_told_apart():
    assert cg.pre_plan_mode("make the door wider", SPEC) == "revise"
    assert cg.pre_plan_mode("I don't understand", SPEC) is None
    assert cg.pre_plan_mode("build me a car with an engine", SPEC) == "start"


def test_drawing_requests_keep_the_building_pipeline():
    assert engine_config.is_specialised("I need construction drawings for a bungalow")
    assert engine_config.is_specialised("blueprint of a 3 bedroom house")
    assert not engine_config.is_specialised("build me a house")


def test_named_car_gets_its_real_size():
    assert "Lamborghini" in CL.size_hint("build a lamborghini with an engine")
    assert CL.size_hint("a bracket 100 mm wide") == ""


def test_explode_declaration():
    assert CC.parse_explode('EXPLODE = {"door": [0, 1, 0]}') == {"door": [0, 1, 0]}
    assert CC.parse_explode("x = 1") == {}


class Solid:
    def __init__(self, lo, hi):
        self.lo, self.hi = lo, hi

    def intersect(self, other):
        return Solid(max(self.lo, other.lo), min(self.hi, other.hi))

    def Volume(self):
        return max(0.0, self.hi - self.lo)


def test_every_clash_is_reported_by_name():
    try:
        CW.check_overlaps([Solid(0, 5), Solid(4, 9), Solid(8, 12)], names=["body", "door", "wheel"])
    except CW.CodeError as e:
        assert "body and door" in str(e) and "door and wheel" in str(e)
    else:
        raise AssertionError("overlap accepted")


def test_code_model_explodes_piece_by_piece():
    import pytest
    pytest.importorskip("fastapi")
    import vehicle_api

    def box(x):
        v = [[x + a, b, c] for a in (0, 10) for b in (0, 10) for c in (0, 10)]
        return v, [[0, 1, 2], [4, 5, 6]]

    pieces = [{"name": n, "v": box(x)[0], "t": box(x)[1]} for n, x in (("body", 0), ("door", 11), ("wheel", 22))]
    out = vehicle_api.code_explode(pieces, {"door": [0, 1, 0]})
    assert [p["name"] for p in out["parts"]] == ["body", "door", "wheel"]

from codecheck_agent.tools import calc_egress_width, check_compartment_area


def test_egress_width_from_area_and_density():
    r = calc_egress_width("地上1-2层", area=2000, density=0.6)  # 2000 × 0.6 = 1200 人
    assert r["疏散人数"] == 1200
    assert r["所需总净宽度_m"] == 7.8  # 1200 ÷ 100 × 0.65，正好检验浮点误差有没有处理好


def test_egress_width_invalid_rating():
    assert "error" in calc_egress_width("地上3层", fire_rating="四级", people=100)


def test_compartment_with_sprinkler_doubles():
    r = check_compartment_area("高层", "一、二级", has_sprinkler=True, area=2800)
    assert r["最大允许建筑面积_m2"] == 3000
    assert r["是否满足"] is True
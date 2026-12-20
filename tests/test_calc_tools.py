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


def test_compartment_equipment_room():
    # 地下设备用房：表 5.3.1 备注 1000m²，设自动灭火系统后增加 1.0 倍
    r = check_compartment_area("地下或半地下设备用房", "一级", True)
    assert r["基本限值_m2"] == 1000
    assert r["最大允许建筑面积_m2"] == 2000


def test_compartment_underground_hints_equipment_room():
    # 选了普通地下室时，要提醒设备用房另有规定
    r = check_compartment_area("地下或半地下", "一级", True)
    assert "设备用房" in r["提示"]
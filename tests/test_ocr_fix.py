from codecheck_agent.ocr_fix import clean_text


def test_fix_yi_class_and_grade():
    assert clean_text("严禁设置在甲、Z 类仓库内") == "严禁设置在甲、乙类仓库内"
    assert clean_text("应采用Z 级防火门") == "应采用乙级防火门"


def test_do_not_guess_z_before_other_chars():
    # 这里的 Z 其实是注释编号「2」，规则不应该把它改成「乙」
    assert clean_text("，Z轻型木结构建筑") == "，Z轻型木结构建筑"


def test_fix_zero_and_decimal_space():
    assert clean_text("不应小于O. 90m") == "不应小于0.90m"


def test_fix_area_units():
    assert clean_text("不应大于200ni且") == "不应大于200m²且"
    assert clean_text("大于3000旷的商店") == "大于3000m²的商店"


def test_keep_normal_text():
    assert clean_text("RABT标准升温曲线") == "RABT标准升温曲线"

def test_fix_celsius_glued_to_number():
    # 「250」和「0C」被拆在两行，拼起来变成「2500C」，要还原成 250℃
    assert clean_text("钢筋的温度超过2500C ，或者") == "钢筋的温度超过250℃ ，或者"


def test_fix_jiru_without_touching_designer():
    assert clean_text("可不计人建筑高度") == "可不计入建筑高度"
    assert clean_text("设计人员应") == "设计人员应"


def test_fix_two_recognized_as_z():
    assert clean_text("应能在Z50 0C下连续正常运行") == "应能在250℃下连续正常运行"


def test_stair_ge():
    # 真实例子：5.5.12「封闭楼梯阁」
    assert clean_text("应采用封闭楼梯阁。") == "应采用封闭楼梯间。"


def test_arrow_to_yi():
    # 真实例子：1.0.4 条文说明「同→建筑物」、3.1.2「同→座厂房」
    assert clean_text("当在同→建筑物内设置") == "当在同一建筑物内设置"


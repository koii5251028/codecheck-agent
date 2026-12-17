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
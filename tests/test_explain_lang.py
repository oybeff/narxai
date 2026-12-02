from ml import explain as ex


def test_uz_template_and_guard():
    f = {"change_pct": 12.5, "expected_pct": 3.1, "unexplained_pct": 9.4, "z": 4.2}
    t = ex.template("unexplained", f, "uz")
    assert "12.5%" in t
    assert not ex.validate(t, f, "uz")
    assert "qonun buzilgani haqida da'vo" in ex.validate(t + " Bu noqonuniy.", f, "uz")
    assert any("lotin" in i for i in ex.validate(t + " Цена выросла.", f, "uz"))


def test_cache_key_ru_unchanged_uz_distinct():
    f = {"a": 1}
    assert ex._key("x", f) == ex._key("x", f, "ru") != ex._key("x", f, "uz")

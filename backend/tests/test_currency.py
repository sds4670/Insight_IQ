from app.answer import currency_for

META = {
    "UnitPrice": {"unit": "money", "currency": "GBP", "confirmed": True},
    "Quantity": {"unit": "count", "currency": None, "confirmed": True},
    "Other": {"unit": "none", "currency": None, "confirmed": True},
    "Unconf": {"unit": "money", "currency": "GBP", "confirmed": False},
}


def test_a_direct_money_aggregate():
    for fn in ("SUM", "AVG", "MIN", "MAX"):
        assert currency_for(f"SELECT {fn}(UnitPrice) FROM data", META, []) == "GBP"


def test_b_count_times_money():
    assert currency_for("SELECT SUM(Quantity*UnitPrice) FROM data", META, []) == "GBP"
    assert currency_for("SELECT AVG(Quantity*UnitPrice) FROM data", META, []) == "GBP"


def test_c_identical_saved_metric():
    saved = [{"sql": "SELECT SUM(UnitPrice)/COUNT(*) AS aov FROM data", "currency": "GBP"}]
    assert currency_for("SELECT SUM(UnitPrice)/COUNT(*) AS aov FROM data", META, saved) == "GBP"
    # same shape but NOT a saved metric -> division is not (a) or (b) -> no currency
    assert currency_for("SELECT SUM(UnitPrice)/COUNT(*) AS aov FROM data", META, []) is None


def test_negative_money_times_money():
    assert currency_for("SELECT SUM(UnitPrice*UnitPrice) FROM data", META, []) is None


def test_negative_derived_arithmetic():
    assert currency_for("SELECT SUM(UnitPrice)/COUNT(*) FROM data", META, []) is None


def test_negative_unconfirmed_column():
    assert currency_for("SELECT SUM(Unconf) FROM data", META, []) is None


def test_negative_count_only():
    assert currency_for("SELECT SUM(Quantity) FROM data", META, []) is None

from app.normalize import parse_price

def test_single_price():
    assert parse_price("₹350")==(350,350)

def test_range():
    assert parse_price("₹1800-₹2900") == (1800, 2900)

def test_space_after_rupee():
    assert parse_price("₹ 200-500") == (200, 500)

def test_free():
    assert parse_price("Free") == (0,0)

def test_free_for_children():
    assert parse_price("Free for children under 10, ₹100 per Adult") == (100, 100)

def test_missing_price():
    assert parse_price(None) == None

def test_rupee_without_number():
    assert parse_price("₹, ask") == None

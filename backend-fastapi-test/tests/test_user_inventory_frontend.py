from pathlib import Path


REPOSITORY_ROOT = Path(__file__).resolve().parents[2]


def test_staff_inventory_page_uses_staff_inventory_api_contract():
    inventory_page = (REPOSITORY_ROOT / "USER/pages/inventory.html").read_text(
        encoding="utf-8"
    )
    inventory_script = (REPOSITORY_ROOT / "USER/js/inventory.js").read_text(
        encoding="utf-8"
    )

    assert '<script src="../js/inventory.js"></script>' in inventory_page
    assert 'staffApiFetch("/api/staff/inventory")' in inventory_script
    assert "window.sindayStaffApiFetch" in inventory_script
    assert "product.category_name" in inventory_script
    assert "product.stock_quantity" in inventory_script
    assert "product.selling_price" in inventory_script
    assert "user_inventory.php" not in inventory_script

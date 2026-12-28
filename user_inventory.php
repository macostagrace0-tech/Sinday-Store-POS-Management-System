
<?php
require_once __DIR__ . "/auth/staff_session.php";
startStaffSession();
require_once "config/database/database.php";

header("Content-Type: application/json");
if (!isset($_SESSION["user_id"]) || ($_SESSION["role"] ?? null) !== "staff") {
    http_response_code(401);
    echo json_encode(["success" => false, "message" => "Staff login required."]);
    exit;
}


$sql = "
    SELECT
        p.product_id,
        p.product_code,
        p.product_name,
        p.description,
        p.selling_price,
        p.stock_quantity,
        p.unit,
        p.low_stock_threshold,
        p.product_image,
        c.category_name
    FROM products p
    LEFT JOIN categories c
        ON p.category_id = c.category_id
    WHERE p.product_status = 'active'
      AND (
          c.category_id IS NULL
          OR LOWER(TRIM(c.category_name)) <> 'grocery'
      )
    ORDER BY p.product_name ASC
";

$result = $conn->query($sql);

if (!$result) {
    http_response_code(500);

    echo json_encode([
        "success" => false,
        "message" => "Unable to retrieve inventory."
    ]);

    exit;
}

$products = [];

while ($row = $result->fetch_assoc()) {
    $products[] = [
        "product_id" => (int) $row["product_id"],
        "product_code" => $row["product_code"],
        "product_name" => $row["product_name"],
        "description" => $row["description"],
        "category" => $row["category_name"] ?? "Uncategorized",
        "price" => (float) $row["selling_price"],
        "stock" => (int) $row["stock_quantity"],
        "unit" => $row["unit"],
        "low_stock_threshold" => (int) $row["low_stock_threshold"],
        "product_image" => $row["product_image"]
    ];
}

echo json_encode([
    "success" => true,
    "products" => $products
]);

$conn->close();

?>

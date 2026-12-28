
<?php
require_once __DIR__ . "/auth/admin_session.php";
startAdminSession();
require_once "config/database/database.php";

header("Content-Type: application/json");
if (!isset($_SESSION["user_id"]) || ($_SESSION["role"] ?? null) !== "admin") {
    http_response_code(401);
    echo json_encode(["success" => false, "message" => "Admin login required."]);
    exit;
}

// Only logged-in Admin accounts can access this file.
// Retrieve categories.
$categoryQuery = "
    SELECT category_id, category_name
    FROM categories
    WHERE LOWER(TRIM(category_name)) <> 'grocery'
    ORDER BY category_name ASC
";

$categoryResult = $conn->query($categoryQuery);

if (!$categoryResult) {
    http_response_code(500);

    echo json_encode([
        "success" => false,
        "message" => "Unable to retrieve categories."
    ]);

    exit;
}

$categories = [];

while ($row = $categoryResult->fetch_assoc()) {
    $categories[] = $row;
}

// Retrieve active and deleted products for the admin inventory.
$productQuery = "
    SELECT
        p.product_id,
        p.product_code,
        p.product_name,
        p.category_id,
        c.category_name,
        p.description,
        p.cost_price,
        p.selling_price,
        p.stock_quantity,
        (p.cost_price * p.stock_quantity) AS total_cost,
        (p.selling_price * p.stock_quantity) AS total_sales,
        ((p.selling_price - p.cost_price) * p.stock_quantity) AS potential_profit,
        p.unit,
        p.low_stock_threshold,
        p.product_image,
        p.product_status
    FROM products p
    LEFT JOIN categories c
        ON p.category_id = c.category_id
    WHERE c.category_id IS NULL
       OR LOWER(TRIM(c.category_name)) <> 'grocery'
    ORDER BY p.product_name ASC
";

$productResult = $conn->query($productQuery);

if (!$productResult) {
    http_response_code(500);

    echo json_encode([
        "success" => false,
        "message" => "Unable to retrieve products."
    ]);

    exit;
}

$products = [];
$deletedProducts = [];

while ($row = $productResult->fetch_assoc()) {
    if ($row["product_status"] === "active") {
        $products[] = $row;
    } else {
        $deletedProducts[] = $row;
    }
}

echo json_encode([
    "success" => true,
    "categories" => $categories,
    "products" => $products,
    "deletedProducts" => $deletedProducts
]);

$conn->close();

?>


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
// Get report filters.
$reportType = $_GET["type"] ?? "sales";
$startDate = $_GET["start_date"] ?? date("Y-m-01");
$endDate = $_GET["end_date"] ?? date("Y-m-d");
$category = trim($_GET["category"] ?? "");
$search = trim($_GET["search"] ?? "");

// Allowed report types.
$allowedReports = ["sales", "inventory", "best-selling"];

if (!in_array($reportType, $allowedReports, true)) {
    http_response_code(400);

    echo json_encode([
        "success" => false,
        "message" => "Invalid report type."
    ]);

    exit;
}

// Validate date format.
$datePattern = "/^\d{4}-\d{2}-\d{2}$/";

if (
    !preg_match($datePattern, $startDate) ||
    !preg_match($datePattern, $endDate) ||
    $startDate > $endDate
) {
    http_response_code(400);

    echo json_encode([
        "success" => false,
        "message" => "Invalid date range."
    ]);

    exit;
}

// Send JSON response.
function sendResponse($data) {
    echo json_encode($data);
    exit;
}

// =====================================================
// SALES REPORT
// =====================================================

if ($reportType === "sales") {

    // Sales summary.
    $sql = "
        SELECT
            COUNT(DISTINCT s.sale_id) AS total_transactions,
            COALESCE(SUM(s.total_amount), 0) AS total_sales,
            COALESCE(SUM(s.total_amount - s.discount), 0) AS total_earnings
        FROM sales s
        WHERE s.sale_status = 'completed'
          AND DATE(s.sale_date) BETWEEN ? AND ?
    ";

    $stmt = $conn->prepare($sql);

    $stmt->bind_param("ss", $startDate, $endDate);
    $stmt->execute();

    $summary = $stmt->get_result()->fetch_assoc();

    $stmt->close();

    // Total items sold.
    $sql = "
        SELECT
            COALESCE(SUM(sd.quantity), 0) AS items_sold
        FROM sale_details sd
        INNER JOIN sales s
            ON sd.sale_id = s.sale_id
        WHERE s.sale_status = 'completed'
          AND DATE(s.sale_date) BETWEEN ? AND ?
    ";

    $stmt = $conn->prepare($sql);

    $stmt->bind_param("ss", $startDate, $endDate);
    $stmt->execute();

    $items = $stmt->get_result()->fetch_assoc();

    $stmt->close();

    // Historical unit costs are captured on each sale detail at checkout.
    $cogsSql = "
        SELECT COALESCE(SUM(sd.quantity * sd.unit_cost), 0) AS cogs
        FROM sale_details sd
        INNER JOIN sales s ON s.sale_id = sd.sale_id
        WHERE s.sale_status = 'completed'
          AND DATE(s.sale_date) BETWEEN ? AND ?
    ";
    $stmt = $conn->prepare($cogsSql);
    $stmt->bind_param("ss", $startDate, $endDate);
    $stmt->execute();
    $cogs = (float) $stmt->get_result()->fetch_assoc()["cogs"];
    $stmt->close();

    // Sales by category.
    $sql = "
        SELECT
            COALESCE(c.category_name, 'Uncategorized') AS category,
            SUM(sd.line_total) AS revenue
        FROM sale_details sd
        INNER JOIN sales s
            ON sd.sale_id = s.sale_id
        INNER JOIN products p
            ON sd.product_id = p.product_id
        LEFT JOIN categories c
            ON p.category_id = c.category_id
        WHERE s.sale_status = 'completed'
          AND DATE(s.sale_date) BETWEEN ? AND ?
          AND (? = '' OR c.category_name = ?)
          AND (
              ? = ''
              OR p.product_name LIKE CONCAT('%', ?, '%')
              OR s.receipt_number LIKE CONCAT('%', ?, '%')
          )
        GROUP BY c.category_id, c.category_name
        ORDER BY revenue DESC
    ";

    $stmt = $conn->prepare($sql);

    $stmt->bind_param(
        "sssssss",
        $startDate,
        $endDate,
        $category,
        $category,
        $search,
        $search,
        $search
    );

    $stmt->execute();

    $categoryResult = $stmt->get_result();

    $categories = [];

    while ($row = $categoryResult->fetch_assoc()) {
        $categories[] = [
            "category" => $row["category"],
            "revenue" => (float) $row["revenue"]
        ];
    }

    $stmt->close();

    // Detailed sales transactions.
    $sql = "
        SELECT
            s.sale_id,
            s.receipt_number,
            s.sale_date,
            s.total_amount,
            s.payment_method,
            s.sale_status,
            COALESCE(u.full_name, 'Unknown') AS cashier,
            COUNT(sd.detail_id) AS product_lines,
            COALESCE(SUM(sd.quantity), 0) AS items_sold,
            GROUP_CONCAT(
                DISTINCT sd.product_name
                ORDER BY sd.product_name
                SEPARATOR ', '
            ) AS products,
            GROUP_CONCAT(
                DISTINCT c.category_name
                SEPARATOR ','
            ) AS categories
        FROM sales s
        LEFT JOIN users u
            ON s.user_id = u.user_id
        LEFT JOIN sale_details sd
            ON s.sale_id = sd.sale_id
        LEFT JOIN products p
            ON sd.product_id = p.product_id
        LEFT JOIN categories c
            ON p.category_id = c.category_id
        WHERE s.sale_status = 'completed'
          AND DATE(s.sale_date) BETWEEN ? AND ?
          AND (
              ? = ''
              OR FIND_IN_SET(?, GROUP_CONCAT(DISTINCT c.category_name))
          )
          AND (
              ? = ''
              OR s.receipt_number LIKE CONCAT('%', ?, '%')
              OR u.full_name LIKE CONCAT('%', ?, '%')
              OR sd.product_name LIKE CONCAT('%', ?, '%')
          )
        GROUP BY s.sale_id
        ORDER BY s.sale_date DESC
    ";

    // Use a simpler query with category and search filtering.
    $sql = "
        SELECT
            s.sale_id,
            s.receipt_number,
            s.sale_date,
            s.total_amount,
            s.payment_method,
            s.sale_status,
            COALESCE(u.full_name, 'Unknown') AS cashier,
            COUNT(sd.detail_id) AS product_lines,
            COALESCE(SUM(sd.quantity), 0) AS items_sold,
            GROUP_CONCAT(
                DISTINCT sd.product_name
                ORDER BY sd.product_name
                SEPARATOR ', '
            ) AS products,
            GROUP_CONCAT(
                DISTINCT c.category_name
                SEPARATOR ','
            ) AS categories
        FROM sales s
        LEFT JOIN users u
            ON s.user_id = u.user_id
        LEFT JOIN sale_details sd
            ON s.sale_id = sd.sale_id
        LEFT JOIN products p
            ON sd.product_id = p.product_id
        LEFT JOIN categories c
            ON p.category_id = c.category_id
        WHERE s.sale_status = 'completed'
          AND DATE(s.sale_date) BETWEEN ? AND ?
          AND (
              ? = ''
              OR s.receipt_number LIKE CONCAT('%', ?, '%')
              OR u.full_name LIKE CONCAT('%', ?, '%')
              OR sd.product_name LIKE CONCAT('%', ?, '%')
          )
        GROUP BY s.sale_id
        HAVING
            ? = ''
            OR SUM(
                CASE WHEN c.category_name = ? THEN 1 ELSE 0 END
            ) > 0
        ORDER BY s.sale_date DESC
    ";

    $stmt = $conn->prepare($sql);

    $stmt->bind_param(
        "ssssssss",
        $startDate,
        $endDate,
        $search,
        $search,
        $search,
        $search,
        $category,
        $category
    );

    $stmt->execute();

    $salesResult = $stmt->get_result();

    $sales = [];

    while ($row = $salesResult->fetch_assoc()) {
        $row["total_amount"] = (float) $row["total_amount"];
        $row["items_sold"] = (int) $row["items_sold"];
        $row["product_lines"] = (int) $row["product_lines"];

        $sales[] = $row;
    }

    $stmt->close();

    // Daily sales chart.
    $sql = "
        SELECT
            DATE(s.sale_date) AS sale_day,
            SUM(s.total_amount) AS daily_sales,
            COUNT(s.sale_id) AS transactions,
            COALESCE(
                SUM(s.total_amount - s.discount),
                0
            ) AS daily_earnings
        FROM sales s
        WHERE s.sale_status = 'completed'
          AND DATE(s.sale_date) BETWEEN ? AND ?
        GROUP BY DATE(s.sale_date)
        ORDER BY sale_day ASC
    ";

    $stmt = $conn->prepare($sql);

    $stmt->bind_param("ss", $startDate, $endDate);
    $stmt->execute();

    $chartResult = $stmt->get_result();

    $chart = [];

    while ($row = $chartResult->fetch_assoc()) {
        $chart[] = [
            "sale_day" => $row["sale_day"],
            "daily_sales" => (float) $row["daily_sales"],
            "transactions" => (int) $row["transactions"],
            "daily_earnings" => (float) $row["daily_earnings"]
        ];
    }

    $stmt->close();

    sendResponse([
        "success" => true,
        "report_type" => "sales",
        "summary" => [
            "total_sales" => (float) $summary["total_sales"],
            "total_earnings" => (float) $summary["total_earnings"],
            "cogs" => $cogs,
            "actual_gross_profit" => (float) $summary["total_earnings"] - $cogs,
            "items_sold" => (int) $items["items_sold"],
            "total_transactions" => (int) $summary["total_transactions"]
        ],
        "categories" => $categories,
        "sales" => $sales,
        "chart" => $chart
    ]);
}

// =====================================================
// INVENTORY REPORT
// =====================================================

if ($reportType === "inventory") {

    $sql = "
        SELECT
            p.product_id,
            p.product_code,
            p.product_name,
            COALESCE(c.category_name, 'Uncategorized') AS category,
            p.stock_quantity,
            p.unit,
            50 AS low_stock_threshold,
            p.selling_price,
            p.cost_price,
            (p.cost_price * p.stock_quantity) AS total_cost,
            ((p.selling_price - p.cost_price) * p.stock_quantity) AS potential_profit,
            CASE
                WHEN p.stock_quantity <= 50
                    THEN 'Low stock'
                WHEN p.stock_quantity >= 200
                    THEN 'High'
                ELSE 'Normal'
            END AS stock_status
        FROM products p
        LEFT JOIN categories c
            ON p.category_id = c.category_id
        WHERE p.product_status = 'active'
          AND (? = '' OR c.category_name = ?)
          AND (
              ? = ''
              OR p.product_name LIKE CONCAT('%', ?, '%')
              OR p.product_code LIKE CONCAT('%', ?, '%')
          )
        ORDER BY p.stock_quantity ASC, p.product_name ASC
    ";

    $stmt = $conn->prepare($sql);

    $stmt->bind_param(
        "sssss",
        $category,
        $category,
        $search,
        $search,
        $search
    );

    $stmt->execute();

    $result = $stmt->get_result();

    $products = [];

    $totalProducts = 0;
    $lowStockCount = 0;
    $totalStock = 0;
    $inventoryValue = 0;

    while ($row = $result->fetch_assoc()) {

        $row["stock_quantity"] = (int) $row["stock_quantity"];
        $row["low_stock_threshold"] = (int) $row["low_stock_threshold"];
        $row["selling_price"] = (float) $row["selling_price"];
        $row["cost_price"] = (float) $row["cost_price"];
        $row["total_cost"] = (float) $row["total_cost"];
        $row["potential_profit"] = (float) $row["potential_profit"];

        $totalProducts++;
        $totalStock += $row["stock_quantity"];

        if ($row["stock_status"] === "Low stock") {
            $lowStockCount++;
        }

        $inventoryValue +=
            $row["stock_quantity"] * $row["cost_price"];

        $products[] = $row;
    }

    $stmt->close();

    sendResponse([
        "success" => true,
        "report_type" => "inventory",
        "summary" => [
            "total_products" => $totalProducts,
            "low_stock_products" => $lowStockCount,
            "total_stock_units" => $totalStock,
            "inventory_cost_value" => $inventoryValue
        ],
        "products" => $products
    ]);
}

// =====================================================
// BEST-SELLING PRODUCT REPORT
// =====================================================

if ($reportType === "best-selling") {

    $sql = "
        SELECT
            sd.product_id,
            sd.product_name,
            COALESCE(c.category_name, 'Uncategorized') AS category,
            SUM(sd.quantity) AS units_sold,
            SUM(sd.line_total) AS revenue
        FROM sale_details sd
        INNER JOIN sales s
            ON sd.sale_id = s.sale_id
        LEFT JOIN products p
            ON sd.product_id = p.product_id
        LEFT JOIN categories c
            ON p.category_id = c.category_id
        WHERE s.sale_status = 'completed'
          AND DATE(s.sale_date) BETWEEN ? AND ?
          AND (? = '' OR c.category_name = ?)
          AND (
              ? = ''
              OR sd.product_name LIKE CONCAT('%', ?, '%')
          )
        GROUP BY
            sd.product_id,
            sd.product_name,
            c.category_name
        ORDER BY units_sold DESC, revenue DESC
    ";

    $stmt = $conn->prepare($sql);

    $stmt->bind_param(
        "ssssss",
        $startDate,
        $endDate,
        $category,
        $category,
        $search,
        $search
    );

    $stmt->execute();

    $result = $stmt->get_result();

    $products = [];

    while ($row = $result->fetch_assoc()) {

        $products[] = [
            "product_id" => (int) $row["product_id"],
            "product_name" => $row["product_name"],
            "category" => $row["category"],
            "units_sold" => (int) $row["units_sold"],
            "revenue" => (float) $row["revenue"]
        ];
    }

    $stmt->close();

    sendResponse([
        "success" => true,
        "report_type" => "best-selling",
        "products" => $products
    ]);
}

$conn->close();

?>

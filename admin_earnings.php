
<?php
require_once __DIR__ . "/auth/admin_session.php";
startAdminSession();
mysqli_report(MYSQLI_REPORT_ERROR | MYSQLI_REPORT_STRICT);

header("Content-Type: application/json");

require_once "config/database/database.php";

function sendResponse($success, $message, $extra = [])
{
    echo json_encode(array_merge([
        "success" => $success,
        "message" => $message
    ], $extra));

    exit;
}

// Admin access only.
if (
    !isset($_SESSION["user_id"]) ||
    !isset($_SESSION["role"]) ||
    $_SESSION["role"] !== "admin"
) {
    http_response_code(401);
    sendResponse(false, "Admin login required.");
}

try {

    // Selected month, or the current month by default.
    $selectedMonth = $_GET["month"] ?? date("Y-m");

    if (!preg_match('/^\d{4}-\d{2}$/', $selectedMonth)) {
        http_response_code(400);
        sendResponse(false, "Invalid month format.");
    }

    $monthStart = $selectedMonth . "-01";
    $monthEnd = date(
        "Y-m-d",
        strtotime($monthStart . " +1 month")
    );

    // 1. Earnings summary.
    $summaryQuery = "
        SELECT
            (
                SELECT COALESCE(SUM(total_amount), 0)
                FROM sales
                WHERE sale_status = 'completed'
                  AND DATE(sale_date) = CURDATE()
            ) AS today_earnings,

            (
                SELECT COALESCE(SUM(total_amount), 0)
                FROM sales
                WHERE sale_status = 'completed'
                  AND sale_date >= DATE_SUB(
                      CURDATE(),
                      INTERVAL WEEKDAY(CURDATE()) DAY
                  )
                  AND sale_date < DATE_ADD(CURDATE(), INTERVAL 1 DAY)
            ) AS weekly_earnings,

            (
                SELECT COALESCE(SUM(total_amount), 0)
                FROM sales
                WHERE sale_status = 'completed'
                  AND sale_date >= ?
                  AND sale_date < ?
            ) AS monthly_earnings,

            (
                SELECT COUNT(*)
                FROM sales
                WHERE sale_status = 'completed'
                  AND sale_date >= ?
                  AND sale_date < ?
            ) AS total_transactions,
            (
                SELECT COALESCE(SUM(sd.quantity * sd.unit_cost), 0)
                FROM sale_details sd INNER JOIN sales s ON s.sale_id = sd.sale_id
                WHERE s.sale_status = 'completed' AND s.sale_date >= ? AND s.sale_date < ?
            ) AS monthly_cogs
    ";

    $stmt = $conn->prepare($summaryQuery);
    $stmt->bind_param(
        "ssssss",
        $monthStart,
        $monthEnd,
        $monthStart,
        $monthEnd,
        $monthStart,
        $monthEnd
    );
    $stmt->execute();

    $summary = $stmt->get_result()->fetch_assoc();

    $stmt->close();

    // 2. Earnings by product category.
    $categoryQuery = "
        SELECT
            COALESCE(c.category_name, 'Uncategorized') AS category,
            COALESCE(SUM(sd.line_total), 0) AS revenue
        FROM sale_details sd
        INNER JOIN sales s
            ON sd.sale_id = s.sale_id
        LEFT JOIN products p
            ON sd.product_id = p.product_id
        LEFT JOIN categories c
            ON p.category_id = c.category_id
        WHERE s.sale_status = 'completed'
          AND s.sale_date >= ?
          AND s.sale_date < ?
        GROUP BY c.category_id, c.category_name
        ORDER BY revenue DESC
    ";

    $stmt = $conn->prepare($categoryQuery);
    $stmt->bind_param("ss", $monthStart, $monthEnd);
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

    // 3. Top five performing products.
    $productQuery = "
        SELECT
            sd.product_name,
            COALESCE(SUM(sd.quantity), 0) AS quantity_sold,
            COALESCE(SUM(sd.line_total), 0) AS revenue
        FROM sale_details sd
        INNER JOIN sales s
            ON sd.sale_id = s.sale_id
        WHERE s.sale_status = 'completed'
          AND s.sale_date >= ?
          AND s.sale_date < ?
        GROUP BY sd.product_id, sd.product_name
        ORDER BY revenue DESC
        LIMIT 5
    ";

    $stmt = $conn->prepare($productQuery);
    $stmt->bind_param("ss", $monthStart, $monthEnd);
    $stmt->execute();

    $productResult = $stmt->get_result();
    $topProducts = [];

    while ($row = $productResult->fetch_assoc()) {
        $topProducts[] = [
            "product_name" => $row["product_name"],
            "quantity_sold" => (float) $row["quantity_sold"],
            "revenue" => (float) $row["revenue"]
        ];
    }

    $stmt->close();

    // 4. Latest five completed transactions.
    $recentQuery = "
        SELECT
            s.sale_id,
            s.receipt_number,
            s.sale_date,
            s.total_amount,
            u.full_name AS cashier
        FROM sales s
        LEFT JOIN users u
            ON s.user_id = u.user_id
        WHERE s.sale_status = 'completed'
        ORDER BY s.sale_date DESC
        LIMIT 5
    ";

    $recentResult = $conn->query($recentQuery);
    $recentSales = [];

    while ($row = $recentResult->fetch_assoc()) {
        $recentSales[] = [
            "sale_id" => $row["sale_id"],
            "receipt_number" => $row["receipt_number"],
            "sale_date" => $row["sale_date"],
            "cashier" => $row["cashier"] ?? "Cashier",
            "total_amount" => (float) $row["total_amount"]
        ];
    }

    // 5. Chart period.
    $period = $_GET["period"] ?? "month";

    if ($period === "today") {

        $chartStart = date("Y-m-d");

    } elseif ($period === "week") {

        $chartStart = date(
            "Y-m-d",
            strtotime("monday this week")
        );

    } elseif ($period === "custom") {

        $chartStart = $_GET["start"] ?? "";
        $chartEnd = $_GET["end"] ?? "";

        if (
            !preg_match('/^\d{4}-\d{2}-\d{2}$/', $chartStart) ||
            !preg_match('/^\d{4}-\d{2}-\d{2}$/', $chartEnd) ||
            $chartStart > $chartEnd
        ) {
            http_response_code(400);
            sendResponse(false, "Invalid custom date range.");
        }

    } else {

        $chartStart = $monthStart;
    }

    if ($period !== "custom") {
        $chartEnd = date("Y-m-d", strtotime("tomorrow"));
    } else {
        $chartEnd = date(
            "Y-m-d",
            strtotime($chartEnd . " +1 day")
        );
    }

    // 6. Daily sales for the chart.
    $chartQuery = "
        SELECT
            DATE(sale_date) AS sale_day,
            COALESCE(SUM(total_amount), 0) AS daily_sales
        FROM sales
        WHERE sale_status = 'completed'
          AND sale_date >= ?
          AND sale_date < ?
        GROUP BY DATE(sale_date)
        ORDER BY sale_day ASC
    ";

    $stmt = $conn->prepare($chartQuery);
    $stmt->bind_param("ss", $chartStart, $chartEnd);
    $stmt->execute();

    $chartResult = $stmt->get_result();
    $chartData = [];

    while ($row = $chartResult->fetch_assoc()) {
        $chartData[] = [
            "sale_day" => $row["sale_day"],
            "daily_sales" => (float) $row["daily_sales"]
        ];
    }

    $stmt->close();

    sendResponse(true, "Earnings data loaded successfully.", [
        "summary" => [
            "today_earnings" => (float) $summary["today_earnings"],
            "weekly_earnings" => (float) $summary["weekly_earnings"],
            "monthly_earnings" => (float) $summary["monthly_earnings"],
            "total_transactions" => (int) $summary["total_transactions"],
            "monthly_cogs" => (float) $summary["monthly_cogs"],
            "actual_gross_profit" => (float) $summary["monthly_earnings"] - (float) $summary["monthly_cogs"]
        ],
        "categories" => $categories,
        "top_products" => $topProducts,
        "recent_sales" => $recentSales,
        "chart_data" => $chartData
    ]);

} catch (Throwable $error) {

    error_log("Admin earnings error: " . $error->getMessage());

    http_response_code(500);
    sendResponse(false, "Unable to load earnings data.");
}

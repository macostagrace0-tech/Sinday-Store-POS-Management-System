<?php
require_once __DIR__ . "/auth/admin_session.php";
startAdminSession();

header("Content-Type: application/json");

if (($_SESSION["role"] ?? null) !== "admin" || !isset($_SESSION["user_id"])) {
    http_response_code(401);
    echo json_encode(["success" => false, "message" => "Admin login required."]);
    exit;
}

mysqli_report(MYSQLI_REPORT_ERROR | MYSQLI_REPORT_STRICT);
require_once __DIR__ . "/config/dashboard_chart.php";

try {
    $range = resolveDashboardChartRange($_GET);
} catch (InvalidArgumentException $error) {
    http_response_code(400);
    echo json_encode(["success" => false, "message" => $error->getMessage()]);
    exit;
}

require_once __DIR__ . "/config/database/database.php";

try {
    $query = "
        SELECT
            DATE(s.sale_date) AS sale_day,
            COALESCE(SUM(s.total_amount), 0) AS sales_revenue
        FROM sales s
        WHERE s.sale_status = 'completed'
          AND s.sale_date >= ?
          AND s.sale_date < ?
        GROUP BY DATE(s.sale_date)
        ORDER BY sale_day ASC
    ";

    $statement = $conn->prepare($query);
    $start = $range["start"]->format("Y-m-d");
    $endExclusive = $range["end_exclusive"]->format("Y-m-d");
    $statement->bind_param("ss", $start, $endExclusive);
    $statement->execute();

    $result = $statement->get_result();
    $salesByDay = [];

    while ($row = $result->fetch_assoc()) {
        $salesByDay[$row["sale_day"]] = (float) $row["sales_revenue"];
    }

    $statement->close();
    $series = [];

    foreach (dashboardChartDays($range) as $day) {
        $series[] = [
            "date" => $day,
            "sales_revenue" => $salesByDay[$day] ?? 0
        ];
    }

    echo json_encode([
        "success" => true,
        "period" => $range["period"],
        "data" => $series
    ]);
} catch (Throwable $error) {
    error_log("Admin dashboard chart error: " . $error->getMessage());
    http_response_code(500);
    echo json_encode(["success" => false, "message" => "Unable to load earnings chart data."]);
}

$conn->close();

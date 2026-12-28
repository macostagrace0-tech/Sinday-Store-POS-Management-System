
<?php
require_once __DIR__ . "/auth/admin_session.php";
startAdminSession();
require_once __DIR__ . "/config/database/database.php";

header("Content-Type: application/json; charset=UTF-8");

mysqli_report(MYSQLI_REPORT_ERROR | MYSQLI_REPORT_STRICT);

// ------------------------------------------
// ADMIN AUTHENTICATION
// ------------------------------------------

if (
    !isset($_SESSION["user_id"]) ||
    !isset($_SESSION["role"]) ||
    $_SESSION["role"] !== "admin"
) {
    http_response_code(401);

    echo json_encode([
        "success" => false,
        "message" => "Admin login required."
    ]);

    exit;
}

if (isset($_GET["sale_id"])) {
    $saleId = filter_var($_GET["sale_id"], FILTER_VALIDATE_INT);

    if (!$saleId || $saleId < 1) {
        http_response_code(400);

        echo json_encode([
            "success" => false,
            "message" => "Invalid sale ID."
        ]);

        exit;
    }

    try {
        $detailsStatement = $conn->prepare(
            "SELECT product_name, quantity, unit_price, line_total
             FROM sale_details
             WHERE sale_id = ?
             ORDER BY detail_id"
        );
        $detailsStatement->bind_param("i", $saleId);
        $detailsStatement->execute();
        $detailsResult = $detailsStatement->get_result();
        $lineItems = [];

        while ($detail = $detailsResult->fetch_assoc()) {
            $lineItems[] = [
                "name" => $detail["product_name"],
                "quantity" => (float) $detail["quantity"],
                "price" => (float) $detail["unit_price"],
                "subtotal" => (float) $detail["line_total"]
            ];
        }

        $detailsStatement->close();

        echo json_encode([
            "success" => true,
            "line_items" => $lineItems
        ]);

        exit;
    } catch (Throwable $error) {
        error_log("Admin Sale Details Error: " . $error->getMessage());

        http_response_code(500);

        echo json_encode([
            "success" => false,
            "message" => "Unable to retrieve receipt items."
        ]);

        exit;
    }
}

try {

    // ------------------------------------------
    // GET FILTERS
    // ------------------------------------------

    $startDate = trim($_GET["start_date"] ?? "");
    $endDate = trim($_GET["end_date"] ?? "");
    $search = trim($_GET["search"] ?? "");

    if (
        ($startDate !== "" &&
            !preg_match('/^\d{4}-\d{2}-\d{2}$/', $startDate)) ||
        ($endDate !== "" &&
            !preg_match('/^\d{4}-\d{2}-\d{2}$/', $endDate))
    ) {
        throw new Exception("Invalid date format.");
    }

    if (
        $startDate !== "" &&
        $endDate !== "" &&
        $startDate > $endDate
    ) {
        throw new Exception(
            "End date cannot be earlier than start date."
        );
    }

    $searchTerm = "%" . $search . "%";

    // ------------------------------------------
    // TRANSACTION HISTORY
    // Includes Admin and Staff transactions.
    // ------------------------------------------

    $salesSql = "
        SELECT
            s.sale_id,
            s.receipt_number,
            s.sale_date,
            s.total_amount,
            s.payment_method,
            s.sale_status,

            COALESCE(
                NULLIF(u.full_name, ''),
                NULLIF(u.username, ''),
                'Unknown'
            ) AS cashier,

            COALESCE(details.items_sold, 0) AS items_sold

        FROM sales s

        LEFT JOIN users u
            ON s.user_id = u.user_id

        LEFT JOIN (
            SELECT
                sale_id,
                SUM(quantity) AS items_sold
            FROM sale_details
            GROUP BY sale_id
        ) details
            ON s.sale_id = details.sale_id

        WHERE
            (? = '' OR DATE(s.sale_date) >= ?)
            AND
            (? = '' OR DATE(s.sale_date) <= ?)
            AND
            (
                ? = ''
                OR s.receipt_number LIKE ?
                OR u.full_name LIKE ?
                OR u.username LIKE ?
            )

        ORDER BY s.sale_date DESC
    ";

    $salesStatement = $conn->prepare($salesSql);

    $salesStatement->bind_param(
        "ssssssss",
        $startDate,
        $startDate,
        $endDate,
        $endDate,
        $search,
        $searchTerm,
        $searchTerm,
        $searchTerm
    );

    $salesStatement->execute();

    $salesResult = $salesStatement->get_result();

    $transactions = [];

    while ($row = $salesResult->fetch_assoc()) {

        $transactions[] = [
            "sale_id" => (int) $row["sale_id"],
            "receipt_number" => $row["receipt_number"],
            "sale_date" => $row["sale_date"],
            "cashier" => $row["cashier"],
            "items_sold" => (int) $row["items_sold"],
            "total_amount" => (float) $row["total_amount"],
            "payment_method" => $row["payment_method"],
            "sale_status" => $row["sale_status"]
        ];
    }

    $salesStatement->close();

    // ------------------------------------------
    // Load receipt line items for the visible transactions in one query.
    if (!empty($transactions)) {
        $saleIds = array_map(
            static fn($transaction) => (int) $transaction["sale_id"],
            $transactions
        );
        $saleIdsSql = implode(",", $saleIds);
        $detailsResult = $conn->query(
            "SELECT sale_id, product_name, quantity, unit_price, line_total
             FROM sale_details
             WHERE sale_id IN ($saleIdsSql)
             ORDER BY sale_id"
        );
        $itemsBySale = [];

        while ($detail = $detailsResult->fetch_assoc()) {
            $itemsBySale[(int) $detail["sale_id"]][] = [
                "name" => $detail["product_name"],
                "quantity" => (float) $detail["quantity"],
                "price" => (float) $detail["unit_price"],
                "subtotal" => (float) $detail["line_total"]
            ];
        }

        foreach ($transactions as &$transaction) {
            $transaction["line_items"] = $itemsBySale[$transaction["sale_id"]] ?? [];
        }
        unset($transaction);
    }
    // SALES SUMMARY
    // Completed transactions only.
    // ------------------------------------------

    $summarySql = "
        SELECT
            COALESCE(SUM(s.total_amount), 0) AS total_sales,

            COUNT(s.sale_id) AS total_transactions,

            COALESCE(
                SUM(details.items_sold),
                0
            ) AS items_sold

        FROM sales s

        LEFT JOIN users u
            ON s.user_id = u.user_id

        LEFT JOIN (
            SELECT
                sale_id,
                SUM(quantity) AS items_sold
            FROM sale_details
            GROUP BY sale_id
        ) details
            ON s.sale_id = details.sale_id

        WHERE
            s.sale_status = 'completed'
            AND
            (? = '' OR DATE(s.sale_date) >= ?)
            AND
            (? = '' OR DATE(s.sale_date) <= ?)
            AND
            (
                ? = ''
                OR s.receipt_number LIKE ?
                OR u.full_name LIKE ?
                OR u.username LIKE ?
            )
    ";

    $summaryStatement = $conn->prepare($summarySql);

    $summaryStatement->bind_param(
        "ssssssss",
        $startDate,
        $startDate,
        $endDate,
        $endDate,
        $search,
        $searchTerm,
        $searchTerm,
        $searchTerm
    );

    $summaryStatement->execute();

    $summaryResult = $summaryStatement->get_result();

    $summary = $summaryResult->fetch_assoc();

    $summaryStatement->close();

    // ------------------------------------------
    // CALCULATE SUMMARY VALUES
    // ------------------------------------------

    $totalSales = (float) $summary["total_sales"];

    $totalTransactions = (int) $summary["total_transactions"];

    $itemsSold = (int) $summary["items_sold"];

    $averageSale = $totalTransactions > 0
        ? $totalSales / $totalTransactions
        : 0;

    // ------------------------------------------
    // SUCCESS RESPONSE
    // ------------------------------------------

    echo json_encode([
        "success" => true,

        "summary" => [
            "total_sales" => $totalSales,
            "total_transactions" => $totalTransactions,
            "items_sold" => $itemsSold,
            "average_sale" => round($averageSale, 2)
        ],

        "transactions" => $transactions
    ]);

} catch (Throwable $error) {

    error_log(
        "Admin Sales Error: " . $error->getMessage()
    );

    http_response_code(500);

    // Temporary debugging detail for local development.
    echo json_encode([
        "success" => false,
        "message" => "Unable to retrieve sales records.",
        "debug" => $error->getMessage()
    ]);
}

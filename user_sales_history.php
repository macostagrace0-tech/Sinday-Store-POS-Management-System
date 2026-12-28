
<?php
require_once __DIR__ . "/auth/staff_session.php";
startStaffSession();
header("Content-Type: application/json");

require_once "config/database/database.php";

function sendResponse($success, $message, $data = []) {
    echo json_encode(array_merge([
        "success" => $success,
        "message" => $message
    ], $data));
    exit;
}

// Only logged-in Staff accounts can access this endpoint.
if (
    !isset($_SESSION["user_id"]) ||
    !isset($_SESSION["role"]) ||
    $_SESSION["role"] !== "staff"
) {
    http_response_code(401);
    sendResponse(false, "Staff login required.");
}

if (isset($_GET["sale_id"])) {
    $saleId = filter_var($_GET["sale_id"], FILTER_VALIDATE_INT);

    if (!$saleId || $saleId < 1) {
        http_response_code(400);
        sendResponse(false, "Invalid sale ID.");
    }

    try {
        $detailsStatement = $conn->prepare(
            "SELECT sd.product_name, sd.quantity, sd.unit_price, sd.line_total
             FROM sale_details sd
             INNER JOIN sales s ON s.sale_id = sd.sale_id
             WHERE sd.sale_id = ?
               AND s.sale_status = 'completed'
             ORDER BY sd.detail_id"
        );
        $detailsStatement->bind_param("i", $saleId);
        $detailsStatement->execute();
        $detailsResult = $detailsStatement->get_result();
        $items = [];

        while ($item = $detailsResult->fetch_assoc()) {
            $items[] = [
                "name" => $item["product_name"],
                "quantity" => (float) $item["quantity"],
                "price" => (float) $item["unit_price"],
                "subtotal" => (float) $item["line_total"]
            ];
        }

        $detailsStatement->close();
        sendResponse(true, "Sale details loaded successfully.", [
            "items" => $items
        ]);
    } catch (Throwable $error) {
        error_log("User Sale Details Error: " . $error->getMessage());

        http_response_code(500);
        sendResponse(false, "Unable to retrieve receipt items.");
    }
}

try {
    $sql = "
        SELECT
            s.sale_id,
            s.receipt_number,
            s.sale_date,
            s.subtotal,
            s.discount,
            s.total_amount,
            s.amount_paid,
            s.change_amount,
            s.payment_method,
            s.sale_status,
            u.full_name AS cashier
        FROM sales s
        LEFT JOIN users u ON s.user_id = u.user_id
        WHERE s.sale_status = 'completed'
        ORDER BY s.sale_date DESC
    ";

    $result = $conn->query($sql);
    $transactions = [];

    while ($sale = $result->fetch_assoc()) {
        $saleId = (int)$sale["sale_id"];

        $detailQuery = "
            SELECT
                product_name,
                quantity,
                unit_price,
                line_total
            FROM sale_details
            WHERE sale_id = $saleId
        ";

        $detailResult = $conn->query($detailQuery);
        $items = [];

        while ($item = $detailResult->fetch_assoc()) {
            $items[] = [
                "name" => $item["product_name"],
                "quantity" => (float)$item["quantity"],
                "price" => (float)$item["unit_price"],
                "subtotal" => (float)$item["line_total"]
            ];
        }

        $transactions[] = [
            "sale_id" => $saleId,
            "id" => $sale["receipt_number"],
            "date" => $sale["sale_date"],
            "cashier" => $sale["cashier"] ?? "Unknown",
            "subtotal" => (float)$sale["subtotal"],
            "discount" => (float)$sale["discount"],
            "total" => (float)$sale["total_amount"],
            "amountReceived" => (float)$sale["amount_paid"],
            "change" => (float)$sale["change_amount"],
            "paymentMethod" => $sale["payment_method"],
            "status" => $sale["sale_status"],
            "items" => $items
        ];
    }

    sendResponse(true, "Sales history loaded successfully.", [
        "transactions" => $transactions
    ]);

} catch (Throwable $error) {
    error_log("User sales history error: " . $error->getMessage());

    http_response_code(500);
    sendResponse(false, "Unable to load sales history.");
}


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

// Only Admin accounts can complete sales.
if (
    !isset($_SESSION["user_id"]) ||
    !isset($_SESSION["role"]) ||
    $_SESSION["role"] !== "admin"
) {
    http_response_code(401);
    sendResponse(false, "Admin login required.");
}

// Only POST requests are accepted.
if ($_SERVER["REQUEST_METHOD"] !== "POST") {
    http_response_code(405);
    sendResponse(false, "Invalid request method.");
}

// Read the JSON request.
$data = json_decode(file_get_contents("php://input"), true);

if (
    !is_array($data) ||
    !isset($data["items"]) ||
    !is_array($data["items"]) ||
    empty($data["items"])
) {
    http_response_code(400);
    sendResponse(false, "Your cart is empty or invalid.");
}

// Validate cash received.
if (
    !isset($data["amount_paid"]) ||
    !is_numeric($data["amount_paid"]) ||
    !is_finite((float) $data["amount_paid"]) ||
    (float) $data["amount_paid"] < 0
) {
    http_response_code(400);
    sendResponse(false, "Please enter a valid cash amount.");
}

$amountPaidInput = round((float) $data["amount_paid"], 2);

$userId = (int) $_SESSION["user_id"];

// Combine duplicate product IDs and validate quantities.
$cartItems = [];

foreach ($data["items"] as $item) {

    $productId = filter_var(
        $item["product_id"] ?? null,
        FILTER_VALIDATE_INT
    );

    $quantity = $item["quantity"] ?? null;

    if (
        !$productId ||
        !is_numeric($quantity) ||
        !is_finite((float) $quantity) ||
        (float) $quantity <= 0
    ) {
        http_response_code(400);
        sendResponse(false, "Invalid product or quantity.");
    }

    $cartItems[$productId] = (
        $cartItems[$productId] ?? 0
    ) + (float) $quantity;
}

$conn->begin_transaction();

try {

    $subtotal = 0;
    $discount = 0;
    $total = 0;
    $receiptItems = [];

    // Lock and check each product before completing the sale.
    foreach ($cartItems as $productId => $quantity) {

        $productStmt = $conn->prepare(
            "SELECT product_name, selling_price, cost_price, stock_quantity, unit
             FROM products
             WHERE product_id = ?
             AND product_status = 'active'
             AND NOT EXISTS (
                 SELECT 1
                 FROM categories
                 WHERE categories.category_id = products.category_id
                   AND LOWER(TRIM(categories.category_name)) = 'grocery'
             )
             FOR UPDATE"
        );

        $productStmt->bind_param("i", $productId);
        $productStmt->execute();

        $product = $productStmt->get_result()->fetch_assoc();

        $productStmt->close();

        if (!$product) {
            throw new Exception(
                "A product in your cart is no longer available."
            );
        }

        $currentStock = (float) $product["stock_quantity"];

        if ($currentStock < $quantity) {
            throw new Exception(
                "Insufficient stock for " . $product["product_name"] .
                ". Available stock: " . $currentStock . " " . $product["unit"]
            );
        }

        $price = (float) $product["selling_price"];
        $lineTotal = round($price * $quantity, 2);

        $subtotal += $lineTotal;

        $receiptItems[] = [
            "product_id" => (int) $productId,
            "name" => $product["product_name"],
            "quantity" => $quantity,
            "price" => $price,
            "subtotal" => $lineTotal,
            "unit_cost" => (float) $product["cost_price"]
        ];
    }

    $subtotal = round($subtotal, 2);
    $total = round($subtotal - $discount, 2);

    // Check whether the customer has paid enough.
    if ($amountPaidInput < $total) {
        throw new Exception(
            "Insufficient payment. The total is ₱" .
            number_format($total, 2) . "."
        );
    }

    // Calculate the customer's change.
    $amountPaid = $amountPaidInput;
    $changeAmount = round($amountPaid - $total, 2);

    $paymentMethod = "cash";
    $saleStatus = "completed";

    // Generate a unique receipt number.
    $receiptNumber = "SS-" . date("Ymd") . "-" .
        strtoupper(bin2hex(random_bytes(4)));

    // Save the main sale record.
    $saleStmt = $conn->prepare(
        "INSERT INTO sales
        (
            receipt_number,
            user_id,
            subtotal,
            discount,
            total_amount,
            amount_paid,
            change_amount,
            payment_method,
            sale_status
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)"
    );

    $saleStmt->bind_param(
        "sidddddss",
        $receiptNumber,
        $userId,
        $subtotal,
        $discount,
        $total,
        $amountPaid,
        $changeAmount,
        $paymentMethod,
        $saleStatus
    );

    $saleStmt->execute();

    $saleId = $conn->insert_id;

    $saleStmt->close();

    // Save each purchased product and deduct its stock.
    foreach ($receiptItems as $item) {

        $productId = $item["product_id"];
        $quantity = $item["quantity"];
        $price = $item["price"];
        $lineTotal = $item["subtotal"];
        $productName = $item["name"];
        $unitCost = $item["unit_cost"];

        // Get the stock value while the product remains locked.
        $stockStmt = $conn->prepare(
            "SELECT stock_quantity
             FROM products
             WHERE product_id = ?
             FOR UPDATE"
        );

        $stockStmt->bind_param("i", $productId);
        $stockStmt->execute();

        $stockResult = $stockStmt->get_result()->fetch_assoc();

        $stockStmt->close();

        $previousStock = (float) $stockResult["stock_quantity"];
        $newStock = $previousStock - $quantity;

        // Save the purchased product.
        $detailStmt = $conn->prepare(
            "INSERT INTO sale_details
            (
                sale_id,
                product_id,
                product_name,
                quantity,
                unit_price,
                unit_cost,
                line_total
            )
            VALUES (?, ?, ?, ?, ?, ?, ?)"
        );

        $detailStmt->bind_param(
            "iisdddd",
            $saleId,
            $productId,
            $productName,
            $quantity,
            $price,
            $unitCost,
            $lineTotal
        );

        $detailStmt->execute();
        $detailStmt->close();

        // Deduct the product stock.
        $updateStmt = $conn->prepare(
            "UPDATE products
             SET stock_quantity = ?
             WHERE product_id = ?
             AND stock_quantity >= ?
             AND product_status = 'active'"
        );

        $updateStmt->bind_param(
            "did",
            $newStock,
            $productId,
            $quantity
        );

        $updateStmt->execute();

        if ($updateStmt->affected_rows !== 1) {
            $updateStmt->close();

            throw new Exception(
                "Stock update failed. Please try again."
            );
        }

        $updateStmt->close();

        // Record the stock deduction.
        $actionType = "stock_out";
        $remarks = "Stock deducted from Admin POS sale " . $receiptNumber;

        $logStmt = $conn->prepare(
            "INSERT INTO inventory_logs
            (
                product_id,
                user_id,
                action_type,
                quantity,
                previous_stock,
                new_stock,
                remarks
            )
            VALUES (?, ?, ?, ?, ?, ?, ?)"
        );

        $logStmt->bind_param(
            "iisddds",
            $productId,
            $userId,
            $actionType,
            $quantity,
            $previousStock,
            $newStock,
            $remarks
        );

        $logStmt->execute();
        $logStmt->close();
    }

    // Save all database changes together.
    $conn->commit();

    // Cost is retained in sale_details for Admin reporting only.
    foreach ($receiptItems as &$receiptItem) {
        unset($receiptItem["unit_cost"]);
    }
    unset($receiptItem);

    sendResponse(true, "Sale completed successfully.", [
        "sale" => [
            "sale_id" => $saleId,
            "receipt_number" => $receiptNumber,
            "date" => date("c"),
            "cashier" => $_SESSION["full_name"] ?? "Admin",
            "subtotal" => $subtotal,
            "discount" => $discount,
            "total" => $total,
            "amount_paid" => $amountPaid,
            "change_amount" => $changeAmount,
            "payment_method" => $paymentMethod,
            "items" => $receiptItems
        ]
    ]);

} catch (Throwable $error) {

    $conn->rollback();

    error_log("Admin POS Checkout Error: " . $error->getMessage());

    http_response_code(400);

    sendResponse(false, $error->getMessage());
}

?>

<?php
require_once __DIR__ . "/auth/admin_session.php";
startAdminSession();
mysqli_report(MYSQLI_REPORT_ERROR | MYSQLI_REPORT_STRICT);
header("Content-Type: application/json; charset=utf-8");
if (!isset($_SESSION["user_id"]) || ($_SESSION["role"] ?? null) !== "admin") {
    http_response_code(401);
    echo json_encode(["success" => false, "message" => "Admin login required."]);
    exit;
}


function respond($success, $message, $status = 200, $extra = []) {
    http_response_code($status);
    echo json_encode(array_merge(["success" => $success, "message" => $message], $extra));
    exit;
}

require_once "config/database/database.php";
$action = $_SERVER["REQUEST_METHOD"] === "GET" ? ($_GET["action"] ?? "history") : ($_POST["action"] ?? "");
$transactionStarted = false;

try {
    if ($action === "stock_in") {
        $productId = filter_var($_POST["product_id"] ?? null, FILTER_VALIDATE_INT);
        $quantityRaw = $_POST["quantity"] ?? null;
        $quantity = is_scalar($quantityRaw) && preg_match('/^\d{1,8}(?:\.\d{1,2})?$/', (string)$quantityRaw)
            ? (float)$quantityRaw : false;
        $unitCostRaw = $_POST["unit_cost"] ?? null;
        $unitCost = is_scalar($unitCostRaw) && preg_match('/^\d{1,8}(?:\.\d{1,2})?$/', (string)$unitCostRaw)
            ? (float)$unitCostRaw : false;
        $purchaseDate = trim((string)($_POST["purchase_date"] ?? ""));
        $token = trim((string)($_POST["request_token"] ?? ""));
        $supplier = trim((string)($_POST["supplier_name"] ?? ""));
        $contactPerson = trim((string)($_POST["contact_person"] ?? ""));
        $contactNumber = trim((string)($_POST["contact_number"] ?? ""));
        $reference = trim((string)($_POST["reference_number"] ?? ""));
        $notes = trim((string)($_POST["notes"] ?? ""));

        if (!$productId || $quantity === false || $quantity <= 0 || !is_finite($quantity) || $unitCost === false || !is_finite((float)$unitCost) || $unitCost < 0 ||
            !preg_match('/^\d{4}-\d{2}-\d{2}$/', $purchaseDate) || strtotime($purchaseDate) === false ||
            !preg_match('/^[a-f0-9]{32}$/', $token) || strlen($supplier) > 120 || strlen($contactPerson) > 120 ||
            strlen($contactNumber) > 40 || strlen($reference) > 100 || strlen($notes) > 1000) {
            respond(false, "Please provide valid stock-in details.", 400);
        }

        $conn->begin_transaction();
        $transactionStarted = true;
        $stmt = $conn->prepare("SELECT product_name, stock_quantity, cost_price FROM products WHERE product_id = ? AND product_status = 'active' FOR UPDATE");
        $stmt->bind_param("i", $productId);
        $stmt->execute();
        $product = $stmt->get_result()->fetch_assoc();
        $stmt->close();
        if (!$product) throw new DomainException("Product not found or inactive.");

        $previous = (float)$product["stock_quantity"];
        if ($quantity + $previous > 99999999.99) throw new DomainException("The resulting stock quantity is too large.");
        $newStock = $previous + $quantity;
        $totalCost = round($quantity * (float)$unitCost, 2);
        if (!is_finite($totalCost) || $totalCost > 999999999999.99) throw new DomainException("The calculated total cost is too large.");
        // Preserve the inventory's current weighted-average cost convention.
        $newCost = $newStock > 0
            ? round((($previous * (float)$product["cost_price"]) + $totalCost) / $newStock, 2)
            : round((float)$unitCost, 2);

        $update = $conn->prepare("UPDATE products SET stock_quantity = ?, cost_price = ?, updated_at = CURRENT_TIMESTAMP WHERE product_id = ? AND product_status = 'active'");
        $update->bind_param("ddi", $newStock, $newCost, $productId);
        $update->execute();
        if ($update->affected_rows !== 1) throw new RuntimeException("Unable to update product stock.");
        $update->close();

        $userId = (int)$_SESSION["user_id"];
        $movement = "stock_in";
        $remarks = $notes;
        $log = $conn->prepare("INSERT INTO inventory_logs (product_id, user_id, action_type, quantity, previous_stock, new_stock, remarks, unit_cost, total_cost, supplier_name, contact_person, contact_number, reference_number, purchase_date, request_token) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)");
        $log->bind_param("iisdddsddssssss", $productId, $userId, $movement, $quantity, $previous, $newStock, $remarks, $unitCost, $totalCost, $supplier, $contactPerson, $contactNumber, $reference, $purchaseDate, $token);
        $log->execute();
        $log->close();
        $conn->commit();
        $transactionStarted = false;
        respond(true, "Stock-in saved. New stock: " . $newStock . ".", 200, ["new_stock" => $newStock, "unit_cost" => (float)$unitCost, "total_cost" => $totalCost]);
    }

    if ($action === "products" && $_SERVER["REQUEST_METHOD"] === "GET") {
        $result = $conn->query("SELECT product_id, product_name, stock_quantity, cost_price, unit FROM products WHERE product_status = 'active' ORDER BY product_name ASC");
        respond(true, "Products loaded.", 200, ["products" => $result->fetch_all(MYSQLI_ASSOC)]);
    }

    if ($action === "history") {
        if ($_SERVER["REQUEST_METHOD"] !== "GET") respond(false, "Invalid request method.", 405);
        $productId = isset($_GET["product_id"]) && $_GET["product_id"] !== "" ? filter_var($_GET["product_id"], FILTER_VALIDATE_INT) : null;
        $movement = trim((string)($_GET["movement_type"] ?? ""));
        $from = trim((string)($_GET["from"] ?? ""));
        $to = trim((string)($_GET["to"] ?? ""));
        if (($productId !== null && !$productId) || !in_array($movement, ["", "stock_in", "stock_out", "adjustment"], true)) respond(false, "Invalid history filter.", 400);
        foreach (["from" => $from, "to" => $to] as $date) if ($date !== "" && (!preg_match('/^\d{4}-\d{2}-\d{2}$/', $date) || strtotime($date) === false)) respond(false, "Invalid date filter.", 400);
        $sql = "SELECT l.created_at, p.product_name, l.action_type, l.quantity, l.previous_stock, l.new_stock, l.unit_cost, l.total_cost, l.supplier_name, l.contact_person, l.contact_number, l.reference_number, u.full_name AS recorded_by FROM inventory_logs l JOIN products p ON p.product_id = l.product_id LEFT JOIN users u ON u.user_id = l.user_id WHERE l.action_type IN ('stock_in','stock_out')";
        $types = ""; $values = [];
        if ($productId !== null) { $sql .= " AND l.product_id = ?"; $types .= "i"; $values[] = $productId; }
        if ($movement !== "") { $sql .= " AND l.action_type = ?"; $types .= "s"; $values[] = $movement; }
        if ($from !== "") { $sql .= " AND l.created_at >= ?"; $types .= "s"; $fromValue = $from . " 00:00:00"; $values[] = $fromValue; }
        if ($to !== "") { $sql .= " AND l.created_at < DATE_ADD(?, INTERVAL 1 DAY)"; $types .= "s"; $toValue = $to . " 00:00:00"; $values[] = $toValue; }
        $sql .= " ORDER BY l.created_at DESC LIMIT 500";
        $stmt = $conn->prepare($sql);
        if ($types !== "") {
            $bindValues = [$types];
            foreach ($values as $index => $value) $bindValues[] = &$values[$index];
            call_user_func_array([$stmt, "bind_param"], $bindValues);
        }
        $stmt->execute();
        $rows = $stmt->get_result()->fetch_all(MYSQLI_ASSOC);
        respond(true, "Stock history loaded.", 200, ["records" => $rows]);
    }
    respond(false, "Invalid stock action.", 400);
} catch (DomainException $error) {
    if ($transactionStarted) $conn->rollback();
    respond(false, $error->getMessage(), 400);
} catch (mysqli_sql_exception $error) {
    if ($transactionStarted) try { $conn->rollback(); } catch (Throwable $ignored) {}
    if ((int)$error->getCode() === 1062) respond(false, "This stock-in request was already processed. Refresh inventory before submitting again.", 409);
    error_log("Stock action database error: " . $error->getMessage());
    respond(false, "Unable to save or retrieve stock history.", 500);
} catch (Throwable $error) {
    if ($transactionStarted) try { $conn->rollback(); } catch (Throwable $ignored) {}
    error_log("Stock action error: " . $error->getMessage());
    respond(false, "Unable to save or retrieve stock history.", 500);
}
?>

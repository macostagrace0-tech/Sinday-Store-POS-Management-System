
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


function respond($success, $message, $statusCode = 200) {
    http_response_code($statusCode);

    echo json_encode([
        "success" => $success,
        "message" => $message
    ]);

    exit;
}

if ($_SERVER["REQUEST_METHOD"] !== "POST") {
    respond(false, "Invalid request method.", 405);
}

// Only Admin can manage products.
$action = $_POST["action"] ?? "";

// DELETE PRODUCT (soft delete)
if ($action === "delete") {

    $productId = (int) ($_POST["product_id"] ?? 0);

    if ($productId <= 0) {
        respond(false, "Invalid product ID.", 400);
    }

    $stmt = $conn->prepare(
        "UPDATE products
         SET product_status = 'inactive'
         WHERE product_id = ? AND product_status = 'active'"
    );

    $stmt->bind_param("i", $productId);
    $stmt->execute();

    if ($stmt->affected_rows > 0) {
        $stmt->close();
        $conn->close();

        respond(true, "Product deleted successfully.");
    }

    $stmt->close();
    $conn->close();

    respond(false, "Product not found.", 404);
}

// RESTORE PRODUCT
if ($action === "restore") {
    $productId = (int) ($_POST["product_id"] ?? 0);

    if ($productId <= 0) {
        respond(false, "Invalid product ID.", 400);
    }

    $stmt = $conn->prepare(
        "UPDATE products
         SET product_status = 'active'
         WHERE product_id = ? AND product_status = 'inactive'"
    );

    $stmt->bind_param("i", $productId);
    $stmt->execute();

    if ($stmt->affected_rows > 0) {
        $stmt->close();
        $conn->close();

        respond(true, "Product restored successfully.");
    }

    $stmt->close();
    $conn->close();

    respond(false, "Deleted product not found.", 404);
}

// ADD OR UPDATE PRODUCT
if ($action !== "add" && $action !== "update") {
    respond(false, "Invalid product action.", 400);
}

$productName = trim($_POST["product_name"] ?? "");
$categoryId = (int) ($_POST["category_id"] ?? 0);
$price = (float) ($_POST["selling_price"] ?? 0);
$costPriceInput = $_POST["cost_price"] ?? null;
$costPrice = is_scalar($costPriceInput)
    ? filter_var((string) $costPriceInput, FILTER_VALIDATE_FLOAT)
    : false;
$stock = (int) ($_POST["stock_quantity"] ?? -1);
$unit = trim($_POST["unit"] ?? "");
$productId = (int) ($_POST["product_id"] ?? 0);

if (
    $costPrice === false ||
    !is_finite((float) $costPrice) ||
    $costPrice < 0
) {
    respond(false, "Please enter a valid cost price.", 400);
}

if (
    $productName === "" ||
    $categoryId <= 0 ||
    $price <= 0 ||
    $stock < 0 ||
    $unit === ""
) {
    respond(false, "Please provide valid product details.", 400);
}

if ($action === "update" && $productId <= 0) {
    respond(false, "Invalid product ID.", 400);
}

// Confirm that the category exists.
$categoryStmt = $conn->prepare(
    "SELECT category_id
     FROM categories
     WHERE category_id = ?
       AND LOWER(TRIM(category_name)) <> 'grocery'"
);

$categoryStmt->bind_param("i", $categoryId);
$categoryStmt->execute();

$categoryResult = $categoryStmt->get_result();

if ($categoryResult->num_rows === 0) {
    $categoryStmt->close();
    respond(false, "Selected category does not exist or is unavailable.", 400);
}

$categoryStmt->close();

// Handle optional product image upload.
$productImage = null;
$newImagePath = null;

if (
    isset($_FILES["product_image"]) &&
    $_FILES["product_image"]["error"] !== UPLOAD_ERR_NO_FILE
) {
    $image = $_FILES["product_image"];

    if ($image["error"] !== UPLOAD_ERR_OK) {
        respond(false, "Image upload failed. Please try again.", 400);
    }

    if ($image["size"] > 2 * 1024 * 1024) {
        respond(false, "Image size must not exceed 2 MB.", 400);
    }

    $allowedMimeTypes = [
        "image/jpeg" => "jpg",
        "image/png" => "png",
        "image/webp" => "webp"
    ];

    $fileInfo = new finfo(FILEINFO_MIME_TYPE);
    $mimeType = $fileInfo->file($image["tmp_name"]);

    if (!isset($allowedMimeTypes[$mimeType])) {
        respond(false, "Only JPG, PNG, and WEBP images are allowed.", 400);
    }

    if (@getimagesize($image["tmp_name"]) === false) {
        respond(false, "The uploaded file is not a valid image.", 400);
    }

    $uploadDirectory = __DIR__ . "/uploads/products/";

    if (
        !is_dir($uploadDirectory) &&
        !mkdir($uploadDirectory, 0755, true)
    ) {
        respond(false, "Unable to create the product image folder.", 500);
    }

    $fileName = bin2hex(random_bytes(16)) .
        "." . $allowedMimeTypes[$mimeType];

    $destination = $uploadDirectory . $fileName;

    if (!move_uploaded_file($image["tmp_name"], $destination)) {
        respond(false, "Unable to save the uploaded image.", 500);
    }

    // Store a path relative to the POS SYSTEM project root.
    $productImage = "uploads/products/" . $fileName;
    $newImagePath = $destination;
}

// ADD PRODUCT
if ($action === "add") {

    $productCode = "SSP" . date("ymdHis") . random_int(100, 999);
    $lowStockThreshold = 30;
    $description = "";

    $stmt = $conn->prepare(
        "INSERT INTO products
        (
            product_code,
            product_name,
            category_id,
            description,
            cost_price,
            selling_price,
            stock_quantity,
            unit,
            low_stock_threshold,
            product_status,
            product_image
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'active', ?)"
    );

    $stmt->bind_param(
        "ssisddisis",
        $productCode,
        $productName,
        $categoryId,
        $description,
        $costPrice,
        $price,
        $stock,
        $unit,
        $lowStockThreshold,
        $productImage
    );

} else {

    // UPDATE PRODUCT. If no new image is selected,
    // COALESCE keeps the existing product image.
    $stmt = $conn->prepare(
        "UPDATE products
         SET product_name = ?,
             category_id = ?,
             cost_price = ?,
             selling_price = ?,
             stock_quantity = ?,
             unit = ?,
             product_image = COALESCE(?, product_image),
             updated_at = CURRENT_TIMESTAMP
         WHERE product_id = ? AND product_status = 'active'"
    );

    $stmt->bind_param(
        "siddissi",
        $productName,
        $categoryId,
        $costPrice,
        $price,
        $stock,
        $unit,
        $productImage,
        $productId
    );
}

if ($stmt->execute()) {

    if ($action === "update" && $stmt->affected_rows === 0) {
        // Zero affected rows can also mean unchanged values.
        $checkStmt = $conn->prepare(
            "SELECT product_id FROM products
             WHERE product_id = ? AND product_status = 'active'"
        );

        $checkStmt->bind_param("i", $productId);
        $checkStmt->execute();

        $checkResult = $checkStmt->get_result();
        $productExists = $checkResult->num_rows > 0;

        $checkStmt->close();

        if (!$productExists) {
            if ($newImagePath && file_exists($newImagePath)) {
                unlink($newImagePath);
            }

            $stmt->close();
            $conn->close();

            respond(false, "Product not found.", 404);
        }
    }

    $stmt->close();
    $conn->close();

    respond(
        true,
        $action === "add"
            ? "Product added successfully."
            : "Product updated successfully."
    );

} else {

    $errorMessage = $stmt->error;

    if ($newImagePath && file_exists($newImagePath)) {
        unlink($newImagePath);
    }

    $stmt->close();
    $conn->close();

    respond(false, "Unable to save product: " . $errorMessage, 500);
}

?>

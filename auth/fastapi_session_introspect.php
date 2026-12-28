<?php
declare(strict_types=1);

header("Content-Type: application/json; charset=utf-8");
header("Cache-Control: no-store");

if (($_SERVER["REQUEST_METHOD"] ?? "") !== "POST") {
    http_response_code(405);
    echo json_encode(["detail" => "Method not allowed."]);
    exit;
}

$expectedSecret = getenv("FASTAPI_PHP_BRIDGE_SECRET");
if ($expectedSecret === false) {
    $expectedSecret = $_SERVER["FASTAPI_PHP_BRIDGE_SECRET"] ?? "";
}
$providedSecret = $_SERVER["HTTP_X_FASTAPI_BRIDGE_SECRET"] ?? "";

if (
    !is_string($expectedSecret)
    || $expectedSecret === ""
    || !is_string($providedSecret)
    || !hash_equals($expectedSecret, $providedSecret)
) {
    http_response_code(404);
    echo json_encode(["detail" => "Not found."]);
    exit;
}

$context = $_SERVER["HTTP_X_FASTAPI_BRIDGE_CONTEXT"] ?? "";
if (!is_string($context) || !in_array($context, ["admin", "staff"], true)) {
    http_response_code(400);
    echo json_encode(["detail" => "Invalid session context."]);
    exit;
}

$sessionName = $context === "admin"
    ? "SINDAY_ADMIN_SESSION"
    : "SINDAY_STAFF_SESSION";

if (!isset($_COOKIE[$sessionName]) || !is_string($_COOKIE[$sessionName]) || $_COOKIE[$sessionName] === "") {
    http_response_code(401);
    echo json_encode(["detail" => "Authentication required."]);
    exit;
}

if ($context === "admin") {
    require_once __DIR__ . "/admin_session.php";
    startAdminSession();
} else {
    require_once __DIR__ . "/staff_session.php";
    startStaffSession();
}

$userId = filter_var(
    $_SESSION["user_id"] ?? null,
    FILTER_VALIDATE_INT,
    ["options" => ["min_range" => 1]]
);

if ($userId === false || ($_SESSION["role"] ?? null) !== $context) {
    http_response_code(401);
    echo json_encode(["detail" => "Authentication required."]);
    exit;
}

echo json_encode(["user_id" => $userId]);

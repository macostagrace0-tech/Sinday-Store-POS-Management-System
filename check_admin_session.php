<?php
require_once __DIR__ . "/admin_auth.php";
startAdminSession();
header("Content-Type: application/json; charset=utf-8");
echo json_encode(["session_exists" => !empty($_SESSION["user_id"]) && ($_SESSION["role"] ?? null) === "admin", "user_id" => $_SESSION["user_id"] ?? null, "role" => $_SESSION["role"] ?? null]);
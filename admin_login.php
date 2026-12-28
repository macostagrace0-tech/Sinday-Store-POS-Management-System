
<?php

require_once __DIR__ . "/auth/admin_session.php";
startAdminSession();

require_once "config/database/database.php";

header("Content-Type: application/json");

if ($_SERVER["REQUEST_METHOD"] !== "POST") {
    http_response_code(405);
    echo json_encode([
        "success" => false,
        "message" => "Invalid request method."
    ]);
    exit;
}

$identifier = trim($_POST["email"] ?? "");
$password = $_POST["password"] ?? "";

if ($identifier === "" || $password === "") {
    http_response_code(400);
    echo json_encode([
        "success" => false,
        "message" => "Please enter your email or username and password."
    ]);
    exit;
}

$stmt = $conn->prepare(
    "SELECT user_id, full_name, username, email, password, role, account_status
     FROM users
     WHERE email = ? OR username = ?
     LIMIT 1"
);

$stmt->bind_param("ss", $identifier, $identifier);
$stmt->execute();

$result = $stmt->get_result();
$user = $result->fetch_assoc();
$stmt->close();

if (!$user || !password_verify($password, $user["password"])) {
    http_response_code(401);
    echo json_encode([
        "success" => false,
        "message" => "Email, username, or password is incorrect."
    ]);
    exit;
}

if ($user["role"] !== "admin") {
    http_response_code(403);
    echo json_encode([
        "success" => false,
        "message" => "This account does not have Admin access."
    ]);
    exit;
}

if ($user["account_status"] !== "active") {
    http_response_code(403);
    echo json_encode([
        "success" => false,
        "message" => "Your account is inactive."
    ]);
    exit;
}

session_regenerate_id(true);

$_SESSION["user_id"] = $user["user_id"];
$_SESSION["full_name"] = $user["full_name"];
$_SESSION["username"] = $user["username"];
$_SESSION["email"] = $user["email"];
$_SESSION["role"] = $user["role"];

echo json_encode([
    "success" => true,
    "message" => "Admin login successful!",
    "user" => [
        "user_id" => $user["user_id"],
        "full_name" => $user["full_name"],
        "username" => $user["username"],
        "email" => $user["email"],
        "role" => $user["role"]
    ]
]);

$conn->close();
?>

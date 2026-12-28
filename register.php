
<?php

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

$full_name = trim($_POST["displayName"] ?? "");
$email = trim($_POST["email"] ?? "");
$password = $_POST["password"] ?? "";

if ($full_name === "" || $email === "" || $password === "") {
    http_response_code(400);
    echo json_encode([
        "success" => false,
        "message" => "Please complete all required fields."
    ]);
    exit;
}

if (!filter_var($email, FILTER_VALIDATE_EMAIL)) {
    http_response_code(400);
    echo json_encode([
        "success" => false,
        "message" => "Please enter a valid email address."
    ]);
    exit;
}

if (strlen($password) < 8) {
    http_response_code(400);
    echo json_encode([
        "success" => false,
        "message" => "Password must contain at least 8 characters."
    ]);
    exit;
}

$check = $conn->prepare(
    "SELECT user_id FROM users WHERE email = ? LIMIT 1"
);

$check->bind_param("s", $email);
$check->execute();

if ($check->get_result()->num_rows > 0) {
    http_response_code(409);
    echo json_encode([
        "success" => false,
        "message" => "This email address is already registered."
    ]);
    $check->close();
    exit;
}

$check->close();

$username = strtolower(trim(strtok($email, "@")));

$check = $conn->prepare(
    "SELECT user_id FROM users WHERE username = ? LIMIT 1"
);

$check->bind_param("s", $username);
$check->execute();

if ($check->get_result()->num_rows > 0) {
    $username .= rand(100, 9999);
}

$check->close();

$hashed_password = password_hash($password, PASSWORD_DEFAULT);

$role = "staff";
$status = "active";

$stmt = $conn->prepare(
    "INSERT INTO users
    (full_name, username, email, password, role, account_status)
    VALUES (?, ?, ?, ?, ?, ?)"
);

$stmt->bind_param(
    "ssssss",
    $full_name,
    $username,
    $email,
    $hashed_password,
    $role,
    $status
);

if ($stmt->execute()) {
    echo json_encode([
        "success" => true,
        "message" => "Account created successfully! You can now log in."
    ]);
} else {
    http_response_code(500);
    echo json_encode([
        "success" => false,
        "message" => "Unable to create your account. Please try again."
    ]);
}

$stmt->close();
$conn->close();

?>

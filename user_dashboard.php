<?php
require_once __DIR__ . "/auth/staff_session.php";
startStaffSession();
header("Content-Type: application/json; charset=utf-8");
if (($_SESSION["role"] ?? null) !== "staff" || !isset($_SESSION["user_id"])) {
    http_response_code(401); echo json_encode(["success"=>false,"message"=>"Staff login required."]); exit;
}
mysqli_report(MYSQLI_REPORT_ERROR | MYSQLI_REPORT_STRICT);
require_once __DIR__ . "/config/database/database.php";
try {
    $summary = $conn->query("SELECT
        (SELECT COALESCE(SUM(total_amount),0) FROM sales WHERE sale_status='completed' AND sale_date >= CURDATE() AND sale_date < CURDATE()+INTERVAL 1 DAY) today_sales,
        (SELECT COUNT(*) FROM sales WHERE sale_status='completed' AND sale_date >= CURDATE() AND sale_date < CURDATE()+INTERVAL 1 DAY) today_transactions,
        (SELECT COALESCE(SUM(sd.quantity),0) FROM sale_details sd JOIN sales s ON s.sale_id=sd.sale_id WHERE s.sale_status='completed' AND s.sale_date >= CURDATE() AND s.sale_date < CURDATE()+INTERVAL 1 DAY) today_items,
        (SELECT COUNT(*) FROM products WHERE product_status='active' AND stock_quantity < low_stock_threshold) low_stock_count,
        (SELECT COUNT(*) FROM products WHERE product_status='active') total_products")->fetch_assoc();
    $low = $conn->query("SELECT p.product_id,p.product_name,p.stock_quantity,p.unit,p.low_stock_threshold,c.category_name FROM products p LEFT JOIN categories c ON c.category_id=p.category_id WHERE p.product_status='active' AND p.stock_quantity < p.low_stock_threshold ORDER BY p.stock_quantity ASC,p.product_name ASC LIMIT 20")->fetch_all(MYSQLI_ASSOC);
    $sales = $conn->query("SELECT s.sale_id,s.receipt_number,s.sale_date,s.total_amount,COALESCE(SUM(sd.quantity),0) total_items,u.full_name cashier FROM sales s LEFT JOIN sale_details sd ON sd.sale_id=s.sale_id LEFT JOIN users u ON u.user_id=s.user_id WHERE s.sale_status='completed' GROUP BY s.sale_id,s.receipt_number,s.sale_date,s.total_amount,u.full_name ORDER BY s.sale_date DESC,s.sale_id DESC LIMIT 5")->fetch_all(MYSQLI_ASSOC);
    $stmt = $conn->prepare("SELECT notification_id,title,message,notification_type,created_at,is_read FROM notifications WHERE user_id=? ORDER BY created_at DESC,notification_id DESC LIMIT 5");
    $stmt->bind_param("i", $_SESSION["user_id"]); $stmt->execute(); $notifications = $stmt->get_result()->fetch_all(MYSQLI_ASSOC); $stmt->close();
    echo json_encode(["success"=>true,"summary"=>["today_sales"=>(float)$summary["today_sales"],"today_items"=>(float)$summary["today_items"],"today_transactions"=>(int)$summary["today_transactions"],"total_products"=>(int)$summary["total_products"],"low_stock_count"=>(int)$summary["low_stock_count"]],"low_stock"=>$low,"transactions"=>$sales,"notifications"=>$notifications]);
} catch (Throwable $error) {
    error_log("Staff dashboard error: ".$error->getMessage()); http_response_code(500); echo json_encode(["success"=>false,"message"=>"Unable to load dashboard data."]);
}
$conn->close();

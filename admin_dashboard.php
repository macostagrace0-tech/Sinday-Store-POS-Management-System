<?php
require_once __DIR__ . "/auth/admin_session.php";
startAdminSession();
header("Content-Type: application/json; charset=utf-8");
if (($_SESSION["role"] ?? null) !== "admin" || !isset($_SESSION["user_id"])) {
    http_response_code(401);
    echo json_encode(["success" => false, "message" => "Admin login required."]);
    exit;
}

mysqli_report(MYSQLI_REPORT_ERROR | MYSQLI_REPORT_STRICT);
require_once __DIR__ . "/config/database/database.php";
try {
    $summary = $conn->query("SELECT
        (SELECT COALESCE(SUM(total_amount),0) FROM sales WHERE sale_status='completed' AND sale_date >= CURDATE() AND sale_date < CURDATE()+INTERVAL 1 DAY) total_sales,
        (SELECT COUNT(*) FROM sales WHERE sale_status='completed' AND sale_date >= CURDATE() AND sale_date < CURDATE()+INTERVAL 1 DAY) total_transactions,
        (SELECT COALESCE(SUM(sd.quantity),0) FROM sale_details sd JOIN sales s ON s.sale_id=sd.sale_id WHERE s.sale_status='completed' AND s.sale_date >= CURDATE() AND s.sale_date < CURDATE()+INTERVAL 1 DAY) total_items_sold,
        (SELECT COUNT(*) FROM products WHERE product_status='active' AND stock_quantity < low_stock_threshold) low_stock_count,
        (SELECT COUNT(*) FROM products WHERE product_status='active') total_products,
        (SELECT COALESCE(SUM(s.total_amount),0) FROM sales s WHERE s.sale_status='completed' AND s.sale_date >= CURDATE() AND s.sale_date < CURDATE()+INTERVAL 1 DAY) revenue,
        (SELECT COALESCE(SUM(sd.quantity * sd.unit_cost),0) FROM sale_details sd JOIN sales s ON s.sale_id=sd.sale_id WHERE s.sale_status='completed' AND s.sale_date >= CURDATE() AND s.sale_date < CURDATE()+INTERVAL 1 DAY) cogs,
        (SELECT COUNT(*) FROM sale_details sd JOIN sales s ON s.sale_id=sd.sale_id WHERE s.sale_status='completed' AND s.sale_date >= CURDATE() AND s.sale_date < CURDATE()+INTERVAL 1 DAY AND sd.unit_cost IS NULL) missing_costs")->fetch_assoc();

    $low = $conn->query("SELECT p.product_id,p.product_name,p.stock_quantity,p.unit,p.low_stock_threshold,c.category_name FROM products p LEFT JOIN categories c ON c.category_id=p.category_id WHERE p.product_status='active' AND p.stock_quantity < p.low_stock_threshold ORDER BY p.stock_quantity ASC,p.product_name ASC LIMIT 20")->fetch_all(MYSQLI_ASSOC);
    $sales = $conn->query("SELECT s.sale_id,s.receipt_number,s.sale_date,s.total_amount,u.full_name cashier,COALESCE(SUM(sd.quantity),0) total_items FROM sales s LEFT JOIN users u ON u.user_id=s.user_id LEFT JOIN sale_details sd ON sd.sale_id=s.sale_id WHERE s.sale_status='completed' GROUP BY s.sale_id,s.receipt_number,s.sale_date,s.total_amount,u.full_name ORDER BY s.sale_date DESC,s.sale_id DESC LIMIT 5")->fetch_all(MYSQLI_ASSOC);
    $best = $conn->query("SELECT sd.product_id,sd.product_name,COALESCE(c.category_name,'Uncategorized') category_name,SUM(sd.quantity) quantity_sold,SUM(sd.line_total) sales_amount FROM sale_details sd JOIN sales s ON s.sale_id=sd.sale_id LEFT JOIN products p ON p.product_id=sd.product_id LEFT JOIN categories c ON c.category_id=p.category_id WHERE s.sale_status='completed' AND s.sale_date >= CURDATE()-INTERVAL 29 DAY AND s.sale_date < CURDATE()+INTERVAL 1 DAY GROUP BY sd.product_id,sd.product_name,c.category_name ORDER BY quantity_sold DESC,sd.product_name ASC LIMIT 5")->fetch_all(MYSQLI_ASSOC);
    $activity = $conn->query("SELECT l.log_id,l.created_at,p.product_name,l.action_type,l.quantity,l.previous_stock,l.new_stock FROM inventory_logs l LEFT JOIN products p ON p.product_id=l.product_id ORDER BY l.created_at DESC,l.log_id DESC LIMIT 5")->fetch_all(MYSQLI_ASSOC);
    $stmt = $conn->prepare("SELECT notification_id,title,message,notification_type,created_at,is_read FROM notifications WHERE user_id=? ORDER BY created_at DESC,notification_id DESC LIMIT 5");
    $stmt->bind_param("i", $_SESSION["user_id"]); $stmt->execute(); $notifications = $stmt->get_result()->fetch_all(MYSQLI_ASSOC); $stmt->close();
    $profitAvailable = (int)$summary["missing_costs"] === 0;
    echo json_encode(["success"=>true,"summary"=>[
        "total_sales"=>(float)$summary["total_sales"],"total_items_sold"=>(float)$summary["total_items_sold"],"total_transactions"=>(int)$summary["total_transactions"],
        "low_stock_count"=>(int)$summary["low_stock_count"],"total_products"=>(int)$summary["total_products"],"gross_profit_available"=>$profitAvailable,
        "gross_profit"=>$profitAvailable?(float)$summary["revenue"]-(float)$summary["cogs"]:null
    ],"low_stock"=>["count"=>(int)$summary["low_stock_count"],"items"=>$low],"recent_sales"=>$sales,"best_sellers"=>$best,"inventory_activity"=>$activity,"notifications"=>$notifications]);
} catch (Throwable $error) {
    error_log("Admin dashboard error: ".$error->getMessage()); http_response_code(500);
    echo json_encode(["success"=>false,"message"=>"Unable to load dashboard data."]);
}
$conn->close();

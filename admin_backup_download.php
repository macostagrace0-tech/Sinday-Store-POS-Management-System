<?php
require_once __DIR__ . "/auth/admin_session.php";
startAdminSession();
if (empty($_SESSION["user_id"]) || ($_SESSION["role"] ?? null) !== "admin") {
    http_response_code(401);
    exit("Admin login required.");
}
require_once __DIR__ . "/config/backup_restore.php";

$filename = (string)($_GET["file"] ?? "");
try {
    $verified = backupOpenVerified($filename);
    $verified["zip"]->close();
    @unlink($verified["sql_path"]);
    $path = backupStorage() . "/" . $filename;
    header("Content-Type: application/zip");
    header("Content-Length: " . filesize($path));
    header("Content-Disposition: attachment; filename=\"" . $filename . "\"");
    header("Cache-Control: no-store, private");
    readfile($path);
} catch (Throwable $error) {
    http_response_code($error instanceof InvalidArgumentException ? 422 : 500);
    exit($error instanceof InvalidArgumentException
        ? "Backup was not downloaded because validation failed: " . $error->getMessage()
        : "Unable to verify this backup for download.");
}

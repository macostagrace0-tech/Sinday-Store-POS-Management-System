<?php
require_once __DIR__ . "/auth/admin_session.php";
startAdminSession();
header("Content-Type: application/json; charset=utf-8");
header("Cache-Control: no-store, private");

if (empty($_SESSION["user_id"]) || ($_SESSION["role"] ?? null) !== "admin") {
    http_response_code(401);
    echo json_encode(["success" => false, "message" => "Admin login required."]);
    exit;
}

require_once __DIR__ . "/config/backup_restore.php";

function backupRespond(bool $success, string $message, array $extra = [], int $status = 200): never
{
    http_response_code($status);
    echo json_encode(array_merge(["success" => $success, "message" => $message], $extra));
    exit;
}

if ($_SERVER["REQUEST_METHOD"] === "GET") {
    try {
        $history = backupHistory();
        $valid = array_values(array_filter($history, static fn($item) => $item["status"] === "Available"));
        backupRespond(true, "Backup history loaded.", [
            "history" => $history,
            "overview" => [
                "last_backup" => $valid[0]["created_at"] ?? null,
                "available_backups" => count($valid),
                "storage_bytes" => array_sum(array_column($history, "size")),
            ],
        ]);
    } catch (Throwable $error) {
        error_log("Backup history error: " . $error->getMessage());
        backupRespond(false, "Unable to load backup history. Check private backup storage permissions.", [], 500);
    }
}

if ($_SERVER["REQUEST_METHOD"] !== "POST") {
    header("Allow: GET, POST");
    backupRespond(false, "Method not allowed.", [], 405);
}

$csrf = $_SERVER["HTTP_X_CSRF_TOKEN"] ?? "";
if (!is_string($csrf) || !isset($_SESSION["backup_csrf"]) || !hash_equals($_SESSION["backup_csrf"], $csrf)) {
    backupRespond(false, "Request verification failed. Reload the page and try again.", [], 403);
}

$action = $_POST["action"] ?? "";
try {
    if (!defined("SINDAY_SUPPRESS_DB_ERRORS")) define("SINDAY_SUPPRESS_DB_ERRORS", true);
    require __DIR__ . "/config/database/database.php";

    if ($action === "create") {
        $backup = backupCreatePackage($conn, $host, $username, $password, SINDAY_BACKUP_DATABASE);
        backupRespond(true, "Backup created successfully.", ["backup" => ["filename" => $backup["filename"], "created_at" => $backup["created_at"], "size" => $backup["size"]]]);
    }

    if ($action === "delete") {
        if (($_POST["confirm_delete"] ?? "") !== "yes") backupRespond(false, "Backup deletion confirmation is required.", [], 400);
        $filename = (string)($_POST["filename"] ?? "");
        if (!backupSafeFileName($filename)) backupRespond(false, "Invalid backup filename.", [], 400);
        $history = backupHistory();
        $target = null;
        $verifiedCount = 0;
        foreach ($history as $entry) {
            if ($entry["status"] === "Available") $verifiedCount++;
            if ($entry["filename"] === $filename) $target = $entry;
        }
        if ($target === null) backupRespond(false, "Backup file was not found.", [], 404);
        if ($target["status"] === "Available" && $verifiedCount <= 1) {
            backupRespond(false, "The only available signed backup cannot be deleted.", [], 409);
        }
        if (!@unlink(backupStorage() . "/" . $filename)) backupRespond(false, "Unable to delete this backup.", [], 500);
        backupRespond(true, "Backup deleted.");
    }

    if ($action === "restore") {
        if (($_POST["confirm_restore"] ?? "") !== "yes") backupRespond(false, "Restore confirmation is required.", [], 400);
        $filename = "";
        $uploaded = isset($_FILES["backup_file"]) && ($_FILES["backup_file"]["error"] ?? UPLOAD_ERR_NO_FILE) !== UPLOAD_ERR_NO_FILE;
        if ($uploaded) {
            $file = $_FILES["backup_file"];
            if (($file["error"] ?? UPLOAD_ERR_NO_FILE) !== UPLOAD_ERR_OK || !is_uploaded_file($file["tmp_name"])) {
                backupRespond(false, "Backup upload failed. Select a readable ZIP backup and try again.", [], 400);
            }
            if (strtolower(pathinfo((string)$file["name"], PATHINFO_EXTENSION)) !== "zip") {
                backupRespond(false, "Unsupported file format. Select a Sinday Store ZIP backup.", [], 400);
            }
            backupEnsureStorage();
            $filename = "sinday_store_backup_" . date("Ymd_His") . "_" . bin2hex(random_bytes(4)) . ".zip";
            if (!move_uploaded_file($file["tmp_name"], backupStorage() . "/" . $filename)) {
                backupRespond(false, "Unable to stage the uploaded backup in private storage.", [], 500);
            }
        } else {
            $filename = (string)($_POST["filename"] ?? "");
            if (!backupSafeFileName($filename)) backupRespond(false, "Select a valid backup file.", [], 400);
        }

        $verified = null;
        try {
            $verified = backupOpenVerified($filename);
        } catch (Throwable $error) {
            if ($uploaded) @unlink(backupStorage() . "/" . $filename);
            backupRespond(false, $error instanceof InvalidArgumentException ? $error->getMessage() : "Unable to validate the backup package.", [], 400);
        }

        $preRestore = null;
        try {
            $preRestore = backupCreatePackage($conn, $host, $username, $password, SINDAY_BACKUP_DATABASE);
            backupApplySql($verified["sql_path"], SINDAY_BACKUP_DATABASE, $host, $username, $password);
            backupRestoreImages($verified);
            $verified["zip"]->close();
            @unlink($verified["sql_path"]);
            if ($uploaded) @unlink(backupStorage() . "/" . $filename);
            backupRespond(true, "Backup restored successfully. A pre-restore backup was created.", ["pre_restore_backup" => $preRestore["filename"]]);
        } catch (Throwable $error) {
            if (is_array($verified)) {
                $verified["zip"]->close();
                @unlink($verified["sql_path"]);
            }
            if ($uploaded) @unlink(backupStorage() . "/" . $filename);
            error_log("Backup restore failed: " . $error->getMessage());
            $recovery = $preRestore["filename"] ?? null;
            $message = $recovery
                ? "Restore did not complete. Your pre-restore backup remains available as " . $recovery . ". You can restore it from Backup History. Details were recorded in the server log."
                : "Restore did not complete. The current database was not changed if automatic backup creation failed. Details were recorded in the server log.";
            backupRespond(false, $message, ["pre_restore_backup" => $recovery], 500);
        }
    }

    backupRespond(false, "Unknown backup action.", [], 400);
} catch (Throwable $error) {
    error_log("Backup action error: " . $error->getMessage());
    backupRespond(false, "Backup action failed. Check the XAMPP MySQL service and private backup storage.", [], 500);
}

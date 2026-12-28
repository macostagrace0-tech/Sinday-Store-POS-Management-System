<?php
require_once __DIR__ . "/../../auth/admin_session.php";
startAdminSession();
if (empty($_SESSION["user_id"]) || ($_SESSION["role"] ?? null) !== "admin") {
    header("Location: login.html");
    exit;
}
if (empty($_SESSION["backup_csrf"])) $_SESSION["backup_csrf"] = bin2hex(random_bytes(32));
$csrfToken = $_SESSION["backup_csrf"];
?>
<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <meta name="backup-csrf" content="<?= htmlspecialchars($csrfToken, ENT_QUOTES, "UTF-8") ?>">
    <title>Backup &amp; Restore — Sinday Store</title>
    <link rel="stylesheet" href="../css/dashboard.css">
    <link rel="stylesheet" href="../css/responsive.css">
    <link rel="stylesheet" href="../../typography.css">
    <link rel="stylesheet" href="../css/backup-restore.css">
    <link rel="stylesheet" href="https://cdnjs.cloudflare.com/ajax/libs/font-awesome/6.5.2/css/all.min.css">
</head>
<body>
    <aside class="sidebar backup-sidebar">
        <div class="brand">
            <img src="../images/logo%20(1).png" alt="Sinday Store logo">
            <span class="brand-name">SINDAY STORE<small>POS Management System</small></span>
        </div>
        <nav class="sidebar-nav" aria-label="Admin navigation">
            <a href="dashboard.html" class="nav-item"><i class="fa-solid fa-house" aria-hidden="true"></i><span>Dashboard</span></a>
            <a href="inventory.html" class="nav-item"><i class="fa-solid fa-box-open" aria-hidden="true"></i><span>Inventory</span></a>
            <a href="POS.html" class="nav-item"><i class="fa-solid fa-coins" aria-hidden="true"></i><span>Point of Sales</span></a>
            <a href="sales.html" class="nav-item"><i class="fa-solid fa-chart-column" aria-hidden="true"></i><span>Sales</span></a>
            <a href="earnings.html" class="nav-item"><i class="fa-solid fa-sack-dollar" aria-hidden="true"></i><span>Earnings</span></a>
            <a href="reports.html" class="nav-item"><i class="fa-solid fa-file-invoice" aria-hidden="true"></i><span>Reports</span></a>
            <a href="backup_restore.php" class="nav-item active" aria-current="page"><i class="fa-solid fa-database" aria-hidden="true"></i><span>Backup &amp; Restore</span></a>
        </nav>
        <div class="profile">
            <span class="profile-mark" aria-hidden="true"><i class="fa-solid fa-user"></i></span>
            <div><div class="profile-name">My Profile</div><div class="profile-role">Admin</div></div>
        </div>
    </aside>

    <main class="main backup-main">
        <header class="topbar"><h1>Backup &amp; Restore</h1></header>
        <div class="content backup-content">
            <p class="backup-intro">Create private copies of your database and product images, or restore a verified backup.</p>
            <p class="backup-message" id="backupMessage" role="status" aria-live="polite"></p>

            <section class="backup-overview" aria-label="Backup overview">
                <article class="backup-stat"><span>Last backup</span><strong id="lastBackup">No backup yet</strong></article>
                <article class="backup-stat"><span>Available backups</span><strong id="backupCount">0</strong></article>
                <article class="backup-stat"><span>Storage used</span><strong id="storageUsed">0 B</strong></article>
            </section>

            <section class="backup-columns">
                <article class="backup-card">
                    <div class="backup-card-heading"><span class="backup-icon"><i class="fa-solid fa-box-archive" aria-hidden="true"></i></span><div><h2>Create Backup</h2><p>Includes database structure, records, and referenced product images.</p></div></div>
                    <button class="backup-primary" id="createBackup" type="button"><i class="fa-solid fa-cloud-arrow-down" aria-hidden="true"></i> Create Backup</button>
                    <div class="backup-progress" id="backupProgress" hidden><span class="backup-spinner" aria-hidden="true"></span><span>Creating and verifying backup…</span></div>
                </article>

                <article class="backup-card">
                    <div class="backup-card-heading"><span class="backup-icon"><i class="fa-solid fa-rotate-left" aria-hidden="true"></i></span><div><h2>Restore Backup</h2><p>Restore a verified ZIP package. A current backup is created first.</p></div></div>
                    <label class="backup-file-label" for="backupFile">Choose backup ZIP</label>
                    <input id="backupFile" type="file" accept=".zip,application/zip">
                    <p class="backup-file-name" id="selectedFilename">No file selected</p>
                    <button class="backup-danger" id="uploadRestore" type="button" disabled>Restore selected file</button>
                    <p class="backup-warning">Restoring replaces the current database records and product images.</p>
                </article>
            </section>

            <section class="backup-card backup-history-card">
                <div class="backup-history-heading"><div><h2>Backup History</h2><p>Backups are stored outside the public website folder.</p></div><button id="refreshHistory" class="backup-refresh" type="button" aria-label="Refresh backup history"><i class="fa-solid fa-rotate" aria-hidden="true"></i></button></div>
                <div class="backup-table-wrap">
                    <table class="backup-table">
                        <thead><tr><th>Filename</th><th>Date and time</th><th>Size</th><th>Type</th><th>Status</th><th>Actions</th></tr></thead>
                        <tbody id="backupRows"><tr><td colspan="6" class="backup-empty">Loading backup history…</td></tr></tbody>
                    </table>
                </div>
            </section>
        </div>
    </main>

    <dialog class="restore-dialog" id="restoreDialog" aria-labelledby="restoreDialogTitle">
        <form method="dialog">
            <h2 id="restoreDialogTitle">Confirm database restore</h2>
            <p>Restoring this backup will replace the current database records and product images. A backup of the current system will be created before restoration. Do you want to continue?</p>
            <div class="restore-dialog-actions"><button class="backup-secondary" value="cancel">Cancel</button><button class="backup-danger" id="confirmRestore" value="confirm">Restore database</button></div>
        </form>
    </dialog>
    <script src="../js/backup-restore.js"></script>
</body>
</html>

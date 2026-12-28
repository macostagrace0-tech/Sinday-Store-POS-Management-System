document.addEventListener("DOMContentLoaded", () => {
    const csrf = document.querySelector('meta[name="backup-csrf"]')?.content || "";
    const api = "../../admin_backup.php";
    const message = document.getElementById("backupMessage");
    const rows = document.getElementById("backupRows");
    const createButton = document.getElementById("createBackup");
    const progress = document.getElementById("backupProgress");
    const fileInput = document.getElementById("backupFile");
    const fileName = document.getElementById("selectedFilename");
    const uploadRestore = document.getElementById("uploadRestore");
    const dialog = document.getElementById("restoreDialog");
    const confirmRestore = document.getElementById("confirmRestore");
    let restoreTarget = null;
    let busy = false;

    const escapeText = (value) => String(value ?? "");
    const formatSize = (bytes) => {
        let amount = Number(bytes) || 0;
        const units = ["B", "KB", "MB", "GB", "TB"];
        let unit = 0;
        while (amount >= 1024 && unit < units.length - 1) { amount /= 1024; unit += 1; }
        return `${amount.toFixed(unit === 0 || amount >= 10 ? 0 : 1)} ${units[unit]}`;
    };
    const formatDate = (value) => {
        const date = new Date(value);
        return Number.isNaN(date.getTime()) ? "Unknown" : new Intl.DateTimeFormat(undefined, { dateStyle: "medium", timeStyle: "short" }).format(date);
    };

    function showMessage(text, isError = false, downloadName = "") {
        message.replaceChildren(document.createTextNode(text));
        message.classList.toggle("is-error", isError);
        if (downloadName) {
            message.append(" ");
            const link = document.createElement("a");
            link.href = `../../admin_backup_download.php?file=${encodeURIComponent(downloadName)}`;
            link.textContent = "Download backup";
            link.className = "backup-action";
            message.append(link);
        }
    }

    async function request(url, options = {}) {
        const response = await fetch(url, { credentials: "same-origin", cache: "no-store", ...options });
        if (response.status === 401) { window.location.href = "login.html"; throw new Error("Admin login required."); }
        const data = await response.json().catch(() => ({}));
        if (!response.ok || !data.success) throw new Error(data.message || "Backup request failed.");
        return data;
    }

    function setBusy(value) {
        busy = value;
        createButton.disabled = value;
        uploadRestore.disabled = value || !fileInput.files.length;
        progress.hidden = !value;
    }

    function makeAction(label, className, callback) {
        const button = document.createElement("button");
        button.type = "button";
        button.className = `backup-action ${className || ""}`.trim();
        button.textContent = label;
        button.addEventListener("click", callback);
        return button;
    }

    function renderHistory(history) {
        rows.replaceChildren();
        if (!history.length) {
            const tr = document.createElement("tr");
            const td = document.createElement("td");
            td.colSpan = 6;
            td.className = "backup-empty";
            td.textContent = "No backups are available yet.";
            tr.append(td);
            rows.append(tr);
            return;
        }
        history.forEach((backup) => {
            const tr = document.createElement("tr");
            const filename = document.createElement("td");
            filename.className = "backup-filename";
            filename.textContent = escapeText(backup.filename);
            const date = document.createElement("td"); date.textContent = formatDate(backup.created_at);
            const size = document.createElement("td"); size.textContent = formatSize(backup.size);
            const type = document.createElement("td"); type.textContent = escapeText(backup.type);
            const status = document.createElement("td");
            const statusBadge = document.createElement("span");
            statusBadge.className = `backup-status${backup.status === "Available" ? "" : " is-invalid"}`;
            statusBadge.textContent = escapeText(backup.status);
            status.append(statusBadge);
            const actions = document.createElement("td"); actions.className = "backup-row-actions";
            if (backup.status === "Available") {
                const download = document.createElement("a");
                download.className = "backup-action";
                download.href = `../../admin_backup_download.php?file=${encodeURIComponent(backup.filename)}`;
                download.textContent = "Download";
                actions.append(download);
                actions.append(makeAction("Restore", "", () => openRestore({ filename: backup.filename })));
            }
            actions.append(makeAction("Delete", "is-delete", () => deleteBackup(backup.filename)));
            tr.append(filename, date, size, type, status, actions);
            rows.append(tr);
        });
    }

    async function loadHistory() {
        try {
            const data = await request(api, { headers: { Accept: "application/json" } });
            renderHistory(data.history || []);
            document.getElementById("lastBackup").textContent = data.overview.last_backup ? formatDate(data.overview.last_backup) : "No backup yet";
            document.getElementById("backupCount").textContent = String(data.overview.available_backups || 0);
            document.getElementById("storageUsed").textContent = formatSize(data.overview.storage_bytes || 0);
        } catch (error) {
            rows.replaceChildren();
            const tr = document.createElement("tr");
            const td = document.createElement("td"); td.colSpan = 6; td.className = "backup-empty"; td.textContent = error.message;
            tr.append(td); rows.append(tr);
            if (!message.textContent) showMessage(error.message, true);
        }
    }

    async function createBackup() {
        if (busy) return;
        setBusy(true);
        showMessage("Creating a complete database and image backup…");
        try {
            const body = new URLSearchParams({ action: "create" });
            const data = await request(api, { method: "POST", headers: { "X-CSRF-Token": csrf, Accept: "application/json" }, body });
            showMessage("Backup created and verified.", false, data.backup.filename);
            await loadHistory();
        } catch (error) {
            showMessage(error.message, true);
        } finally { setBusy(false); }
    }

    async function deleteBackup(filename) {
        if (busy || !window.confirm(`Delete ${filename}? This cannot be undone.`)) return;
        setBusy(true);
        try {
            const body = new URLSearchParams({ action: "delete", filename, confirm_delete: "yes" });
            const data = await request(api, { method: "POST", headers: { "X-CSRF-Token": csrf, Accept: "application/json" }, body });
            showMessage(data.message);
            await loadHistory();
        } catch (error) { showMessage(error.message, true); }
        finally { setBusy(false); }
    }

    function openRestore(target) {
        if (busy) return;
        restoreTarget = target;
        dialog.showModal();
    }

    async function runRestore() {
        if (busy || !restoreTarget) return;
        setBusy(true);
        confirmRestore.disabled = true;
        showMessage("Validating backup and creating the pre-restore backup…");
        try {
            let body;
            const headers = { "X-CSRF-Token": csrf, Accept: "application/json" };
            if (restoreTarget.file) {
                body = new FormData();
                body.append("action", "restore");
                body.append("confirm_restore", "yes");
                body.append("backup_file", restoreTarget.file);
            } else {
                body = new URLSearchParams({ action: "restore", confirm_restore: "yes", filename: restoreTarget.filename });
            }
            const data = await request(api, { method: "POST", headers, body });
            showMessage(`${data.message} Pre-restore backup: ${data.pre_restore_backup}`);
            fileInput.value = "";
            fileName.textContent = "No file selected";
            await loadHistory();
        } catch (error) { showMessage(error.message, true); }
        finally {
            restoreTarget = null;
            dialog.close();
            confirmRestore.disabled = false;
            setBusy(false);
        }
    }

    fileInput.addEventListener("change", () => {
        const file = fileInput.files[0];
        fileName.textContent = file ? file.name : "No file selected";
        uploadRestore.disabled = busy || !file;
        if (file && !file.name.toLowerCase().endsWith(".zip")) {
            showMessage("Select a ZIP backup package.", true);
            uploadRestore.disabled = true;
        }
    });
    createButton.addEventListener("click", createBackup);
    uploadRestore.addEventListener("click", () => {
        if (fileInput.files[0]) openRestore({ file: fileInput.files[0] });
    });
    confirmRestore.addEventListener("click", (event) => { event.preventDefault(); runRestore(); });
    document.getElementById("refreshHistory").addEventListener("click", loadHistory);
    loadHistory();
});

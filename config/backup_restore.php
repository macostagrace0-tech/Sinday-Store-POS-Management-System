<?php

const SINDAY_BACKUP_FORMAT = "sinday-store-pos-backup-v1";
const SINDAY_BACKUP_DATABASE = "sinday_store_pos";
const SINDAY_BACKUP_DIRECTORY = "C:/xampp/private/sinday_store_backups";
const SINDAY_BACKUP_DUMP = "C:/xampp/mysql/bin/mysqldump.exe";
const SINDAY_BACKUP_CLIENT = "C:/xampp/mysql/bin/mysql.exe";

function backupStorage(): string
{
    return SINDAY_BACKUP_DIRECTORY;
}

function backupEnsureStorage(): void
{
    $directory = backupStorage();
    if (!is_dir($directory) && !mkdir($directory, 0700, true) && !is_dir($directory)) {
        throw new RuntimeException("Private backup storage is unavailable.");
    }
    if (!is_writable($directory)) {
        throw new RuntimeException("Private backup storage is not writable by the web server.");
    }
}

function backupKey(): string
{
    backupEnsureStorage();
    $path = backupStorage() . "/.signing-key";
    if (!is_file($path)) {
        $key = random_bytes(32);
        $handle = @fopen($path, "x+b");
        if ($handle !== false) {
            fwrite($handle, $key);
            fflush($handle);
            fclose($handle);
            @chmod($path, 0600);
        }
    }
    $key = @file_get_contents($path);
    if (!is_string($key) || strlen($key) < 32) {
        throw new RuntimeException("Backup signing key is unavailable.");
    }
    return $key;
}

function backupSafeFileName(string $name): bool
{
    return preg_match('/^sinday_store_backup_[0-9]{8}_[0-9]{6}_[a-f0-9]{8}\.zip$/D', $name) === 1;
}

function backupSqlOptionValue(string $value): string
{
    return '"' . str_replace(["\\", '"', "\n", "\r"], ["\\\\", '\\"', "", ""], $value) . '"';
}

function backupCreateOptionFile(string $host, string $user, string $password): string
{
    backupEnsureStorage();
    $path = backupStorage() . "/.mysql-" . bin2hex(random_bytes(12)) . ".cnf";
    $contents = "[client]\n" .
        "host=" . backupSqlOptionValue($host) . "\n" .
        "user=" . backupSqlOptionValue($user) . "\n" .
        "password=" . backupSqlOptionValue($password) . "\n" .
        "default-character-set=utf8mb4\n";
    if (file_put_contents($path, $contents, LOCK_EX) === false) {
        throw new RuntimeException("Unable to prepare a private database connection.");
    }
    @chmod($path, 0600);
    return $path;
}

function backupRunDump(string $database, string $sqlPath, string $host, string $user, string $password, string $backupDatabase): void
{
    if (!preg_match('/^[A-Za-z0-9_]+$/D', $database) || !preg_match('/^[A-Za-z0-9_]+$/D', $backupDatabase) || !is_file(SINDAY_BACKUP_DUMP)) {
        throw new RuntimeException("The XAMPP database backup utility is unavailable.");
    }
    $optionFile = backupCreateOptionFile($host, $user, $password);
    $dumpPath = $sqlPath . ".dump";
    $output = @fopen($dumpPath, "wb");
    if ($output === false) {
        @unlink($optionFile);
        throw new RuntimeException("Unable to create the temporary SQL backup.");
    }
    try {
        $command = [
            SINDAY_BACKUP_DUMP,
            "--defaults-extra-file=" . $optionFile,
            "--single-transaction",
            "--routines",
            "--triggers",
            "--events",
            "--hex-blob",
            "--no-tablespaces",
            "--add-drop-table",
            "--no-create-db",
            "--default-character-set=utf8mb4",
            $database,
        ];
        $process = @proc_open($command, [0 => ["pipe", "r"], 1 => $output, 2 => ["pipe", "w"]], $pipes, backupStorage());
        if (!is_resource($process)) {
            throw new RuntimeException("Unable to start the XAMPP database backup utility.");
        }
        fclose($pipes[0]);
        $errorOutput = stream_get_contents($pipes[2]);
        fclose($pipes[2]);
        $exitCode = proc_close($process);
        fclose($output);
        $output = null;
        if ($exitCode !== 0 || !is_file($dumpPath) || filesize($dumpPath) < 32) {
            error_log("Sinday backup dump failed with exit code " . (int)$exitCode . ".");
            @unlink($dumpPath);
            throw new RuntimeException("The database backup did not complete. Check the XAMPP MySQL service and backup utility.");
        }

        $destination = @fopen($sqlPath, "wb");
        $source = @fopen($dumpPath, "rb");
        if ($destination === false || $source === false) {
            if (is_resource($destination)) fclose($destination);
            if (is_resource($source)) fclose($source);
            throw new RuntimeException("Unable to finalize the SQL backup file.");
        }
        fwrite($destination, "-- SINDAY_STORE_BACKUP_FORMAT=" . SINDAY_BACKUP_FORMAT . "\n");
        fwrite($destination, "-- SINDAY_STORE_BACKUP_DATABASE=" . $backupDatabase . "\n");
        stream_copy_to_stream($source, $destination);
        fclose($source);
        fclose($destination);
        @unlink($dumpPath);
        if (filesize($sqlPath) < 64) {
            throw new RuntimeException("The database backup is incomplete.");
        }
    } finally {
        if (is_resource($output)) fclose($output);
        @unlink($optionFile);
        @unlink($dumpPath);
    }
}

function backupReferencedImages(mysqli $connection): array
{
    $result = $connection->query("SELECT DISTINCT product_image FROM products WHERE product_image IS NOT NULL AND product_image <> ''");
    $root = realpath(__DIR__ . "/..");
    if ($root === false) throw new RuntimeException("Application image storage is unavailable.");
    $images = [];
    while ($row = $result->fetch_assoc()) {
        $relative = str_replace("\\", "/", (string)$row["product_image"]);
        if (preg_match('~^(?:uploads/products|img)/[A-Za-z0-9._ -]+\.(?:jpg|jpeg|png|webp|gif)$~iD', $relative) !== 1) {
            throw new RuntimeException("A product image path is unsupported; backup stopped to avoid creating an incomplete package.");
        }
        $absolute = realpath($root . DIRECTORY_SEPARATOR . str_replace("/", DIRECTORY_SEPARATOR, $relative));
        if ($absolute === false || !is_file($absolute) || strpos($absolute, $root . DIRECTORY_SEPARATOR) !== 0) {
            throw new RuntimeException("A referenced product image is missing; backup stopped to avoid creating an incomplete package.");
        }
        $images[$relative] = $absolute;
    }
    ksort($images, SORT_STRING);
    return $images;
}

function backupMetadataPayload(array $metadata): string
{
    unset($metadata["signature"]);
    return json_encode($metadata, JSON_UNESCAPED_SLASHES | JSON_UNESCAPED_UNICODE | JSON_THROW_ON_ERROR);
}

function backupCreatePackage(mysqli $connection, string $host, string $user, string $password, string $database = SINDAY_BACKUP_DATABASE, ?string $backupDatabase = null): array
{
    backupEnsureStorage();
    if (!class_exists("ZipArchive")) throw new RuntimeException("PHP ZIP support is required to create backup packages.");
    $images = backupReferencedImages($connection);
    $stamp = date("Ymd_His");
    $name = "sinday_store_backup_" . $stamp . "_" . bin2hex(random_bytes(4)) . ".zip";
    $zipPath = backupStorage() . "/" . $name;
    $sqlPath = backupStorage() . "/.database-" . bin2hex(random_bytes(12)) . ".sql";
    $zip = new ZipArchive();
    $zipOpen = false;
    try {
        $backupDatabase = $backupDatabase ?? $database;
        if (!preg_match('/^[A-Za-z0-9_]+$/D', $backupDatabase)) throw new RuntimeException("Invalid backup database identifier.");
        backupRunDump($database, $sqlPath, $host, $user, $password, $backupDatabase);
        $imageManifest = [];
        foreach ($images as $relative => $absolute) {
            $imageManifest[] = ["path" => $relative, "sha256" => hash_file("sha256", $absolute)];
        }
        $metadata = [
            "format" => SINDAY_BACKUP_FORMAT,
            "database" => $backupDatabase,
            "created_at" => date(DATE_ATOM),
            "sql_sha256" => hash_file("sha256", $sqlPath),
            "image_files" => $imageManifest,
        ];
        $metadata["signature"] = hash_hmac("sha256", backupMetadataPayload($metadata), backupKey());
        if ($zip->open($zipPath, ZipArchive::CREATE | ZipArchive::EXCL) !== true) {
            throw new RuntimeException("Unable to create the private backup package.");
        }
        $zipOpen = true;
        if (!$zip->addFile($sqlPath, "database.sql")) throw new RuntimeException("Unable to add database data to the backup package.");
        foreach ($images as $relative => $absolute) {
            if (!$zip->addFile($absolute, "product_images/" . $relative)) {
                throw new RuntimeException("Unable to add a product image to the backup package.");
            }
        }
        if (!$zip->addFromString("backup_metadata.json", json_encode($metadata, JSON_PRETTY_PRINT | JSON_UNESCAPED_SLASHES | JSON_THROW_ON_ERROR))) {
            throw new RuntimeException("Unable to add backup metadata.");
        }
        $closed = $zip->close();
        $zipOpen = false;
        if (!$closed) throw new RuntimeException("Unable to finalize the backup package.");
        $verification = backupOpenVerified($name);
        $verification["zip"]->close();
        @unlink($verification["sql_path"]);
        return ["filename" => $name, "path" => $zipPath, "size" => filesize($zipPath), "created_at" => $metadata["created_at"], "type" => "Database + product images"];
    } catch (Throwable $error) {
        if ($zipOpen) @$zip->close();
        @unlink($zipPath);
        throw $error;
    } finally {
        @unlink($sqlPath);
    }
}

function backupOpenVerified(string $filename): array
{
    backupEnsureStorage();
    if (!backupSafeFileName($filename)) throw new InvalidArgumentException("Invalid backup filename.");
    $path = backupStorage() . "/" . $filename;
    if (!is_file($path)) throw new InvalidArgumentException("Backup file was not found.");
    $zip = new ZipArchive();
    if ($zip->open($path, ZipArchive::RDONLY) !== true) throw new InvalidArgumentException("Backup package is unreadable.");
    try {
        $metadataText = $zip->getFromName("backup_metadata.json");
        if (!is_string($metadataText) || strlen($metadataText) > 1048576) throw new InvalidArgumentException("Backup metadata is missing or invalid.");
        $metadata = json_decode($metadataText, true, 32, JSON_THROW_ON_ERROR);
        if (!is_array($metadata) || ($metadata["format"] ?? null) !== SINDAY_BACKUP_FORMAT || ($metadata["database"] ?? null) !== SINDAY_BACKUP_DATABASE || !is_array($metadata["image_files"] ?? null)) {
            throw new InvalidArgumentException("This backup is not a supported Sinday Store database package.");
        }
        $signature = $metadata["signature"] ?? "";
        if (!is_string($signature) || !hash_equals(hash_hmac("sha256", backupMetadataPayload($metadata), backupKey()), $signature)) {
            throw new InvalidArgumentException("Backup signature verification failed.");
        }
        $sqlStream = $zip->getStream("database.sql");
        if (!is_resource($sqlStream)) throw new InvalidArgumentException("Database backup file is missing.");
        $sqlTemp = backupStorage() . "/.restore-" . bin2hex(random_bytes(12)) . ".sql";
        $sqlOutput = @fopen($sqlTemp, "xb");
        if ($sqlOutput === false) { fclose($sqlStream); throw new RuntimeException("Unable to stage the database backup."); }
        stream_copy_to_stream($sqlStream, $sqlOutput);
        fclose($sqlStream);
        fclose($sqlOutput);
        $sqlHandle = fopen($sqlTemp, "rb");
        $header = fread($sqlHandle, 256);
        fclose($sqlHandle);
        if (!str_starts_with($header, "-- SINDAY_STORE_BACKUP_FORMAT=" . SINDAY_BACKUP_FORMAT . "\n-- SINDAY_STORE_BACKUP_DATABASE=" . SINDAY_BACKUP_DATABASE . "\n") || !hash_equals((string)$metadata["sql_sha256"], hash_file("sha256", $sqlTemp))) {
            @unlink($sqlTemp);
            throw new InvalidArgumentException("Database backup content verification failed.");
        }
        $expectedEntries = ["database.sql" => true, "backup_metadata.json" => true];
        foreach ($metadata["image_files"] as $image) {
            $relative = is_array($image) ? (string)($image["path"] ?? "") : "";
            $relative = str_replace("\\", "/", $relative);
            if (preg_match('~^(?:uploads/products|img)/[A-Za-z0-9._ -]+\.(?:jpg|jpeg|png|webp|gif)$~iD', $relative) !== 1 || isset($expectedEntries["product_images/" . $relative])) {
                @unlink($sqlTemp);
                throw new InvalidArgumentException("Backup image manifest is invalid.");
            }
            $entry = "product_images/" . $relative;
            $expectedEntries[$entry] = true;
            $stream = $zip->getStream($entry);
            if (!is_resource($stream)) { @unlink($sqlTemp); throw new InvalidArgumentException("A backup image is missing."); }
            $hash = hash_init("sha256");
            hash_update_stream($hash, $stream);
            fclose($stream);
            if (!hash_equals((string)($image["sha256"] ?? ""), hash_final($hash))) { @unlink($sqlTemp); throw new InvalidArgumentException("Backup image verification failed."); }
        }
        for ($index = 0; $index < $zip->numFiles; $index++) {
            $entry = $zip->getNameIndex($index);
            if (!is_string($entry) || !isset($expectedEntries[$entry])) { @unlink($sqlTemp); throw new InvalidArgumentException("Backup package contains unsupported files."); }
            unset($expectedEntries[$entry]);
        }
        if ($expectedEntries) { @unlink($sqlTemp); throw new InvalidArgumentException("Backup package is incomplete."); }
        return ["zip" => $zip, "sql_path" => $sqlTemp, "metadata" => $metadata, "path" => $path];
    } catch (Throwable $error) {
        $zip->close();
        throw $error;
    }
}

function backupApplySql(string $sqlPath, string $database, string $host, string $user, string $password): void
{
    if (!preg_match('/^[A-Za-z0-9_]+$/D', $database) || !is_file(SINDAY_BACKUP_CLIENT)) throw new RuntimeException("The XAMPP database restore utility is unavailable.");
    $optionFile = backupCreateOptionFile($host, $user, $password);
    $input = @fopen($sqlPath, "rb");
    if ($input === false) { @unlink($optionFile); throw new RuntimeException("Unable to read the verified SQL backup."); }
    try {
        $command = [SINDAY_BACKUP_CLIENT, "--defaults-extra-file=" . $optionFile, "--default-character-set=utf8mb4", $database];
        $process = @proc_open($command, [0 => $input, 1 => ["pipe", "w"], 2 => ["pipe", "w"]], $pipes, backupStorage());
        if (!is_resource($process)) throw new RuntimeException("Unable to start the XAMPP database restore utility.");
        $stdout = stream_get_contents($pipes[1]); fclose($pipes[1]);
        $stderr = stream_get_contents($pipes[2]); fclose($pipes[2]);
        $exitCode = proc_close($process);
        if ($exitCode !== 0) {
            error_log("Sinday database restore failed with exit code " . (int)$exitCode . ".");
            throw new RuntimeException("Database restore failed. The automatic pre-restore backup is available in Backup History for recovery.");
        }
    } finally {
        if (is_resource($input)) fclose($input);
        @unlink($optionFile);
    }
}

function backupReadSignedMetadata(string $filename): array
{
    backupEnsureStorage();
    if (!backupSafeFileName($filename)) throw new InvalidArgumentException("Invalid backup filename.");
    $path = backupStorage() . "/" . $filename;
    if (!is_file($path)) throw new InvalidArgumentException("Backup file was not found.");
    $zip = new ZipArchive();
    if ($zip->open($path, ZipArchive::RDONLY) !== true) throw new InvalidArgumentException("Backup package is unreadable.");
    try {
        $metadataText = $zip->getFromName("backup_metadata.json");
        if (!is_string($metadataText) || strlen($metadataText) > 1048576) throw new InvalidArgumentException("Backup metadata is missing or invalid.");
        $metadata = json_decode($metadataText, true, 32, JSON_THROW_ON_ERROR);
        if (!is_array($metadata) || ($metadata["format"] ?? null) !== SINDAY_BACKUP_FORMAT || ($metadata["database"] ?? null) !== SINDAY_BACKUP_DATABASE || !is_array($metadata["image_files"] ?? null)) {
            throw new InvalidArgumentException("Unsupported Sinday Store backup.");
        }
        $signature = $metadata["signature"] ?? "";
        if (!is_string($signature) || !hash_equals(hash_hmac("sha256", backupMetadataPayload($metadata), backupKey()), $signature)) {
            throw new InvalidArgumentException("Backup signature verification failed.");
        }
        $expected = ["database.sql" => true, "backup_metadata.json" => true];
        foreach ($metadata["image_files"] as $image) {
            $relative = is_array($image) ? str_replace("\\", "/", (string)($image["path"] ?? "")) : "";
            if (preg_match('~^(?:uploads/products|img)/[A-Za-z0-9._ -]+\.(?:jpg|jpeg|png|webp|gif)$~iD', $relative) !== 1) throw new InvalidArgumentException("Backup image manifest is invalid.");
            $entry = "product_images/" . $relative;
            if (isset($expected[$entry])) throw new InvalidArgumentException("Backup image manifest is invalid.");
            $expected[$entry] = true;
        }
        for ($index = 0; $index < $zip->numFiles; $index++) {
            $entry = $zip->getNameIndex($index);
            if (!is_string($entry) || !isset($expected[$entry])) throw new InvalidArgumentException("Backup package contains unsupported files.");
            unset($expected[$entry]);
        }
        if ($expected) throw new InvalidArgumentException("Backup package is incomplete.");
        return $metadata;
    } finally {
        $zip->close();
    }
}

function backupRestoreImages(array $verified, ?string $targetRoot = null): void
{
    $root = $targetRoot !== null ? realpath($targetRoot) : realpath(__DIR__ . "/..");
    if ($root === false) throw new RuntimeException("Application image storage is unavailable.");
    $zip = $verified["zip"];
    $staged = [];
    try {
        foreach ($verified["metadata"]["image_files"] as $image) {
            $relative = str_replace("/", DIRECTORY_SEPARATOR, $image["path"]);
            $destination = $root . DIRECTORY_SEPARATOR . $relative;
            $directory = dirname($destination);
            if (!is_dir($directory) && !mkdir($directory, 0755, true) && !is_dir($directory)) throw new RuntimeException("Unable to prepare product image storage.");
            $temp = $destination . ".restore-" . bin2hex(random_bytes(6)) . ".tmp";
            $source = $zip->getStream("product_images/" . str_replace(DIRECTORY_SEPARATOR, "/", $relative));
            $target = @fopen($temp, "xb");
            if (!is_resource($source) || $target === false) {
                if (is_resource($source)) fclose($source);
                if (is_resource($target)) fclose($target);
                throw new RuntimeException("Unable to stage restored product images.");
            }
            stream_copy_to_stream($source, $target);
            fclose($source);
            fclose($target);
            $staged[] = [$temp, $destination];
        }
        foreach ($staged as [$temp, $destination]) {
            if (is_file($destination) && !@unlink($destination)) throw new RuntimeException("Unable to replace a product image from the backup.");
            if (!@rename($temp, $destination)) throw new RuntimeException("Unable to install restored product images.");
        }
    } finally {
        foreach ($staged as [$temp]) @unlink($temp);
    }
}

function backupHistory(): array
{
    backupEnsureStorage();
    $history = [];
    foreach (glob(backupStorage() . "/sinday_store_backup_*.zip") ?: [] as $path) {
        $filename = basename($path);
        if (!backupSafeFileName($filename)) continue;
        $status = "Available";
        $createdAt = date(DATE_ATOM, filemtime($path));
        try {
            $metadata = backupReadSignedMetadata($filename);
            $createdAt = (string)($metadata["created_at"] ?? $createdAt);
        } catch (Throwable $error) {
            $status = "Invalid";
        }
        $history[] = ["filename" => $filename, "created_at" => $createdAt, "size" => filesize($path), "type" => "Database + product images", "status" => $status];
    }
    usort($history, static fn($left, $right) => strcmp($right["created_at"], $left["created_at"]));
    return $history;
}


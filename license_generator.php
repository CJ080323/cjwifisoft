<?php
declare(strict_types=1);

require_once __DIR__ . '/license_lib.php';

$values = [
    'device_id' => '',
    'customer' => '',
    'issued_at' => '',
    'expires_at' => '',
    'secret' => env_license_seed(),
];

$result = null;
$error = '';
$dbInfo = null;

if ($_SERVER['REQUEST_METHOD'] === 'POST') {
    $values['device_id'] = strtoupper(trim((string)($_POST['device_id'] ?? '')));
    $values['customer'] = trim((string)($_POST['customer'] ?? ''));
    $values['issued_at'] = trim((string)($_POST['issued_at'] ?? ''));
    $values['expires_at'] = trim((string)($_POST['expires_at'] ?? ''));
    $values['secret'] = trim((string)($_POST['secret'] ?? ''));

    if ($values['device_id'] === '') {
        $error = 'Device ID is required.';
    } elseif ($values['secret'] === '') {
        $error = 'CJ_LICENSE_SEED (secret) is required.';
    } else {
        $payload = build_license_payload(
            $values['device_id'],
            $values['customer'],
            $values['issued_at'] !== '' ? $values['issued_at'] : null,
            $values['expires_at'] !== '' ? $values['expires_at'] : null
        );
        $signature = sign_license_payload($payload, $values['secret']);
        $result = [
            'license_key' => build_simple_license_key($payload['device_id'], $values['secret']),
            'license_token' => build_license_token($payload, $signature),
            'payload' => json_encode($payload, JSON_UNESCAPED_SLASHES),
            'signature' => $signature,
        ];
        $totalRows = append_license_record([
            'generated_at' => utc_now_iso8601(),
            'device_id' => $payload['device_id'],
            'customer' => $payload['customer_name'],
            'issued_at' => $payload['issued_at'],
            'expires_at' => $payload['expires_at'],
            'license_key' => $result['license_key'],
            'license_token' => $result['license_token'],
            'signature' => $signature,
        ]);
        $dbInfo = [
            'rows' => $totalRows,
            'excel_file' => 'data/licenses_database.xls',
        ];
    }
}
?>
<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>CJ License Generator</title>
  <link rel="stylesheet" href="../css/bootstrap4.min.css">
  <link rel="stylesheet" href="../app/static/css/app.css">
</head>
<body class="portal-body" style="--portal-bg-image: url('../app/static/img/bg.jpg');">
  <div class="shell portal-shell">
    <main class="portal-template text-center">
      <section class="animate-area simple-banner">
        <img class="img-fluid logo-banner" src="../app/static/img/logo-small.png" alt="CJ Piso Wifi">
      </section>

      <section class="status-board simple-card">
        <div class="status-pill status-online"><strong>License Generator</strong></div>
        <p class="gateway-copy">Generate a secure license key in <strong>CJXXXXXX-XXXXXXXXXXXX</strong> format.</p>
      </section>

      <?php if ($error !== ''): ?>
        <div class="flash-stack"><div class="flash flash-danger"><?= htmlspecialchars($error, ENT_QUOTES, 'UTF-8') ?></div></div>
      <?php endif; ?>

      <section class="cj-panel template-column simple-card">
        <form method="post" class="template-form simple-form text-left">
          <label for="device_id" class="form-label">Device ID *</label>
          <input id="device_id" name="device_id" class="form-control mb-3" placeholder="OPI1-XXXXXXXXXXXXXXXXXXXXXXXX" value="<?= htmlspecialchars($values['device_id'], ENT_QUOTES, 'UTF-8') ?>" required>

          <label for="customer" class="form-label">Customer Name</label>
          <input id="customer" name="customer" class="form-control mb-3" value="<?= htmlspecialchars($values['customer'], ENT_QUOTES, 'UTF-8') ?>">

          <label for="issued_at" class="form-label">Issued At (optional ISO datetime)</label>
          <input id="issued_at" name="issued_at" class="form-control mb-3" placeholder="2026-01-01T00:00:00+00:00" value="<?= htmlspecialchars($values['issued_at'], ENT_QUOTES, 'UTF-8') ?>">

          <label for="expires_at" class="form-label">Expires At (optional ISO datetime)</label>
          <input id="expires_at" name="expires_at" class="form-control mb-3" placeholder="2027-01-01T00:00:00+00:00" value="<?= htmlspecialchars($values['expires_at'], ENT_QUOTES, 'UTF-8') ?>">

          <label for="secret" class="form-label">CJ License Seed *</label>
          <input id="secret" name="secret" class="form-control mb-3" value="<?= htmlspecialchars($values['secret'], ENT_QUOTES, 'UTF-8') ?>" required>

          <button type="submit" class="btn btn-success button-rnd mt-2">Generate License</button>
        </form>
      </section>

      <?php if (is_array($result)): ?>
      <section class="cj-panel template-column simple-card">
        <div class="text-left">
          <label class="form-label">License Key (use this)</label>
          <input class="form-control mb-3" readonly value="<?= htmlspecialchars($result['license_key'], ENT_QUOTES, 'UTF-8') ?>">

          <label class="form-label">License Token (legacy)</label>
          <textarea class="form-control mb-3" rows="3" readonly><?= htmlspecialchars($result['license_token'], ENT_QUOTES, 'UTF-8') ?></textarea>

          <label class="form-label">Payload JSON (legacy)</label>
          <textarea class="form-control mb-3" rows="4" readonly><?= htmlspecialchars($result['payload'], ENT_QUOTES, 'UTF-8') ?></textarea>

          <label class="form-label">Signature (legacy)</label>
          <input class="form-control" readonly value="<?= htmlspecialchars($result['signature'], ENT_QUOTES, 'UTF-8') ?>">

          <?php if (is_array($dbInfo)): ?>
            <hr>
            <p class="gateway-copy mb-2">
              Saved to Excel database: <strong><?= htmlspecialchars($dbInfo['excel_file'], ENT_QUOTES, 'UTF-8') ?></strong><br>
              Total records: <strong><?= (int)$dbInfo['rows'] ?></strong>
            </p>
            <a class="btn btn-primary button-rnd" href="<?= htmlspecialchars($dbInfo['excel_file'], ENT_QUOTES, 'UTF-8') ?>" download>Download Excel Database</a>
          <?php endif; ?>
        </div>
      </section>
      <?php endif; ?>
    </main>
  </div>
</body>
</html>

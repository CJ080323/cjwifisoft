#!/usr/bin/env php
<?php

declare(strict_types=1);

function utc_now_iso8601(): string
{
    return gmdate('Y-m-d\TH:i:s+00:00');
}

function build_license_payload(string $deviceId, string $customerName = '', ?string $issuedAt = null, ?string $expiresAt = null): array
{
    return [
        'device_id' => trim($deviceId),
        'customer_name' => trim($customerName),
        'issued_at' => trim($issuedAt ?: utc_now_iso8601()),
        'expires_at' => trim($expiresAt ?: ''),
    ];
}

function canonicalize_license_payload(array $payload): string
{
    $normalized = [
        'customer_name' => trim((string) ($payload['customer_name'] ?? '')),
        'device_id' => trim((string) ($payload['device_id'] ?? '')),
        'expires_at' => trim((string) ($payload['expires_at'] ?? '')),
        'issued_at' => trim((string) ($payload['issued_at'] ?? '')),
    ];

    return json_encode($normalized, JSON_UNESCAPED_SLASHES);
}

function sign_license_payload(array $payload, string $secret): string
{
    return hash_hmac('sha256', canonicalize_license_payload($payload), $secret);
}

function print_help(): void
{
    $help = <<<TXT
CJ Piso Wifi PHP license helper

Usage:
  php scripts/licensing/license_tool.php generate --device-id <DEVICE_ID> [--customer <NAME>] [--issued-at <ISO>] [--expires-at <ISO>] [--secret <SECRET>]

Example:
  CJ_LICENSE_SEED='your-signing-secret' php scripts/licensing/license_tool.php generate --device-id OPI1-XXXXXXXXXXXXXXXXXXXXXXXX --customer "Customer Name"

TXT;

    fwrite(STDOUT, $help);
}

function parse_args(array $argv): array
{
    $command = $argv[1] ?? '';
    if ($command !== 'generate') {
        print_help();
        exit($command === '' ? 0 : 1);
    }

    $options = [
        'device-id' => '',
        'customer' => '',
        'issued-at' => null,
        'expires-at' => null,
        'secret' => getenv('CJ_LICENSE_SEED') ?: getenv('PISO_LICENSE_SECRET') ?: '',
    ];

    for ($i = 2, $count = count($argv); $i < $count; $i++) {
        $arg = $argv[$i];
        if (!str_starts_with($arg, '--')) {
            fwrite(STDERR, "Unexpected argument: {$arg}\n");
            exit(1);
        }

        $key = substr($arg, 2);
        if (!array_key_exists($key, $options)) {
            fwrite(STDERR, "Unknown option: --{$key}\n");
            exit(1);
        }

        $value = $argv[$i + 1] ?? null;
        if ($value === null || str_starts_with($value, '--')) {
            fwrite(STDERR, "Missing value for --{$key}\n");
            exit(1);
        }

        $options[$key] = $value;
        $i++;
    }

    if ($options['device-id'] === '') {
        fwrite(STDERR, "Missing required option: --device-id\n");
        exit(1);
    }
    if ($options['secret'] === '') {
        fwrite(STDERR, "Missing signing secret. Set --secret or CJ_LICENSE_SEED.\n");
        exit(1);
    }

    return $options;
}

$options = parse_args($argv);
$payload = build_license_payload(
    $options['device-id'],
    (string) $options['customer'],
    $options['issued-at'] !== null ? (string) $options['issued-at'] : null,
    $options['expires-at'] !== null ? (string) $options['expires-at'] : null
);
$signature = sign_license_payload($payload, (string) $options['secret']);

fwrite(STDOUT, "Payload:\n");
fwrite(STDOUT, json_encode($payload, JSON_UNESCAPED_SLASHES) . "\n\n");
fwrite(STDOUT, "Signature:\n{$signature}\n");

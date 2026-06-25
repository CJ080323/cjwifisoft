#!/usr/bin/env php
<?php

declare(strict_types=1);

require_once __DIR__ . '/license_lib.php';

function print_help(): void
{
    $help = <<<TXT
CJ License Generator (PHP)

Usage:
  php generator/license_generator.php generate --device-id <DEVICE_ID> [--customer <NAME>] [--issued-at <ISO>] [--expires-at <ISO>] [--secret <SEED>]

Notes:
  - Uses CJ_LICENSE_SEED by default.
  - Falls back to PISO_LICENSE_SECRET for compatibility.

Example:
  php generator/license_generator.php generate --device-id OPI1-XXXXXXXXXXXXXXXXXXXXXXXX --customer "Customer Name"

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
        'secret' => env_license_seed(),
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
    if (!is_string($options['secret']) || trim($options['secret']) === '') {
        fwrite(STDERR, "Missing signing seed. Set --secret or CJ_LICENSE_SEED.\n");
        exit(1);
    }
    return $options;
}

$options = parse_args($argv);
$payload = build_license_payload(
    (string)$options['device-id'],
    (string)$options['customer'],
    is_string($options['issued-at']) ? $options['issued-at'] : null,
    is_string($options['expires-at']) ? $options['expires-at'] : null
);
$secret = (string)$options['secret'];
$signature = sign_license_payload($payload, $secret);
$simpleKey = build_simple_license_key($payload['device_id'], $secret);
$token = build_license_token($payload, $signature);

fwrite(STDOUT, "License Key:\n{$simpleKey}\n\n");
fwrite(STDOUT, "License Token:\n{$token}\n\n");
fwrite(STDOUT, "Payload:\n" . json_encode($payload, JSON_UNESCAPED_SLASHES) . "\n\n");
fwrite(STDOUT, "Signature:\n{$signature}\n");

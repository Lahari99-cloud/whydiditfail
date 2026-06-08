#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")"
WDIF_CMD="${WDIF_CMD:-wdif}"

clear
echo "$ wdif replay baseline.wdif"
$WDIF_CMD replay baseline.wdif
sleep 1

echo
echo "$ wdif replay candidate.wdif"
$WDIF_CMD replay candidate.wdif
sleep 1

echo
echo "$ wdif align baseline.wdif candidate.wdif"
$WDIF_CMD align baseline.wdif candidate.wdif
sleep 1

echo
echo "$ wdif diff baseline.wdif candidate.wdif --evidence"
$WDIF_CMD diff baseline.wdif candidate.wdif --evidence

#!/bin/bash
# =============================================================================
# process_one_bin.sh
# Runs CheckM2 on exactly ONE bin FASTA file, outputs ONE result row.
# Unit of work: one call = one pod.
#
# Usage:
#   docker run --rm \
#       -v /path/to/bins:/input \
#       -v /path/to/output:/output \
#       -v /path/to/checkm2_database:/database \
#       checkm2-standalone /input/bin_name.fa
#
# Output:
#   /output/<bin_name>_result.tsv
# =============================================================================

set -euo pipefail

BIN_FILE="$1"
BIN_NAME=$(basename "$BIN_FILE" .fa)

DATABASE_PATH="/database/CheckM2_database/uniref100.KO.1.dmnd"
OUTDIR="/output/${BIN_NAME}_workdir"
FINAL_RESULT="/output/${BIN_NAME}_result.tsv"

mkdir -p "$OUTDIR"

echo "[INFO] Processing bin: $BIN_NAME"
echo "[INFO] Started: $(date)"
START=$(date +%s)

checkm2 predict \
    --input "$BIN_FILE" \
    --output-directory "$OUTDIR" \
    --database_path "$DATABASE_PATH" \
    --threads 1 \
    -x fa \
    --force

END=$(date +%s)
ELAPSED=$((END - START))

if [[ -f "$OUTDIR/quality_report.tsv" ]]; then
    cp "$OUTDIR/quality_report.tsv" "$FINAL_RESULT"
    echo "[INFO] Done in ${ELAPSED}s. Result: $FINAL_RESULT"
else
    echo "[ERROR] No quality_report.tsv produced for $BIN_NAME"
    exit 1
fi

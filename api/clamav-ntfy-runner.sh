#!/bin/sh
# ClamAV runner with ntfy.sh notifications.
# POSIX sh. Requires: curl, clamscan (optional: freshclam).
# Usage: clamav-ntfy-runner.sh [options] -- <clamscan args>
# Required: NTFY_TOPIC (env or --ntfy-topic). At least one scan target after --.

set -e

# -----------------------------------------------------------------------------
# Defaults (design: run_freshclam=true, alert_on_findings=true, alert_on_completion=false)
# -----------------------------------------------------------------------------
NTFY_TOPIC="${NTFY_TOPIC:-}"
NTFY_TOKEN="${NTFY_TOKEN:-}"
NTFY_BASE_URL="${NTFY_BASE_URL:-https://ntfy.sh}"
ALERT_ON_COMPLETION="${ALERT_ON_COMPLETION:-0}"
ALERT_ON_FINDINGS="${ALERT_ON_FINDINGS:-1}"
RUN_FRESHCLAM="${RUN_FRESHCLAM:-1}"
# Booleans: 1/true/yes/on => true, 0/false/no/off => false
_parse_bool() {
    case "$1" in
        ''|0|false|no|off|FALSE|NO|OFF) return 1 ;;
        *) return 0 ;;
    esac
}

# -----------------------------------------------------------------------------
# Usage
# -----------------------------------------------------------------------------
usage() {
    cat << 'USAGE'
Usage: clamav-ntfy-runner.sh [options] -- <clamscan args>

Required:
  NTFY_TOPIC (env) or --ntfy-topic TOPIC   ntfy topic (required)
  At least one argument after --           scan target(s) for clamscan (e.g. -- /path/to/scan)

Optional (env or CLI; CLI overrides env):
  NTFY_TOKEN (env) or --ntfy-token TOKEN   ntfy auth token (optional; no header if unset)
  NTFY_BASE_URL (env) or --ntfy-base-url URL   default: https://ntfy.sh
  ALERT_ON_COMPLETION / --alert-on-completion / --no-alert-on-completion   default: off
  ALERT_ON_FINDINGS   / --alert-on-findings   / --no-alert-on-findings    default: on
  RUN_FRESHCLAM       / --run-freshclam      / --no-run-freshclam        default: on

Example:
  NTFY_TOPIC=my-topic ./clamav-ntfy-runner.sh --no-run-freshclam -- --recursive /data
USAGE
}

# -----------------------------------------------------------------------------
# Parse CLI (before -- we set vars; after -- we keep as clamscan args in "$@")
# -----------------------------------------------------------------------------
while [ $# -gt 0 ]; do
    case "$1" in
        --)
            shift
            break
            ;;
        --ntfy-topic)
            if [ -z "${2:-}" ]; then echo "Missing value for --ntfy-topic" >&2; exit 1; fi
            NTFY_TOPIC="$2"
            shift 2
            ;;
        --ntfy-token)
            NTFY_TOKEN="$2"
            shift 2
            ;;
        --ntfy-base-url)
            NTFY_BASE_URL="$2"
            shift 2
            ;;
        --alert-on-completion)
            ALERT_ON_COMPLETION=1
            shift
            ;;
        --no-alert-on-completion)
            ALERT_ON_COMPLETION=0
            shift
            ;;
        --alert-on-findings)
            ALERT_ON_FINDINGS=1
            shift
            ;;
        --no-alert-on-findings)
            ALERT_ON_FINDINGS=0
            shift
            ;;
        --run-freshclam)
            RUN_FRESHCLAM=1
            shift
            ;;
        --no-run-freshclam)
            RUN_FRESHCLAM=0
            shift
            ;;
        --help|-h)
            usage
            exit 0
            ;;
        -*)
            echo "Unknown option: $1" >&2
            usage >&2
            exit 1
            ;;
        *)
            echo "Pass-through args must come after --. Use: $0 [options] -- <clamscan args>" >&2
            usage >&2
            exit 1
            ;;
    esac
done

# Resolve final booleans (env defaults applied above; CLI may have overridden)
_parse_bool "$ALERT_ON_COMPLETION" && alert_on_completion=1 || alert_on_completion=0
_parse_bool "$ALERT_ON_FINDINGS" && alert_on_findings=1 || alert_on_findings=0
_parse_bool "$RUN_FRESHCLAM" && run_freshclam=1 || run_freshclam=0

# Validation
if [ -z "${NTFY_TOPIC:-}" ]; then
    echo "Error: NTFY_TOPIC is required (set env or use --ntfy-topic)." >&2
    usage >&2
    exit 1
fi
if [ $# -eq 0 ]; then
    echo "Error: At least one scan target required after -- (e.g. -- /path/to/scan)." >&2
    usage >&2
    exit 1
fi

# Normalize base URL (strip trailing slash)
case "$NTFY_BASE_URL" in
    */) NTFY_BASE_URL="${NTFY_BASE_URL%?}" ;;
esac

# -----------------------------------------------------------------------------
# ntfy send (best-effort; no retries)
# -----------------------------------------------------------------------------
_ntfy_send() {
    title="$1"
    body="$2"
    priority="${3:-default}"
    url="${NTFY_BASE_URL}/${NTFY_TOPIC}"
    if [ -n "${NTFY_TOKEN:-}" ]; then
        if ! curl -sf -X POST -d "$body" -H "Title: $title" -H "Priority: $priority" -H "Authorization: Bearer $NTFY_TOKEN" "$url"; then
            echo "ntfy: POST failed (best-effort)" >&2
        fi
    else
        if ! curl -sf -X POST -d "$body" -H "Title: $title" -H "Priority: $priority" "$url"; then
            echo "ntfy: POST failed (best-effort)" >&2
        fi
    fi
}

# -----------------------------------------------------------------------------
# Optional: freshclam (on failure: send warning, then proceed)
# -----------------------------------------------------------------------------
if [ "$run_freshclam" -eq 1 ]; then
    if ! freshclam 2>&1; then
        _ntfy_send "ClamAV: freshclam failed" "freshclam failed, proceeding with existing DB. Check logs." "high"
    fi
fi

# -----------------------------------------------------------------------------
# clamscan: stream output and capture for parsing + exit code
# -----------------------------------------------------------------------------
TMPDIR_SCAN=$(mktemp -d)
trap 'rm -rf "$TMPDIR_SCAN"' EXIT
CLAMSCAN_LOG="$TMPDIR_SCAN/log"
CLAMSCAN_EXIT="$TMPDIR_SCAN/exit"
# Run clamscan; tee to log so we see output and can parse. Capture exit code in file.
# Prefer line-buffered output when stdbuf is available (live log tail in the UI).
if command -v stdbuf >/dev/null 2>&1; then
    _buf() { stdbuf -oL -eL "$@"; }
else
    _buf() { "$@"; }
fi
( _buf clamscan "$@"; echo $? > "$CLAMSCAN_EXIT" ) 2>&1 | _buf tee "$CLAMSCAN_LOG" || true
clamscan_exit=2
[ -f "$CLAMSCAN_EXIT" ] && clamscan_exit=$(cat "$CLAMSCAN_EXIT")

# Parse summary: "Infected files: N" and "Scanned files: M" (allow leading space)
infected_count=0
scanned_count=0
if [ -f "$CLAMSCAN_LOG" ]; then
    line_inf=$(grep -E 'Infected files: [0-9]+' "$CLAMSCAN_LOG" | tail -n 1)
    line_scan=$(grep -E 'Scanned files: [0-9]+' "$CLAMSCAN_LOG" | tail -n 1)
    case "$line_inf" in
        *"Infected files: "*) infected_count="${line_inf##*Infected files: }"; infected_count="${infected_count%% *}"; ;;
    esac
    case "$line_scan" in
        *"Scanned files: "*) scanned_count="${line_scan##*Scanned files: }"; scanned_count="${scanned_count%% *}"; ;;
    esac
fi
# Fallback from exit code when parsing failed
[ "$clamscan_exit" -eq 1 ] && [ -z "$infected_count" ] && infected_count=1
[ -z "$scanned_count" ] && scanned_count=0

# Status for notifications
scan_status="ok"
[ "$clamscan_exit" -eq 1 ] && scan_status="infected"
[ "$clamscan_exit" -eq 2 ] && scan_status="error"

# -----------------------------------------------------------------------------
# Notifications
# -----------------------------------------------------------------------------
if [ "$alert_on_completion" -eq 1 ]; then
    case "$scan_status" in
        ok)      body="Scan finished. No infected files." ;;
        infected) body="Scan finished. Infected files: ${infected_count} (scanned: ${scanned_count})." ;;
        error)   body="Scan failed or incomplete (clamscan error). Check logs." ;;
    esac
    _ntfy_send "ClamAV scan complete" "$body" "default"
fi

if [ "$alert_on_findings" -eq 1 ] && [ "${infected_count:-0}" -gt 0 ] 2>/dev/null; then
    _ntfy_send "ClamAV: infected files found" "${infected_count} infected, ${scanned_count} scanned." "high"
fi

# Always exit 0 (requirements)
exit 0

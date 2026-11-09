#!/bin/sh
# capstone measurement wrapper. POSIX sh only: workload images may have dash or busybox sh.
#
#   /capstone/measure.sh -- <workload command> [args...]
#
# Injected by the engine (an init container copies it into an emptyDir); the workload image is
# never modified. It runs the command as a child, samples `anon` from the container's own
# cgroup memory.stat every CAPSTONE_SAMPLE_SECONDS, and at the end prints one line:
#
#   CAPSTONE_MEASURE {"version":1,"exit_code":...,"anon_peak_bytes":...,...}
#
# While the command runs it also prints `CAPSTONE_PEAK {"anon_bytes":N}` each time the sampled
# maximum has grown by CAPSTONE_PEAK_STEP_BYTES. If the kernel kills the whole container
# (Kubernetes sets memory.oom.group on cgroup v2), the final line is lost, but the last
# CAPSTONE_PEAK line is still in the log and is a lower bound of the peak.
#
# The wrapper exits with the command's exit code.

CG="${CAPSTONE_CGROUP_DIR:-/sys/fs/cgroup}"
INTERVAL="${CAPSTONE_SAMPLE_SECONDS:-0.5}"
STEP="${CAPSTONE_PEAK_STEP_BYTES:-16777216}"

if [ "${1:-}" = "--" ]; then shift; fi
if [ "$#" -eq 0 ]; then
    echo "measure.sh: no command given (usage: measure.sh -- cmd [args...])" >&2
    exit 2
fi

# key_field FILE KEY: set REPLY to the value of KEY in a flat "key value" file, or null.
# No command substitution, so sampling does not fork.
key_field() {
    REPLY=null
    [ -r "$1" ] || return 0
    while read -r _k _v; do
        if [ "$_k" = "$2" ]; then REPLY=$_v; return 0; fi
    done < "$1"
}

# one_value FILE: set REPLY to the single value in FILE, or null ("max" is kept as a string).
one_value() {
    REPLY=null
    [ -r "$1" ] || return 0
    read -r REPLY < "$1" || REPLY=null
    case $REPLY in
        '' ) REPLY=null ;;
        *[!0-9]* ) REPLY="\"$REPLY\"" ;;
    esac
}

now_ns() {
    _t=$(date +%s%N)
    case $_t in *[!0-9]* | '' ) _t=null ;; esac
}

now_ns; start_ns=$_t

"$@" &
child=$!
trap 'kill -TERM "$child" 2>/dev/null' TERM INT HUP

anon_max=0
emitted=0
samples=0
while kill -0 "$child" 2>/dev/null; do
    key_field "$CG/memory.stat" anon
    if [ "$REPLY" != null ] && [ "$REPLY" -gt "$anon_max" ]; then anon_max=$REPLY; fi
    samples=$((samples + 1))
    if [ $((anon_max - emitted)) -ge "$STEP" ]; then
        echo "CAPSTONE_PEAK {\"anon_bytes\":$anon_max}"
        emitted=$anon_max
    fi
    sleep "$INTERVAL"
done
wait "$child"
rc=$?
now_ns; end_ns=$_t

key_field "$CG/memory.stat" anon
if [ "$REPLY" != null ] && [ "$REPLY" -gt "$anon_max" ]; then anon_max=$REPLY; fi

if [ "$start_ns" = null ] || [ "$end_ns" = null ]; then wall=null; else wall=$((end_ns - start_ns)); fi

one_value "$CG/memory.peak"; mem_peak=$REPLY
one_value "$CG/memory.swap.peak"; swap_peak=$REPLY
one_value "$CG/memory.max"; mem_max=$REPLY
key_field "$CG/memory.events" oom; oom=$REPLY
key_field "$CG/memory.events" oom_kill; oom_kill=$REPLY
key_field "$CG/cpu.stat" usage_usec; usage=$REPLY
key_field "$CG/cpu.stat" user_usec; user=$REPLY
key_field "$CG/cpu.stat" system_usec; system=$REPLY
key_field "$CG/cpu.stat" nr_periods; periods=$REPLY
key_field "$CG/cpu.stat" nr_throttled; throttled=$REPLY
key_field "$CG/cpu.stat" throttled_usec; throttled_usec=$REPLY

# Leading newline: the workload's last output line may lack one.
printf '\nCAPSTONE_MEASURE {"version":1,"exit_code":%s,"wall_ns":%s,"anon_peak_bytes":%s,"samples":%s,"interval_s":"%s","memory_peak_bytes":%s,"swap_peak_bytes":%s,"memory_max":%s,"oom":%s,"oom_kill":%s,"usage_usec":%s,"user_usec":%s,"system_usec":%s,"nr_periods":%s,"nr_throttled":%s,"throttled_usec":%s}\n' \
    "$rc" "$wall" "$anon_max" "$samples" "$INTERVAL" "$mem_peak" "$swap_peak" "$mem_max" \
    "$oom" "$oom_kill" "$usage" "$user" "$system" "$periods" "$throttled" "$throttled_usec"
exit "$rc"

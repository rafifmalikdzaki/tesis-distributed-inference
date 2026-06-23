#!/bin/bash
# Grant the rustiflow binary the Linux capabilities it needs to load TC eBPF WITHOUT root.
#
# RustiFlow attaches SchedClassifier programs via a clsact qdisc (TC ingress/egress) and reads
# events over a BPF ring buffer. The minimal capability set:
#   cap_bpf         - bpf() syscall: load programs + maps (works even with
#                     kernel.unprivileged_bpf_disabled=2, because the binary HOLDS the cap)
#   cap_perfmon     - ring-buffer / verifier paths on locked-down kernels
#   cap_net_admin   - add the clsact qdisc + attach the TC classifier
#   cap_sys_resource- optional: lets bump_memlock_rlimit() succeed (harmless if dropped;
#                     kernel >=5.11 uses memcg accounting so it is not required)
#
# This is the ONLY step that needs sudo, and it is one-time PER BUILD: capabilities live on the
# inode, so `cargo build` (new inode) drops them — re-run this after each rebuild.
#
# tcpreplay is unaffected: it runs inside sec_attacker via `docker exec` (docker-group membership).
set -e

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
BIN="${RUSTIFLOW_BIN:-$REPO_ROOT/RustiFlow/target/release/rustiflow}"
CAPS="cap_bpf,cap_perfmon,cap_net_admin,cap_sys_resource+ep"

if [ ! -x "$BIN" ]; then
    echo "❌ rustiflow binary not found: $BIN"
    echo "   Build it first: (cd RustiFlow && cargo build --release)"
    exit 1
fi

echo "Granting caps to $BIN"
echo "  $CAPS"
sudo setcap "$CAPS" "$BIN"
echo "Verify:"
getcap "$BIN"

if ! id -nG | tr ' ' '\n' | grep -qx docker; then
    echo ""
    echo "⚠️  You are NOT in the 'docker' group (needed for tcpreplay via docker exec):"
    echo "     sudo usermod -aG docker $USER   # then re-login / newgrp docker"
fi
echo ""
echo "✅ rustiflow can now run non-root. Run the sweep without sudo:"
echo "     bash scripts/run_loadbalance_collection.sh"

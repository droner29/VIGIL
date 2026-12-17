# VIGIL — Zero-Budget Deployment Guide

## 1. Zero-Budget Architecture
VIGIL runs as a single FastAPI process serving both `/api/*` endpoints and the compiled React SPA (`frontend/dist`), backed by SQLite in WAL mode on persistent disk, exposed via HTTPS **Cloudflare Tunnel**.
**Total Paid Cloud Infrastructure Required**: `$0/month`.

## 2. Deployment Candidate Evaluation
1. **Preferred Candidate**: Oracle Cloud Infrastructure (OCI) Always Free (`ap-hyderabad-1` or `ap-mumbai-1` India Home Region):
   - Eligible Compute: `VM.Standard.A1.Flex` (Ampere ARM64, up to 4 OCPUs & 24 GB RAM Always Free; target 1–2 OCPUs / 4–8 GB RAM) or `VM.Standard.E2.1.Micro` (1 OCPU / 1 GB RAM).
   - Eligible Storage & Network: Always Free boot volume (within 200 GB account limit), 1 Reserved/Ephemeral Public IPv4 (within Always Free tier), 10 TB/month outbound transfer.
   - Known Constraints: `Out of host capacity` is common for A1.Flex in busy regions; idle instances (<20% CPU/network/memory over 7 days per Oracle policy) may be reclaimed. Never upgrade off Always Free tier.
2. **Fallback Plan (Zero-Cost Local Production + Cloudflare Quick Tunnel)**:
   - Run compiled production build locally (`uvicorn backend.api.main:app --host 127.0.0.1 --port 8000`).
   - Verify outbound India IPv4 via `https://api.ipify.org`.
   - Expose HTTPS public URL via `cloudflared tunnel --url http://127.0.0.1:8000` (temporary `trycloudflare.com` demo URL active while local host stays up).

## 3. IP Whitelisting for Delta Exchange
Delta Exchange requires private keys to originate from an explicitly whitelisted outbound IP:
1. Run `scripts/check_egress_ip.ps1` (or `curl -4 https://api.ipify.org` on the Linux VM).
2. Add that exact India IPv4 address in Delta Exchange -> AlgoHub -> Manage API Keys.
3. Never route authenticated Delta traffic through shared dynamic proxies that mask egress IP.

## 4. Production Artifacts Included in Repo (`deploy/`)
- `deploy/build_production.ps1` & `deploy/build_production.sh` (runs frontend `npm run build` + Alembic DB migration check)
- `deploy/vigil.service` (systemd unit bound to `127.0.0.1:8000`, auto-restart on boot/failure)
- `deploy/cloudflared-config.yml` (Named/Quick tunnel ingress to `127.0.0.1:8000`)
- `deploy/backup_sqlite.sh` (safe online SQLite `.backup` + optional GPG encryption + retention rotation)
- `deploy/logrotate-vigil.conf` (log rotation for systemd/file logs)
- `.github/workflows/ci.yml` (free GitHub Actions CI: backend pytest + frontend Vitest + TypeScript build)


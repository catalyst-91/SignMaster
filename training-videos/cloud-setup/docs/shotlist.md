# Set up the cloud server: shot list
90 s · 96 bpm · 144 beats · formats: 16x9 (primary), 9x16
Music: synthesized lo-fi bed · VO: none (captions carry the instructions)

| # | beats | time | shot | asset | motion and caption |
|---|---|---|---|---|---|
| 1 | 0-8 | 0.0-5.0 s | Title | Type | "Set up your server in the cloud" |
| 2 | 8-20 | 5.0-12.5 s | What you need | Type list | A Linux cloud server (Oracle Cloud's free Ampere works) · a domain name · Docker |
| 3 | 20-36 | 12.5-22.5 s | Step 1: Create the server | Type card (no fake console) | Oracle: Compute -> Instances -> Create. VM.Standard.A1.Flex, 2 OCPU, 12 GB, Ubuntu 24.04, public IP. |
| 4 | 36-52 | 22.5-32.5 s | Step 2: Open the firewall | Port table | 80 and 443 open (green); 8080 and 8089 stay closed (red). Oracle note: security list AND iptables, not ufw. |
| 5 | 52-64 | 32.5-40.0 s | Step 3: Install Docker | Terminal panel, real command | curl -fsSL https://get.docker.com | sudo sh types on. |
| 6 | 64-76 | 40.0-47.5 s | Step 4: Point your domain | Diagram | A record: signage.example.com -> server's public IP. |
| 7 | 76-96 | 47.5-60.0 s | Step 5: Start SIGNMASTER | Terminal + diagram | Download the compose files, set SIGNMASTER_DOMAIN in .env, docker compose up -d. Diagram: internet -> Caddy (HTTPS) -> SIGNMASTER. |
| 8 | 96-112 | 60.0-70.0 s | Step 6: Create the admin | setup.png | Zoom on the setup form. "Open your address and create the administrator straight away." |
| 9 | 112-128 | 70.0-80.0 s | Step 7: Backups and updates | Terminal + updates.png | docker compose pull && docker compose up -d; Updates panel crop. |
| 10 | 128-140 | 80.0-87.5 s | Recap | Checklist | Seven steps tick off. |
| 11 | 140-144 | 87.5-90.0 s | End card | Wordmark | "Full guide: docs/install/oracle-cloud.md" |

9x16: screenshot cropped to the step's focus area in the top 60 %, caption below at 1.6x size; phone captures (m-*.png) used for dashboard, players, schedule and templates.
Brand: ink #111317, accent #2ec4a9, IBM Plex Sans (display) + IBM Plex Mono (commands).

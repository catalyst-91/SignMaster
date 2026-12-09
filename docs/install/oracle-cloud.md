# Run SIGNMASTER on Oracle Cloud (OCI)

This guide sets up a SIGNMASTER server on Oracle Cloud Infrastructure, so screens at your sites can
connect to it over the internet. It covers the Oracle-specific parts: the instance, Oracle's two
firewalls and its free-tier rules. For everything after that (HTTPS, pairing players, backups and
updates) it hands over to the general [cloud guide](cloud-docker.md).

Oracle's console is redesigned from time to time, so menu names may differ slightly from the ones
here.

## Choose an instance

| Shape | Processor | Suits | Cost |
| --- | --- | --- | --- |
| **VM.Standard.A1.Flex**, 2 OCPU, 12 GB | Ampere (arm64) | Most installations, hundreds of screens | Inside the Always Free allowance |
| VM.Standard.E2.1.Micro, 1 GB | AMD (x86) | A handful of screens, little video processing | Always Free, but slow |
| VM.Standard.E5.Flex, 2 OCPU, 16 GB | AMD (x86) | Paid accounts that want x86 | Paid |

The SIGNMASTER Docker image runs on both arm64 and x86, so Ampere is the usual choice. Use the
**Ubuntu 24.04** image: the rest of this guide assumes it.

The Always Free allowance includes up to 4 Ampere OCPUs, 24 GB of memory, 200 GB of block storage
and 10 TB of outbound data a month, shared across your instances.

## 1. Create the instance

1. Sign in to the OCI console and pick your **home region** (top right). Choose the region nearest
   most of your screens.
2. Open **Compute → Instances → Create instance**.
3. **Name**: for example `signmaster`.
4. **Image and shape**: choose **Change image → Ubuntu → Canonical Ubuntu 24.04**, then
   **Change shape → Ampere → VM.Standard.A1.Flex**, with 2 OCPUs and 12 GB of memory.
5. **Networking**: create a new virtual cloud network (VCN) with a **public subnet**, and leave
   **Assign a public IPv4 address** on.
6. **SSH keys**: choose **Generate a key pair for me** and download the private key, or paste your
   own public key. You can't add one later from the console, so keep this key safe.
7. **Boot volume**: the default (about 47 GB) is fine to start with. Raise it if you'll store a lot
   of video; Always Free covers 200 GB in total.
8. Choose **Create**.

**"Out of capacity" error?** Free Ampere capacity often runs out. Try another availability domain
in the same form, try again later, or upgrade the account to Pay As You Go (below), which usually
gets capacity sooner and still costs nothing within the Always Free allowance.

When the instance is running, note its **public IP address** on the instance page.

### Keep the address

The public IP stays with the instance while it exists. If you might delete and recreate the
instance, reserve the address instead: on the instance page open **Attached VNICs → the VNIC →
IPv4 addresses**, edit the address and choose **Reserved public IP**. A reserved address can be
moved to a new instance, so your DNS record and every player keep working.

## 2. Open Oracle's network firewall

Oracle blocks all inbound traffic except SSH until you allow it, in the subnet's **security list**.

1. On the instance page, click the **subnet** name, then open **Security** (or **Security lists**)
   and choose the **Default Security List**.
2. Choose **Add Ingress Rules** and add:

| Source CIDR | IP protocol | Destination port | Why |
| --- | --- | --- | --- |
| `0.0.0.0/0` | TCP | `80` | Certificate issuing and redirect to HTTPS |
| `0.0.0.0/0` | TCP | `443` | The dashboard and players |
| `0.0.0.0/0` | UDP | `443` | HTTP/3 (optional, a little faster) |

Leave the existing SSH rule on port 22. For better security, change its source from `0.0.0.0/0` to
your own IP address followed by `/32`.

Don't add 8080 or 8089: SIGNMASTER is only reached through Caddy, and network discovery doesn't work
over the internet.

## 3. Connect and open the server's own firewall

Connect with the key you downloaded (on Windows, use PowerShell; the user name is `ubuntu`):

```bash
chmod 600 ~/Downloads/ssh-key-*.key
```

```bash
ssh -i ~/Downloads/ssh-key-*.key ubuntu@YOUR_PUBLIC_IP
```

Oracle's Ubuntu images also have their own firewall rules that reject everything except SSH. Don't
use `ufw` on these images: Oracle advises against it because it can lock you out. Add rules with
`iptables` instead.

List the current rules and find the `REJECT` line:

```bash
sudo iptables -L INPUT --line-numbers
```

Insert the new rules above it. On a fresh image the `REJECT` rule is number 6; if yours is
different, use its number in place of `6`:

```bash
sudo iptables -I INPUT 6 -p tcp --dport 80 -m state --state NEW -j ACCEPT
```

```bash
sudo iptables -I INPUT 6 -p tcp --dport 443 -m state --state NEW -j ACCEPT
```

```bash
sudo iptables -I INPUT 6 -p udp --dport 443 -j ACCEPT
```

Save them so they survive a reboot:

```bash
sudo netfilter-persistent save
```

## 4. Install Docker

```bash
curl -fsSL https://get.docker.com | sudo sh
```

```bash
sudo usermod -aG docker ubuntu && newgrp docker
```

Check it works (on Ampere this prints `aarch64`):

```bash
docker run --rm hello-world && uname -m
```

## 5. Point a domain at it

Players and browsers need a name, not just an IP address, so that HTTPS works. At your DNS provider,
add an **A record** such as `signage.example.com` pointing at the instance's public IP. Check it:

```bash
getent hosts signage.example.com
```

No domain yet? Buy one from any registrar, or use a free dynamic DNS name (for example from
DuckDNS) that you point at the IP.

## 6. Start SIGNMASTER

From here the steps are the same as on any cloud server. Follow the
[cloud guide from step 4, "Start SIGNMASTER with HTTPS"](cloud-docker.md#4-start-signmaster-with-https),
then create the administrator account and connect your players. Skip its step 3: you've already
opened both firewalls.

## Oracle-specific notes

### Idle Always Free instances can be reclaimed

On free-tier accounts, Oracle may stop Always Free instances it considers idle (very low processor,
network and memory use over a week). A signage server with only a few screens can look idle. To
avoid this, upgrade the account to **Pay As You Go** (**Billing → Upgrade and manage payment**).
You keep the Always Free allowance and pay nothing unless you go over it. Set a budget alert under
**Billing → Budgets** so any charge is noticed straight away.

### Backups

Keep a copy of your data outside the instance:

- **Boot volume backups**: on the instance page, open **Boot volume → Backups** and create a
  backup, or attach a backup policy so it happens on a schedule. Always Free includes 5 volume
  backups.
- **SIGNMASTER backups**: make one with
  `docker compose exec signmaster signmaster backup --media`, then copy `/data/backups` off the
  server, as described in the [cloud guide](cloud-docker.md#8-backups). Oracle Object Storage
  (20 GB on Always Free) is a good place to keep them.

### Bandwidth

Always Free includes 10 TB of outbound data a month, which is far more than most signage networks
use: each file goes to each screen only once.

## Troubleshooting

| What you see | What to check |
| --- | --- |
| The browser can't reach the server at all | Both firewalls must allow 80 and 443: the security list (step 2) and `iptables` (step 3). Run `sudo iptables -L INPUT --line-numbers` and check the `ACCEPT` rules for 80 and 443 are above the `REJECT` rule. |
| The certificate isn't issued | The DNS record must point at the public IP, and port 80 must be open in both firewalls. See `docker compose logs caddy`. |
| SSH is refused after a reboot | You probably used `ufw`. Connect through the instance's **Console connection** in OCI and remove the `ufw` rules. |
| `exec format error` when the container starts | The image is from release 1.0.1 or earlier, which was built for x86 only. Pull the latest release. |
| The instance stopped by itself | See *Idle Always Free instances can be reclaimed* above. |

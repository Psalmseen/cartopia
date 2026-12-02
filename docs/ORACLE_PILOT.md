# Hosting the pilot on Oracle Cloud Always Free

One free virtual machine runs the whole stack from [DEPLOYMENT.md](DEPLOYMENT.md) (Caddy, web, API,
worker, PostgreSQL, Redis) with Docker Compose. It stays on, so payment reports and scheduled
payouts are not missed the way they are on a sleeping host. Read [PILOT.md](PILOT.md) for the pilot
controls and go-live checks.

Keep every key and password to yourself: type them on the server or in Oracle's console, never
into chat or the repository.

## What to know first

- **You run the server.** Updates, disk space, restarts and security patches are yours. There is
  no managed database.
- **The free allowance changes.** Guides disagree on the current size of the always-free Arm
  machine (4 CPUs and 24 GB, or a reduced 2 CPUs and 12 GB). Check Oracle's Always Free page when
  you sign up. This app runs on 2 CPUs and 4 GB or more, but building the web image needs the
  memory, so add swap if you get less.
- **Idle machines can be reclaimed.** Oracle may stop free machines that sit nearly idle for a
  week. Upgrading the account to **Pay As You Go** is widely advised: you are still charged
  nothing while you stay within the free limits, and reclaiming stops. It needs a card.
- **Sign-up needs a card** and a home region you cannot change later. Arm capacity is often "out
  of capacity" in popular regions; retry later or try another availability domain.
- **A domain is required.** Production needs https, and store addresses need `*.yourdomain` pointed
  at the server. Free addresses such as `*.nip.io` will not work for Paystack's live webhook and
  store subdomains.
- Everything else in the pilot (invites, pause switch, two-factor, legal pages) works as it does
  anywhere else.

## 1. Create the machine

1. In the Oracle console: **Compute → Instances → Create**. Choose the **Ampere (Arm) A1** shape,
   the largest free size available, and **Ubuntu 24.04 (aarch64)**. Upload your SSH public key.
2. Give the boot volume 100 GB or more (the free allowance is 200 GB in total).
3. Under the instance's **VCN → Security List**, add ingress rules for TCP 80 and 443 and UDP 443
   from `0.0.0.0/0`. Leave SSH (22) as it is.
4. Note the public IP. Reserve it (**Networking → Reserved public IPs**) so it never changes.
5. Point your domain's records at that IP, as listed in [DEPLOYMENT.md](DEPLOYMENT.md).

## 2. Prepare the server

```bash
ssh ubuntu@<server ip>
```

Ubuntu images on Oracle block ports in the machine's own firewall as well. Open them and install
Docker:

```bash
sudo iptables -I INPUT 6 -p tcp --dport 80 -j ACCEPT
sudo iptables -I INPUT 6 -p tcp --dport 443 -j ACCEPT
sudo iptables -I INPUT 6 -p udp --dport 443 -j ACCEPT
sudo netfilter-persistent save
curl -fsSL https://get.docker.com | sudo sh
sudo usermod -aG docker ubuntu
```

Log out and back in, then confirm `docker compose version` works. If the machine has under 8 GB
of memory, add swap before building:

```bash
sudo fallocate -l 4G /swapfile && sudo chmod 600 /swapfile && sudo mkswap /swapfile && sudo swapon /swapfile
```

## 3. Deploy

Follow **First deployment** in [DEPLOYMENT.md](DEPLOYMENT.md), with these pilot values in
`infra/.env.production`:

| Name | Value |
|---|---|
| `ROOT_DOMAIN` | your domain |
| `ENVIRONMENT` | `production` |
| `PAYSTACK_SECRET_KEY` | your `sk_live_…` key, typed on the server |
| `SITE_PASSWORD` | leave empty so customers can register |
| `COMPANY_NAME`, `SUPPORT_EMAIL`, `COMPANY_ADDRESS` | shown on the terms and privacy pages |
| `SMTP_*`, `EMAIL_FROM` | a provider with your domain verified (otherwise customers get no email) |

The first build on an Arm machine takes several minutes. Then create your admin, sign in, and set up
two-factor sign-in when asked. Set Paystack's live webhook as described in DEPLOYMENT.md.

## 4. Backups

On a single server the backup must leave the machine, or it is lost with it.

1. Make a private bucket (for example on Backblaze B2) **separate from your uploads bucket**, with
   a key limited to it. On Backblaze set the lifecycle rule to **Keep only the last version**.
2. Create `infra/.env.backup` on the server (`chmod 600`):

   ```
   BACKUP_PASSPHRASE=<a long random passphrase; keep a copy in your password manager>
   BACKUP_S3_ENDPOINT=https://s3.<region>.backblazeb2.com
   BACKUP_S3_REGION=<region>
   BACKUP_S3_BUCKET=<bucket>
   BACKUP_S3_KEY_ID=<key id>
   BACKUP_S3_KEY=<key>
   ```

3. Run it once by hand, then schedule it daily:

   ```bash
   sh infra/scripts/backup_offsite.sh
   crontab -e   # add:  25 1 * * *  cd /srv/cartopia && sh infra/scripts/backup_offsite.sh >> /var/log/cartopia-offsite.log 2>&1
   ```

4. Uploaded photos and identity documents are not in that dump. Keep using
   `sh infra/scripts/backup.sh` (database and files, 14 days, on the same disk) and copy its
   `backups/` folder off the machine too, or store uploads in a bucket with versioning
   (`STORAGE_BACKEND=s3`).
5. **Rehearse a restore** with `infra/scripts/restore_backup.sh` (see [PILOT.md](PILOT.md)) before
   inviting anyone.

The GitHub backup workflow in `.github/workflows/backup.yml` is for databases you can reach from
the internet (such as Neon). It will fail on this setup; disable it in the Actions tab.

## 5. Keep it healthy

- Add an outside uptime monitor on the two health addresses in DEPLOYMENT.md, and email yourself
  when it fails. A free server can fail without anyone noticing.
- Keep the system patched: `sudo apt update && sudo apt upgrade` monthly, and turn on
  `unattended-upgrades`.
- Watch disk space (`df -h`); Docker images and logs accumulate. `docker system prune` removes old
  images.
- Updating the site: the **Updating** steps in DEPLOYMENT.md.

## If Oracle will not give you a machine

Capacity and sign-in checks are the usual blockers. A small paid server (a few dollars a month at
any VPS provider) runs the same setup with the same steps from step 2 onward.

# Demo shop

A small coffee shop to break on purpose while SentinelX watches it. It needs Python 3.10 or newer and nothing else. It runs only on your own computer, and all its data is made up.

The shop has a deliberate flaw. Its login runs as a separate process, and when that process is down the shop skips the login check, so anyone can read the private orders. The safeguard turns the check back on for every failure, then restarts login.

## Connect it once

Install SentinelX first, as described on the website. Then open PowerShell in this folder and start the shop:

```powershell
python shop.py
```

Open http://127.0.0.1:4000 to see it. In a second terminal, in the same folder, register it:

```powershell
sentinelx init
```

| Question | Answer |
| --- | --- |
| Application name | `Demo shop` |
| Website or health-check URL | `http://127.0.0.1:4000/health/login` |
| Source | `auth` |
| Optional local log file | `shop.log` |

Write the safeguard configuration and copy the control token:

```powershell
python shop.py connect
```

```powershell
Get-Content .demo\control-token | Set-Clipboard
```

Then run the next command and paste the token when it asks. Nothing appears while you paste. Leave the verification token empty.

```powershell
sentinelx integrate application.integration.json
```

## Run the demo

Keep the shop running. Start the agent in the second terminal. The first line stops a busy computer from opening an incident of its own:

```powershell
$env:SENTINELX_METRICS_ENABLED = "false"
```

```powershell
sentinelx start
```

Open the dashboard in a third terminal:

```powershell
sentinelx dashboard
```

1. In the shop, select **Stop the login service**. The orders appear although nobody is signed in.
2. Wait for the incident in the dashboard. This usually takes 15 to 30 seconds.
3. Read the analysis and approve the safeguard.
4. The agent applies it and runs five checks. In the shop, the orders are closed and login works again.
5. To try again, wait until the incident is resolved, then select **Reset the demo**.

Sample account in the shop: `customer@example.com`, `sample-password`.

Do not put this shop on the internet. The flaw is real.

# Phase One — Secure IAM Configuration (Road Ferry)

> **Status:** Local configuration files prepared & validated. **Zero AWS resources have been created.**
> **Region:** `ap-south-1` (Mumbai) · **Repo:** `Road-Ferry/road-ferry-platform`
> **Budget Guardrail:** AWS Free Plan (\$100 credits, expires **June 29, 2027**) · Target monthly spend: **< \$15/month**
> **Hard Rules:** No AWS Organizations, no Free Plan upgrade, no root CLI credentials, no permanent GitHub AWS keys, no billable infrastructure created during Phase One.

---

## Architecture Summary (Two Identities + Three Roles)

| Principal | Purpose | Permissions |
|---|---|---|
| `road-ferry-admin` *(human bootstrap only)* | One-time IAM / initial bootstrap setup | MFA required (`mfa-enforcement-policy.json`). **NOT** used by AI agent or everyday CLI. |
| `road-ferry-dev` *(CLI profile `road-ferry` + AWS MCP)* | Everyday development & read-only/budget inspection | MFA required + `RoadFerryDevPolicy` (`road-ferry-dev-policy.json`). **NO** `AdministratorAccess`, **NO** `PowerUserAccess`, **NO** prod secret reads, **NO** IAM mutations, **NO** billable create/delete actions. |
| `RoadFerryStagingDeployRole` | GitHub Actions OIDC (`staging` environment only) | `ssm:SendCommand` only on `ap-south-1` EC2 tagged `Project=road-ferry` + `Environment=staging`. |
| `RoadFerryProductionDeployRole` | GitHub Actions OIDC (`production` environment — **manual approval required**) | `ssm:SendCommand` only on `ap-south-1` EC2 tagged `Project=road-ferry` + `Environment=production`. |
| `RoadFerryEC2AppRole` (`RoadFerryEC2AppProfile`) | EC2 runtime instance role | `AmazonSSMManagedInstanceCore` + private S3 `private/*` + CloudWatch Logs `/road-ferry/*` + SSM Parameter Store read-only `/road-ferry/*`. |

---

## Step-by-Step AWS Console Guide (Begin Here)

### Step A — Verify Root Hardening & Budget Alerts (One-Time, Root Console Only)
1. Sign into the AWS Console as Root (only for this one-time check).
2. Open **IAM → Security credentials** and verify:
   - Root MFA device is **Active**.
   - Root **Access keys** count is **0** (delete any if present).
3. Open **Billing & Cost Management → Budgets → Create budget** (free alerts):
   - Monthly cost budget: **\$15.00** with email alerts at **50% (\$7.50)**, **80% (\$12.00)**, and **100% (\$15.00)** forecasted & actual.
   - Optional credit-burn check: keep total usage well under **\$15/mo** across the Free Plan window.
4. Open **IAM → Account settings** and confirm a strong password policy (min 14 chars, upper/lower/number/symbol, prevent reuse).

### Step B — Create MFA Enforcement Policy (Console)
1. Open **IAM → Policies → Create policy → JSON**.
2. Paste contents of `deploy/iam/mfa-enforcement-policy.json`.
3. Name it `RoadFerryMFAEnforcementPolicy` and click **Create policy**.

### Step C — Create Bootstrap Admin Identity (`road-ferry-admin`) — Separate from AI/Dev
1. Open **IAM → User groups → Create group**:
   - Name: `RoadFerryBootstrapAdmins`
   - Attach: `AdministratorAccess` **AND** `RoadFerryMFAEnforcementPolicy`.
2. Open **IAM → Users → Create user**:
   - Name: `road-ferry-admin`
   - Enable AWS Management Console access (custom strong password; require reset if preferred).
   - Add to group `RoadFerryBootstrapAdmins`.
3. Sign out of Root, sign into Console as `road-ferry-admin`.
4. Open **IAM → Users → `road-ferry-admin` → Security credentials → Assign MFA device** (Authenticator app / Passkey).
5. Sign out and sign back in as `road-ferry-admin` so MFA is active on the session.

### Step D — Create Everyday Development & AWS MCP Identity (`road-ferry-dev`)
1. Stay signed in as `road-ferry-admin` (with MFA).
2. Open **IAM → Policies → Create policy → JSON**:
   - Paste contents of `deploy/iam/road-ferry-dev-policy.json` (replace `<ACCOUNT_ID>` with your 12-digit account ID).
   - Name: `RoadFerryDevPolicy`.
   - Confirm **neither** `AdministratorAccess` **nor** `PowerUserAccess` is attached!
3. Open **IAM → Users → Create user**:
   - Name: `road-ferry-dev`
   - Enable AWS Management Console access (custom strong password).
   - Attach directly (or via group `RoadFerryDevelopers`):
     - `RoadFerryDevPolicy`
     - `RoadFerryMFAEnforcementPolicy`
4. Sign in as `road-ferry-dev`, open **Security credentials → Assign MFA device**, and complete MFA activation.

### Step E — Re-Authenticate Local CLI Profiles (Non-Root!)
1. Remove the old cached root `login_session` line under `[profile road-ferry]` in `~/.aws/config` (leave `region = ap-south-1`).
2. Authenticate the everyday profile as `road-ferry-dev`:
   ```bash
   /Users/abhay/.local/bin/aws login --profile road-ferry --region ap-south-1
   /Users/abhay/.local/bin/aws sts get-caller-identity --profile road-ferry --region ap-south-1
   ```
   Confirm `Arn` ends with `:user/road-ferry-dev` (NOT `:root`!).
3. Authenticate a separate short-lived bootstrap profile when creating approved IAM roles:
   ```bash
   /Users/abhay/.local/bin/aws login --profile road-ferry-admin --region ap-south-1
   /Users/abhay/.local/bin/aws sts get-caller-identity --profile road-ferry-admin --region ap-south-1
   ```
   Log out `road-ferry-admin` after Phase One bootstrap finishes!

### Step F — Dry-Run & Apply Phase One IAM Roles (ONLY After Explicit Approval)
1. First run the safe **dry-run**:
   ```bash
   bash deploy/iam/bootstrap-iam.sh --profile road-ferry-admin --bucket road-ferry-private-media-placeholder
   ```
2. Review output carefully. Only after explicit approval, run with `--apply`:
   ```bash
   bash deploy/iam/bootstrap-iam.sh --profile road-ferry-admin --bucket road-ferry-private-media-placeholder --apply
   ```

---

## GitHub Environment Secrets to Set After Role Creation

- **Environment `staging`** (`Settings → Environments → staging`):
  - Secret `AWS_STAGING_DEPLOY_ROLE_ARN` = `arn:aws:iam::<ACCOUNT_ID>:role/RoadFerryStagingDeployRole`
  - Var `AWS_REGION` = `ap-south-1`
- **Environment `production`** (`Settings → Environments → production` — enable **Required reviewers** for mandatory manual approval!):
  - Secret `AWS_PRODUCTION_DEPLOY_ROLE_ARN` = `arn:aws:iam::<ACCOUNT_ID>:role/RoadFerryProductionDeployRole`
  - Var `AWS_REGION` = `ap-south-1`

---

## Verification Checklist (Do Not Mark Complete Until Checked!)

- [ ] Root user has MFA enabled, 0 access keys, and CLI root session logged out.
- [ ] AWS Budget alert set at **\$15/month** (50% / 80% / 100%).
- [ ] `road-ferry-admin` created with MFA (separate from everyday dev/MCP).
- [ ] `road-ferry-dev` created with MFA, `RoadFerryDevPolicy` only (no Admin/PowerUser).
- [ ] `aws sts get-caller-identity --profile road-ferry` returns `:user/road-ferry-dev`.
- [ ] `RoadFerryStagingDeployRole` and `RoadFerryProductionDeployRole` created via OIDC (no static keys).
- [ ] `RoadFerryEC2AppRole` and `RoadFerryEC2AppProfile` created.
- [ ] `road-ferry-admin` CLI session logged out after bootstrap completes.
- [ ] Zero EC2, RDS, S3, NAT Gateway, or ALB resources created in Phase One.

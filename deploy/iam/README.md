# Phase One — Secure IAM Configuration (Road Ferry)

> **Status:** Policy templates prepared. **Do NOT create AWS resources or attach policies until explicitly approved.**
> **Region:** `ap-south-1` (Mumbai) · **CLI Profile:** `road-ferry` · **Repo:** `Road-Ferry/road-ferry-platform`

## 1. Root Account Hardening (One-Time, Console Only)

1. Confirm Root user has **MFA enabled** (hardware key or authenticator app).
2. Confirm Root user has **zero active IAM access keys**.
3. Log out Root CLI sessions (already completed).
4. Set a **strong password policy** under IAM → Account Settings.
5. Configure **AWS Budgets** alerts immediately to protect your \$100 Free Plan credits (expires June 29, 2027):
   - \$10 warning (10%)
   - \$25 warning (25%)
   - \$50 warning (50%)
   - \$80 critical (80%)

## 2. Create Non-Root Admin Identity (Console One-Time Step)

Prefer **IAM Identity Center (SSO)** if enabled, or create a single dedicated IAM user:

1. Create IAM Group `RoadFerryAdmins` and attach:
   - `AdministratorAccess` (for initial bootstrap only; narrow later if desired)
   - `mfa-enforcement-policy.json` (blocks actions unless MFA is present)
2. Create IAM User `road-ferry-admin` inside `RoadFerryAdmins`.
3. Enable MFA on `road-ferry-admin`.
4. **Replace the `road-ferry` CLI profile** so it no longer references `:root`:
   ```bash
   # Sign in with the NON-ROOT IAM user (preferred AWS CLI v2.44+ browser login):
   aws login --profile road-ferry --region ap-south-1
   # Verify caller identity shows user/road-ferry-admin (NOT :root!):
   aws sts get-caller-identity --profile road-ferry --region ap-south-1
   ```
   *(If `aws login` keeps the cached root ARN, remove the `login_session` line under `[profile road-ferry]` in `~/.aws/config` first, then run `aws login --profile road-ferry --region ap-south-1`.)*

## 3. Role & Policy Templates Included Here

| File | Purpose |
|---|---|
| `mfa-enforcement-policy.json` | Requires MFA before IAM users can perform API/console actions |
| `github-oidc-trust-policy.json` | Trust policy allowing **only** GitHub Actions environments `staging` and `production` in `Road-Ferry/road-ferry-platform` to assume the deploy role via OIDC (no static AWS keys!) |
| `github-deploy-policy.json` | Least-privilege deploy permissions: `ssm:SendCommand` only on EC2 instances tagged `Project=road-ferry` in `ap-south-1` using `AWS-RunShellScript` |
| `ec2-app-instance-trust-policy.json` | EC2 service trust policy for the application host role |
| `ec2-app-instance-policy.json` | Least-privilege runtime permissions: private S3 prefix `private/*`, CloudWatch Logs `/road-ferry/*`, and SSM Parameter Store read-only under `/road-ferry/*` |

Also attach the AWS-managed policy `AmazonSSMManagedInstanceCore` to the EC2 instance role so SSM Session Manager & deployment work without exposing SSH port 22.

## 4. Exact Provisioning Commands (Run ONLY After Approval)

Replace `<ACCOUNT_ID>` and `<PRIVATE_MEDIA_BUCKET>` in a temporary copy (do NOT commit real account IDs/bucket names if the repo is public).

```bash
# 1. Create GitHub Actions OIDC provider (once per AWS account)
aws iam create-open-id-connect-provider \
  --url https://token.actions.githubusercontent.com \
  --client-id-list sts.amazonaws.com \
  --profile road-ferry

# 2. Create GitHub Deploy Role + attach least-privilege policy
aws iam create-role \
  --role-name RoadFerryGitHubDeployRole \
  --assume-role-policy-document file:///tmp/rf-iam/github-oidc-trust-policy.json \
  --profile road-ferry

aws iam put-role-policy \
  --role-name RoadFerryGitHubDeployRole \
  --policy-name RoadFerryGitHubDeployPolicy \
  --policy-document file:///tmp/rf-iam/github-deploy-policy.json \
  --profile road-ferry

# 3. Create EC2 Instance Role + Instance Profile
aws iam create-role \
  --role-name RoadFerryEC2AppRole \
  --assume-role-policy-document file:///tmp/rf-iam/ec2-app-instance-trust-policy.json \
  --profile road-ferry

aws iam attach-role-policy \
  --role-name RoadFerryEC2AppRole \
  --policy-arn arn:aws:iam::aws:policy/AmazonSSMManagedInstanceCore \
  --profile road-ferry

aws iam put-role-policy \
  --role-name RoadFerryEC2AppRole \
  --policy-name RoadFerryEC2AppPolicy \
  --policy-document file:///tmp/rf-iam/ec2-app-instance-policy.json \
  --profile road-ferry

aws iam create-instance-profile \
  --instance-profile-name RoadFerryEC2AppProfile \
  --profile road-ferry

aws iam add-role-to-instance-profile \
  --instance-profile-name RoadFerryEC2AppProfile \
  --role-name RoadFerryEC2AppRole \
  --profile road-ferry
```

## 5. Verification Checklist

- [ ] `aws sts get-caller-identity --profile road-ferry` returns a **non-root** IAM user or SSO role ARN.
- [ ] Root user has MFA enabled and zero access keys.
- [ ] AWS Budget alerts configured against the \$100 Free Plan credits.
- [ ] `RoadFerryGitHubDeployRole` trust policy has **no wildcards** on `sub` (`staging` and `production` environments only).
- [ ] `RoadFerryEC2AppRole` S3 permissions are restricted to `private/*` only.
- [ ] No static AWS access keys stored in GitHub Secrets, `.env`, or source code.

> **Recommendation for GitHub Actions OIDC separation:** For stricter isolation, create two separate deploy roles (`RoadFerryGitHubDeployStaging` and `RoadFerryGitHubDeployProd`) each trusting only its matching environment and tagged EC2 instances.

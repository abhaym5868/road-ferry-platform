#!/usr/bin/env bash
# Road Ferry Phase One IAM Bootstrap Script
# SAFE BY DEFAULT: runs in DRY-RUN mode unless --apply is explicitly passed.
# NEVER uses root credentials, NEVER creates EC2/RDS/S3/NAT/ALB, NEVER enables AWS Organizations.
#
# Usage (dry run - prints plan only):
#   bash deploy/iam/bootstrap-iam.sh --profile road-ferry-admin --bucket <private-media-bucket-placeholder>
#
# Usage (apply ONLY after explicit review & approval):
#   bash deploy/iam/bootstrap-iam.sh --profile road-ferry-admin --bucket <private-media-bucket-placeholder> --apply

set -euo pipefail

AWS_BIN="${AWS_BIN:-$(command -v aws || echo /Users/abhay/.local/bin/aws)}"
REGION="ap-south-1"
PROFILE=""
BUCKET_NAME=""
APPLY="false"
DEV_USER_NAME="road-ferry-dev"
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

while [[ $# -gt 0 ]]; do
  case "$1" in
    --profile) PROFILE="${2:?}"; shift 2 ;;
    --bucket) BUCKET_NAME="${2:?}"; shift 2 ;;
    --region) REGION="${2:?}"; shift 2 ;;
    --dev-user) DEV_USER_NAME="${2:?}"; shift 2 ;;
    --apply) APPLY="true"; shift ;;
    *) echo "Unknown argument: $1" >&2; exit 1 ;;
  esac
done

if [[ -z "$PROFILE" || -z "$BUCKET_NAME" ]]; then
  echo "Usage: $0 --profile <non-root-bootstrap-profile> --bucket <private-media-bucket-name> [--apply]" >&2
  exit 1
fi

if [[ ! -x "$AWS_BIN" ]]; then
  echo "AWS CLI not found at $AWS_BIN" >&2
  exit 1
fi

echo "Verifying caller identity for profile '${PROFILE}' in region '${REGION}'..."
CALLER_ARN="$("$AWS_BIN" sts get-caller-identity --profile "$PROFILE" --region "$REGION" --query 'Arn' --output text)"
ACCOUNT_ID="$("$AWS_BIN" sts get-caller-identity --profile "$PROFILE" --region "$REGION" --query 'Account' --output text)"

echo "Caller ARN: ${CALLER_ARN}"
echo "Account ID: ${ACCOUNT_ID}"

if [[ "$CALLER_ARN" == *":root" ]]; then
  echo "REFUSING TO RUN: Root credentials are forbidden for Phase One automation." >&2
  exit 1
fi

WORK_DIR="$(mktemp -d -t road-ferry-iam-XXXXXX)"
trap 'rm -rf "$WORK_DIR"' EXIT

render_policy() {
  local src="$1"
  local dst="$2"
  sed \
    -e "s/<ACCOUNT_ID>/${ACCOUNT_ID}/g" \
    -e "s/<PRIVATE_MEDIA_BUCKET>/${BUCKET_NAME}/g" \
    "$src" > "$dst"
  python3 -m json.tool "$dst" >/dev/null
}

render_policy "${SCRIPT_DIR}/github-staging-oidc-trust-policy.json"    "${WORK_DIR}/staging-trust.json"
render_policy "${SCRIPT_DIR}/github-staging-deploy-policy.json"        "${WORK_DIR}/staging-deploy.json"
render_policy "${SCRIPT_DIR}/github-production-oidc-trust-policy.json" "${WORK_DIR}/production-trust.json"
render_policy "${SCRIPT_DIR}/github-production-deploy-policy.json"     "${WORK_DIR}/production-deploy.json"
render_policy "${SCRIPT_DIR}/ec2-app-instance-trust-policy.json"       "${WORK_DIR}/ec2-trust.json"
render_policy "${SCRIPT_DIR}/ec2-app-instance-policy.json"             "${WORK_DIR}/ec2-policy.json"
render_policy "${SCRIPT_DIR}/road-ferry-dev-policy.json"               "${WORK_DIR}/dev-policy.json"

echo ""
echo "Planned IAM resources (ALL \$0 / non-billable IAM primitives):"
echo "  1. OIDC Provider: https://token.actions.githubusercontent.com (aud: sts.amazonaws.com)"
echo "  2. Role: RoadFerryStagingDeployRole    (staging GitHub Environment only)"
echo "  3. Role: RoadFerryProductionDeployRole (production GitHub Environment only)"
echo "  4. Role: RoadFerryEC2AppRole + Instance Profile: RoadFerryEC2AppProfile"
echo "     (AmazonSSMManagedInstanceCore + private S3 prefix + /road-ferry/* logs & SSM params)"
echo "  5. Customer-Managed Policy: RoadFerryDevPolicy attached to IAM user '${DEV_USER_NAME}'"
echo "     (NO AdministratorAccess, NO PowerUserAccess)"
echo ""
echo "No EC2, RDS, S3 buckets, NAT Gateways, Load Balancers, or AWS Organizations changes will be made."

if [[ "$APPLY" != "true" ]]; then
  echo ""
  echo "DRY RUN COMPLETE. All rendered JSON policies validated cleanly."
  echo "Re-run with --apply ONLY after explicit review and approval."
  exit 0
fi

# 1. GitHub Actions OIDC Provider (idempotent)
OIDC_ARN="arn:aws:iam::${ACCOUNT_ID}:oidc-provider/token.actions.githubusercontent.com"
if ! "$AWS_BIN" iam get-open-id-connect-provider --open-id-connect-provider-arn "$OIDC_ARN" --profile "$PROFILE" >/dev/null 2>&1; then
  echo "Creating GitHub Actions OIDC provider..."
  "$AWS_BIN" iam create-open-id-connect-provider \
    --url https://token.actions.githubusercontent.com \
    --client-id-list sts.amazonaws.com \
    --profile "$PROFILE"
else
  echo "OIDC provider already exists: ${OIDC_ARN}"
fi

# 2. RoadFerryStagingDeployRole
echo "Configuring RoadFerryStagingDeployRole..."
if ! "$AWS_BIN" iam get-role --role-name RoadFerryStagingDeployRole --profile "$PROFILE" >/dev/null 2>&1; then
  "$AWS_BIN" iam create-role \
    --role-name RoadFerryStagingDeployRole \
    --assume-role-policy-document "file://${WORK_DIR}/staging-trust.json" \
    --description "GitHub Actions OIDC deploy role for Road Ferry staging environment" \
    --profile "$PROFILE"
else
  "$AWS_BIN" iam update-assume-role-policy \
    --role-name RoadFerryStagingDeployRole \
    --policy-document "file://${WORK_DIR}/staging-trust.json" \
    --profile "$PROFILE"
fi
"$AWS_BIN" iam put-role-policy \
  --role-name RoadFerryStagingDeployRole \
  --policy-name RoadFerryStagingDeployPolicy \
  --policy-document "file://${WORK_DIR}/staging-deploy.json" \
  --profile "$PROFILE"

# 3. RoadFerryProductionDeployRole
echo "Configuring RoadFerryProductionDeployRole..."
if ! "$AWS_BIN" iam get-role --role-name RoadFerryProductionDeployRole --profile "$PROFILE" >/dev/null 2>&1; then
  "$AWS_BIN" iam create-role \
    --role-name RoadFerryProductionDeployRole \
    --assume-role-policy-document "file://${WORK_DIR}/production-trust.json" \
    --description "GitHub Actions OIDC deploy role for Road Ferry production environment (manual approval required)" \
    --profile "$PROFILE"
else
  "$AWS_BIN" iam update-assume-role-policy \
    --role-name RoadFerryProductionDeployRole \
    --policy-document "file://${WORK_DIR}/production-trust.json" \
    --profile "$PROFILE"
fi
"$AWS_BIN" iam put-role-policy \
  --role-name RoadFerryProductionDeployRole \
  --policy-name RoadFerryProductionDeployPolicy \
  --policy-document "file://${WORK_DIR}/production-deploy.json" \
  --profile "$PROFILE"

# 4. RoadFerryEC2AppRole + Instance Profile
echo "Configuring RoadFerryEC2AppRole..."
if ! "$AWS_BIN" iam get-role --role-name RoadFerryEC2AppRole --profile "$PROFILE" >/dev/null 2>&1; then
  "$AWS_BIN" iam create-role \
    --role-name RoadFerryEC2AppRole \
    --assume-role-policy-document "file://${WORK_DIR}/ec2-trust.json" \
    --description "EC2 application runtime role for Road Ferry" \
    --profile "$PROFILE"
fi
"$AWS_BIN" iam attach-role-policy \
  --role-name RoadFerryEC2AppRole \
  --policy-arn arn:aws:iam::aws:policy/AmazonSSMManagedInstanceCore \
  --profile "$PROFILE"
"$AWS_BIN" iam put-role-policy \
  --role-name RoadFerryEC2AppRole \
  --policy-name RoadFerryEC2AppPolicy \
  --policy-document "file://${WORK_DIR}/ec2-policy.json" \
  --profile "$PROFILE"

if ! "$AWS_BIN" iam get-instance-profile --instance-profile-name RoadFerryEC2AppProfile --profile "$PROFILE" >/dev/null 2>&1; then
  "$AWS_BIN" iam create-instance-profile \
    --instance-profile-name RoadFerryEC2AppProfile \
    --profile "$PROFILE"
  "$AWS_BIN" iam add-role-to-instance-profile \
    --instance-profile-name RoadFerryEC2AppProfile \
    --role-name RoadFerryEC2AppRole \
    --profile "$PROFILE"
fi

# 5. Customer-managed least-privilege policy for everyday dev/MCP user
DEV_POLICY_ARN="arn:aws:iam::${ACCOUNT_ID}:policy/RoadFerryDevPolicy"
echo "Configuring RoadFerryDevPolicy for '${DEV_USER_NAME}'..."
if ! "$AWS_BIN" iam get-policy --policy-arn "$DEV_POLICY_ARN" --profile "$PROFILE" >/dev/null 2>&1; then
  "$AWS_BIN" iam create-policy \
    --policy-name RoadFerryDevPolicy \
    --policy-document "file://${WORK_DIR}/dev-policy.json" \
    --description "Least-privilege everyday development and AWS MCP inspection policy (no admin/poweruser)" \
    --profile "$PROFILE"
fi
if "$AWS_BIN" iam get-user --user-name "$DEV_USER_NAME" --profile "$PROFILE" >/dev/null 2>&1; then
  "$AWS_BIN" iam attach-user-policy \
    --user-name "$DEV_USER_NAME" \
    --policy-arn "$DEV_POLICY_ARN" \
    --profile "$PROFILE"
else
  echo "NOTE: IAM user '${DEV_USER_NAME}' not found yet — create it in Console with MFA first, then attach ${DEV_POLICY_ARN}."
fi

echo ""
echo "Phase One IAM setup complete."
echo "Next steps: verify identities and configure GitHub Environment secrets:"
echo "  staging    -> AWS_STAGING_DEPLOY_ROLE_ARN=arn:aws:iam::${ACCOUNT_ID}:role/RoadFerryStagingDeployRole"
echo "  production -> AWS_PRODUCTION_DEPLOY_ROLE_ARN=arn:aws:iam::${ACCOUNT_ID}:role/RoadFerryProductionDeployRole"

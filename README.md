# CGE-P Capstone — Acme Health Intake

This derivative preserves the starter patient-intake workload and adds a HIPAA Security Rule-mapped Terraform baseline, six tested Rego policies, a GitHub Actions evidence pipeline, and an OSCAL component. See [WRITEUP.md](WRITEUP.md) for design choices, control coverage, trade-offs, and remaining gaps.

## Local prerequisites

- Terraform `1.17.3` (the version in `.terraform-version`), OPA, Conftest `0.71.1`, AWS CLI v2, and Cosign `2.4.3`.
- For local scanning, install TFLint and Gitleaks with Homebrew: `brew install tflint gitleaks`. CI pins TFLint `0.66.0` and Gitleaks `8.30.1`.
- Checkov `3.4.20` and Semgrep `1.190.0` require Python 3.12. To keep the Python packages isolated, bootstrap `uv` in a virtual environment and create a separate scanner environment:

  ```bash
  python3 -m venv "$HOME/.venvs/cge-rubric-bootstrap"
  "$HOME/.venvs/cge-rubric-bootstrap/bin/python" -m pip install uv
  "$HOME/.venvs/cge-rubric-bootstrap/bin/uv" python install 3.12
  "$HOME/.venvs/cge-rubric-bootstrap/bin/uv" venv \
    --python 3.12 "$HOME/.venvs/cge-rubric-scanners-312"
  "$HOME/.venvs/cge-rubric-bootstrap/bin/uv" pip install \
    --python "$HOME/.venvs/cge-rubric-scanners-312/bin/python" \
    --only-binary cryptography 'cryptography<50' -r security-scan-requirements.txt
  ```

- On Intel macOS, Semgrep `1.190.0` has no native runtime. Run the Semgrep check in the Ubuntu PR workflow on that platform; the other local scanners can run normally.
- The scanner suite uses the same pinned versions in the PR workflow. Its Checkov report retains all current findings; `.checkov-baseline.json` records reviewed check/resource pairs and rationales, and the gate fails on any new unreviewed finding. Sanitized reports are uploaded as a separate 30-day Actions artifact.
- The local Gitleaks directory scan includes uncommitted files; CI additionally scans the full Git history.

Run local scanner checks from the repository root:

```bash
source "$HOME/.venvs/cge-rubric-scanners-312/bin/activate"
tflint --chdir=terraform
mkdir -p /tmp/cgep-checkov
checkov -d terraform --framework terraform --soft-fail --quiet --compact \
  --output json --output-file-path /tmp/cgep-checkov
python3 scripts/checkov-baseline.py \
  /tmp/cgep-checkov/results_json.json .checkov-baseline.json
gitleaks dir . --redact
```

On Linux or Apple Silicon macOS, run Semgrep locally with:

```bash
semgrep scan --config p/ci --metrics off --error .
```

Intel macOS should use the PR workflow for Semgrep because version `1.190.0` has no native runtime for that platform.

The offline Terraform and policy checks do not need AWS credentials. AWS credentials are required only for live deploy, audit, and evidence-download commands.

## Grader verification

1. **Terraform:** Run `terraform -chdir=terraform fmt -check -recursive`. The successful trusted-main workflow's Plan step also runs `init`, `validate`, and a full plan with GitHub OIDC credentials.
2. **Policies:** Run `make policy-test` and `opa test ./policies`. The suite covers GAP-01 through GAP-05 and GAP-07; each policy declares severity/remediation metadata and cites its HIPAA control in deny messages. PR checks evaluate GAP-04 against the offline plan and test the others with fixtures; trusted-main checks the full saved plan.
3. **OSCAL:** The component references the project-maintained HIPAA crosswalk at `oscal/catalogs/hipaa-security-rule.json`; it is not an official HIPAA catalog. With Trestle 3.11.0, validate it in a temporary workspace:

   ```bash
   tmp="$(mktemp -d)"
   trap 'rm -rf "$tmp"' EXIT
   trestle init --local --trestle-root "$tmp"
   mkdir -p "$tmp/component-definitions/acme-health-intake"
   cp oscal/components/acme-health-intake.json \
     "$tmp/component-definitions/acme-health-intake/component-definition.json"
   trestle validate \
     --file component-definitions/acme-health-intake/component-definition.json \
     --trestle-root "$tmp"
   ```

4. **Workflow and PRs:** Review the [Actions history](https://github.com/TNew18/cgep-app-starter/actions/workflows/grc-gate.yml), [green PR #1](https://github.com/TNew18/cgep-app-starter/pull/1), and [GAP-04-blocked PR #2](https://github.com/TNew18/cgep-app-starter/pull/2). A successful trusted-main run must pass Plan, Policy, Apply, API verification, Sign, and Upload.
5. **Vault evidence:** Use the successful run’s summary and version receipt for the bucket, prefix, and exact object version IDs. Set `VAULT`, `PREFIX`, and the four version variables from those records, then download each exact version:

   ```bash
   aws s3api get-object --bucket "$VAULT" --key "$PREFIX/evidence.tar.gz" \
     --version-id "$ARCHIVE_VERSION" evidence.tar.gz
   aws s3api get-object --bucket "$VAULT" --key "$PREFIX/evidence.tar.gz.sha256" \
     --version-id "$CHECKSUM_VERSION" evidence.tar.gz.sha256
   aws s3api get-object --bucket "$VAULT" --key "$PREFIX/evidence.tar.gz.sigstore.json" \
     --version-id "$SIGNATURE_VERSION" evidence.tar.gz.sigstore.json
   aws s3api get-object --bucket "$VAULT" --key "$PREFIX/version-receipt.json" \
     --version-id "$RECEIPT_VERSION" version-receipt.json
   ```

   Then verify the checksum and signature:

   ```bash
   shasum -a 256 -c evidence.tar.gz.sha256
   cosign verify-blob \
     --bundle evidence.tar.gz.sigstore.json \
     --certificate-identity \
       "https://github.com/TNew18/cgep-app-starter/.github/workflows/grc-gate.yml@refs/heads/main" \
     --certificate-oidc-issuer "https://token.actions.githubusercontent.com" \
     evidence.tar.gz
   ```

   Check retention on each exact object version; expect `GOVERNANCE` and a future retain-until date. New uploads receive the bucket’s 60-day default:

   ```bash
   aws s3api get-object-retention --bucket "$VAULT" \
     --key "$PREFIX/evidence.tar.gz" --version-id "$ARCHIVE_VERSION"
   ```

   Repeat for the checksum, signature bundle, and receipt versions. The vault is private and requires authorized AWS access. The OSCAL component links each implementation statement to exact, version-pinned archive, checksum, and signature-bundle URLs from trusted-main run #62 on merged commit `34d5f637b08f1910942aac86e10ccd6322092ace`. Trestle validates OSCAL structure but does not retrieve or verify those linked objects; use the commands above. For grading, review the newest successful trusted-main run.

Never upload Terraform state, raw plans, credentials, request bodies, or patient data.

# Security Policy

## Supported Versions

| Version | Supported |
| :--- | :--- |
| `0.1.x` | Yes |
| `< 0.1.0` | No |

## Reporting a Vulnerability

Do not open public GitHub issues for security vulnerabilities.

Report suspected vulnerabilities privately via GitHub Security Advisories at:
`https://github.com/AtaCanYmc/rtfs/security/advisories/new`

Include the following details in your report:

1. Affected module and version (`src/rtfs/...`).
2. Minimal reproduction payload (malformed PDF, HTML snippet, or URL response).
3. Impact assessment (arbitrary file write, SSRF, parser denial of service).

## Software Bill of Materials

GitHub releases after `0.1.15` include CycloneDX JSON files that list the dependencies of each published artifact. Scan them with any CycloneDX-compatible tool.

| Release asset | Describes |
| :--- | :--- |
| `pyrtfs-<version>.cdx.json` | The wheel and sdist: what `pip install pyrtfs` resolved at release time, without optional extras |
| `rtfs-parser-wasm-<version>.cdx.json` | The npm package, which has no runtime npm dependencies |
| `rtfs-docker-linux-amd64-<version>.cdx.json` | The `linux/amd64` Docker image, including system packages |

## Verifying Docker Images

Images built after `0.1.15` are signed in GitHub Actions with a keyless Sigstore attestation that records the source commit and workflow. Verify one with the GitHub CLI before you run it:

```bash
gh attestation verify oci://ghcr.io/atacanymc/rtfs:latest --repo AtaCanYmc/rtfs --signer-workflow AtaCanYmc/rtfs/.github/workflows/docker.yml
```

The command fails if the image was not built by this repository's `docker.yml` workflow. For deployments, pin the digest it prints instead of a tag.

## Response Timeline

- **Acknowledgment**: Within 48 hours of submission.
- **Triage & Reproduction**: Within 5 business days.
- **Patch & Advisory Publication**: Within 14 days of confirmed reproduction.

## Scope Considerations

`rtfs` parses untrusted external HTML (`selectolax` Lexbor backend) and PDF binaries (`pymupdf`). Reports demonstrating memory corruption, infinite loops during coordinate clustering, path traversal in `--output`, or cache poisoning in `ScriptCache` are in scope.

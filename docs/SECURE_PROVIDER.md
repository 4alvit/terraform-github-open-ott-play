# Disclosed secure-provider profile

The official GitHub provider 6.13.0 binary was built with Go 1.26.4 and its dependency scan contains older findings. Upstream currently offers no newer release that resolves them all. The checked-in default lock files still refer to that official binary; this change does not silently replace a production provider or alter infrastructure.

The compiler pin includes the `encoding/json`, `mime` and `net/http` security fixes in [Go 1.27.5](https://go.dev/doc/devel/release). Source qualification still runs `govulncheck` and rejects reachable findings; no advisory is waived.

For the supported independent local deployment profile, build the same upstream 6.13.0 source commit `20728bb30c112287ac3e8243cdb0307a45c6a0a0` with Go 1.27.5 and the exact reviewed module files under `security/provider/`. This derivative is labelled 6.13.0-openssf.4, retains its MPL 2.0 upstream license, and updates x/net 0.64.0, x/text 0.44.0, x/crypto 0.60.0 and grpc 1.83.2 along with required transitive versions. Revision 2 also updates go-jose from 4.1.4 to 4.1.6 for [GHSA-mgcc-cww5-fp2q](https://github.com/advisories/GHSA-mgcc-cww5-fp2q), preserving the other 66 requirements. Its compiler is Go 1.27.4, which also addresses [GO-2026-6809](https://pkg.go.dev/vuln/GO-2026-6809) in certificate verification; source qualification rejected the former Go 1.27.2 compiler. Revision 3 fixes the x/net HTML parser advisories [GO-2026-6860](https://pkg.go.dev/vuln/GO-2026-6860) and [GO-2026-6866](https://pkg.go.dev/vuln/GO-2026-6866), with the matching transitive module updates resolved inside the verified upstream source. Revision 4 moves that compiler to Go 1.27.5, which carries the standard-library fixes for [GO-2026-7037](https://pkg.go.dev/vuln/GO-2026-7037), [GO-2026-7038](https://pkg.go.dev/vuln/GO-2026-7038), [GO-2026-7039](https://pkg.go.dev/vuln/GO-2026-7039), [GO-2026-7049](https://pkg.go.dev/vuln/GO-2026-7049), [GO-2026-7051](https://pkg.go.dev/vuln/GO-2026-7051) and [GO-2026-7052](https://pkg.go.dev/vuln/GO-2026-7052), and updates x/net to 0.64.0 for the module copies of GO-2026-7051 and GO-2026-7052, together with x/text 0.44.0, x/crypto 0.60.0, x/mod 0.42.0, x/sync 0.25.0, x/sys 0.50.0 and x/tools 0.52.0. All 67 requirements remain present. The manifest pins the source archive and module-file hashes. It is a disclosed local derivative, not a claim that upstream has released a fixed binary.

## Reproduce the derivative

Install Go 1.27.5 from its official distribution and verify its published checksum. Pass its actual executable path; setting GOTOOLCHAIN alone is insufficient proof of the selected compiler. Use a new output directory outside this checkout:

```sh
python3 scripts/build_secure_provider.py --go /VERIFIED/go/bin/go \
  --output /PRIVATE/github-provider --platform linux_arm64
```

Supported target choices are linux_amd64, linux_arm64, darwin_amd64 and darwin_arm64. The builder uses verified OpenSSL 3 TLS at security level 3 for GitHub/codeload archives, rejects HTTP/off-site redirects, forces Go FIPS TLS for module/scanner downloads, and uses an isolated home/cache, rejects unsafe archive entries, excludes operator credentials, verifies module hashes, runs source govulncheck and upstream nonacceptance unit tests, then records the actual compiler and binary digest in provenance.json. Acceptance tests are intentionally excluded because they create real GitHub resources. The builder never runs Terraform, installs a provider, edits a lock file or applies infrastructure.

On 2026-10-16 revision 1's Linux ARM64 build completed with actual Go 1.27.2, no source-reachable vulnerabilities, passing nonacceptance unit tests and SHA256 `67fd0dab765543cd3f2c5214b074b996a9cebcd391da1cead4dca45ea026ce27`. That historical result does not qualify revision 2. Use its own CI source qualification and reproduce the transport tests on the intended platform before deployment. Binary-only scanners may still report unused wildcard OpenPGP packages; source imports/call paths are checked independently. Subsequent vulnerability database changes can fail a new build and must be investigated, not ignored.

## Update dependencies in their actual source context

`security/provider` contains copied lock files, not the provider's Go source. Running a generic Go dependency updater there can remove every requirement and empty `go.sum`. The repository's required validation now checks manifest hashes, a nonempty requirement graph, and both module and archive checksums for every requirement. An empty graph is rejected even when its manifest hashes have been refreshed.

The same required validation builds the pinned upstream source whenever provider inputs, its tests, or CI workflows change. It resolves all production and test imports with `-mod=readonly`, runs source vulnerability analysis and nonacceptance tests, and builds the binary. Scheduled, manual, unknown, or incomplete-history events also require the source build. A complete diff containing only unrelated changes can skip this expensive build; the offline snapshot check still runs. A failed source qualification fails the existing `CI gate` and prevents normal automerge.

Use the existing builder for future updates, with a new derivative revision and an exact module release:

```sh
# Replace the module/version with the reviewed update. Do not use @latest.
python3 scripts/build_secure_provider.py --go /VERIFIED/go/bin/go \
  --update-module example.org/module@v1.2.3 \
  --build-version 6.13.0-openssf.4 \
  --output /PRIVATE/github-provider-update --platform linux_amd64
```

The builder verifies the pinned upstream archive, overlays the current snapshot, and runs `go get` inside that real source tree. It exports `go.mod`, `go.sum`, `manifest.json`, and provenance into the new output directory only after qualification passes. Review the module diff and copy those three files into `security/provider/` in a PR. It never edits the tracked snapshot or Terraform locks automatically. Failed attempts retain diagnostic logs but do not export a qualified snapshot.

Renovate excludes `security/provider/**` because this directory contains copied source locks. GitHub Actions and ordinary Terraform dependencies use the shared fleet preset. Dependabot update PRs are disabled, while vulnerability alerts remain enabled. Maintainers must assess alerts and update this provider through the source-aware procedure; scheduled source scans provide an additional check.

If qualification reports missing imports or a changed snapshot, restore the complete last reviewed files before resolving the update. Do not regenerate locks in the source-free directory. If vulnerability analysis fails, examine `source-vulnerabilities.log` and its import traces. If tests fail, inspect `unit-tests.log`; do not bypass the gate or enable acceptance tests against a real account as a workaround.

## Validate without touching production state

Use checksum-verified OpenTofu 1.13.1 and a matching host-platform derivative:

```sh
python3 scripts/check_secure_provider.py --tofu /VERIFIED/tofu \
  --provider-dir /PRIVATE/github-provider --platform linux_arm64
```

This helper verifies provenance against the repository manifest and binary digest, stages a temporary source copy excluding state, private variable files and symlinks, adapts the already documented OpenTofu compatibility syntax, and uses only a local provider mirror. It replaces only disposable lock files because the derivative has a different digest. It runs format, backend-disabled init and schema validation; never plan/apply or a remote backend. The original repository, lock files, credentials and resources stay untouched. Review the temporary derivative's new dependency set before any separate production migration.

The original complete CI and mock-provider plan suites still validate repository policies with the official provider schema. A separate real transport test exercises the derivative and engine with synthetic credentials and no external network: both module download and provider API paths accept RSA 2048, ordinary mode accepts RSA 2047 as calibration, and FIPS mode rejects RSA 2047 before any HTTP request. All 8 cases passed with OpenTofu 1.13.1 and revision 1 on Linux ARM64. Repeat the tests for a new derivative revision on Linux using the same trusted binaries and Python cryptography:

```sh
TLS_TEST_TERRAFORM=/VERIFIED/tofu \
TLS_TEST_PROVIDER_DIR=/PRIVATE/github-provider TLS_TEST_PLATFORM=linux_arm64 \
python3 scripts/test_tls_profile.py
```

The engine is assessed separately in OPENTOFU_ADVISORIES.md. Its recent findings remain tracked; this is not an advisory-free claim for every engine feature. The secure profile is bounded to local-state initialization, validation, plan and apply and the verified GitHub provider, with GODEBUG=fips140=on and plugin AutoMTLS enabled. Remote backends, arbitrary third-party plugins and disabling verification need their own assessment.

## Complete local deployment profile

The repository's existing HCP cloud blocks execute in remote workers. A local provider override does **not** update those workers, and the old HCP configuration is not covered by this fixed profile. Do not change or migrate its state as part of these instructions.

For a new, independent local-state deployment, export reviewed source into a new private directory with `git archive HEAD | tar -x -C /NEW/PRIVATE/WORKSPACE`. In that new copy only, remove the `terraform.cloud` block, adapt required_version to allow OpenTofu 1.13.1, use the explicit provider address registry.terraform.io/integrations/github, and remove the copied .terraform.lock.hcl so the verified derivative can receive its own hash. The automated schema validator above exercises those version/address changes separately; backend selection is an operator deployment decision. Configure a separate owned GitHub target/inventory, not resources already managed by the existing HCP workspace. Supply sensitive variables privately, for example TF_VAR_github_token; do not commit them. Keep the new local state encrypted and backed up.

Use the wrapper from the reviewed original checkout for **every** command:

```sh
python3 scripts/run_secure_profile.py --tofu /VERIFIED/tofu \
  --provider-dir /PRIVATE/github-provider --platform linux_arm64 \
  --directory /NEW/PRIVATE/WORKSPACE init
python3 scripts/run_secure_profile.py --tofu /VERIFIED/tofu \
  --provider-dir /PRIVATE/github-provider --platform linux_arm64 \
  --directory /NEW/PRIVATE/WORKSPACE plan -out=reviewed.tfplan
# After the operator reviews the exact plan and approves its intended changes:
python3 scripts/run_secure_profile.py --tofu /VERIFIED/tofu \
  --provider-dir /PRIVATE/github-provider --platform linux_arm64 \
  --directory /NEW/PRIVATE/WORKSPACE apply reviewed.tfplan
```

The wrapper is qualified for the recorded official Linux ARM64 and Darwin ARM64 OpenTofu 1.13.1 binaries. It validates the engine's hash/version and the derivative's manifest/hash on every invocation, rejects HCP/remote-backend configuration, restores provider links with backend-disabled initialization, and uses a derivative-only temporary filesystem mirror. There is no fallback to the official old provider. It forces owner-only (0077) creation permissions for the engine/plugin processes and FIPS TLS, excludes ambient CLI/plugin overrides and retains only explicit variable/token inputs and verified trust-store paths. `plan`/`apply` operate on the operator-chosen local workspace and can change GitHub resources; they were **not** run against real accounts during qualification. Four actual wrapper-driven plans passed: module download and provider API access each accept a 2048-bit RSA peer and reject a 2047-bit peer before HTTP. The tests use synthetic local API responses and disposable state only.

This is a fully functional independent local deployment option. Moving an established HCP deployment to it requires a separately designed state migration, credential/access review and acceptance; this change does not perform or imply that migration.

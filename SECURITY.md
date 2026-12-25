# Security policy

Status: applies to Exetav 0.4.0 and to the earlier releases named below. The owner verified the
configuration of private vulnerability reporting; a test report's delivery has not been recorded.

Exetav is a read-only preflight tool. It is not a sandbox: it does not make an untrusted repository safe to open,
and its results are not security decisions. Read `beta/SECURITY-GUIDANCE.md` and `beta/LIMITATIONS.md` before you
point Exetav at a repository you do not control.

## Supported versions

**Exetav 0.4.0** is the version this source tree describes. A version is supported once it has a release on the project's [GitHub releases page](https://github.com/MdAbdurRazzaq/exetav/releases); this file does not state which releases exist.

Siftelo 0.2.0 (the [`v0.2.0` GitHub prerelease](https://github.com/MdAbdurRazzaq/siftelo/releases/tag/v0.2.0), published under the old name) is a historical release. Report problems against Exetav 0.4.0 where you can reproduce them there, and say which version you used.

The published 0.1.0 early beta ([`v0.1.0`](https://github.com/MdAbdurRazzaq/siftelo/releases/tag/v0.1.0)) remains
published and is not withdrawn. It receives no backported fixes. No earlier version has
been published.

## Fixed in 0.4.0

Releases 0.3.2 and earlier, including Siftelo 0.1.0 and 0.2.0, can take a very long time on crafted handoff or manifest
text. Upgrade to 0.4.0. Affected versions, measurements and time limits to use meanwhile are in
[GHSA-5435-27xc-47mw](https://github.com/MdAbdurRazzaq/exetav/security/advisories/GHSA-5435-27xc-47mw) (Moderate).

## Fixed in 0.3.2

Releases 0.1.0, 0.2.0, 0.3.0 and 0.3.1 can read outside the project root, or report a match that is not one, when
pointed at a repository or handoff that someone else prepared. This was reproduced on Windows with the released wheels;
they were not tested on Linux or macOS, where any effect is inferred from the source. Upgrade to 0.3.2 or later. Details and what to do meanwhile are in
`beta/RELEASE-NOTES-0.3.2.md` and the [security advisories](https://github.com/MdAbdurRazzaq/exetav/security/advisories). Releases 0.3.1 and
earlier receive no backported fixes.

## Reporting a vulnerability

Report privately through **GitHub Private Vulnerability Reporting** for this repository. Do not open a public issue,
discussion or pull request that describes a security problem.

**Activation.** The repository owner enables private vulnerability reporting in the repository's security settings
after the repository becomes public, then checks that a test report can be submitted and received. Until that check
is complete, the route may be unavailable. If you cannot use it, do not post details of the problem publicly. Contact
the repository owner through the contact route on their GitHub profile, and send only a minimal synthetic
reproduction.

Include in your report:

- the Exetav version, the install route, the operating system, and the Python and Git versions;
- a minimal **synthetic** reproduction.

Do not send private repositories, real handoffs, reports that contain paths or names, or any secret.

## Response

The owner sets any acknowledgement times, severity decisions and disclosure timing. This release does not promise them.

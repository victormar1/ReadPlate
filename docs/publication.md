# Opening the repository to the public

This checklist is for the maintainer changing repository visibility. Keep the inventory and the approval record outside Git. Set aside time to run the [release checks](../CONTRIBUTING.md#release-checklist) and to inspect the public view immediately after opening.

## Before changing visibility

- [ ] Identify the repository by its full name, numeric ID and default branch. Record the proposed commit, release tag object and peeled commit. Check the live branches and tags with `git ls-remote --heads --tags origin`. Explain every ref. Keep local workspaces and backup refs local.
- [ ] Check the full history reachable from **every** remote head and tag, including files deleted later. Review commit and tag identities, messages, file names, metadata and embedded examples. Run [the repository and history checks](../CONTRIBUTING.md#check-outgoing-history) in a full checkout. Review any exceptions manually.
- [ ] Review issues, pull requests, comments, discussions, wiki, Pages, releases and assets. Check every retained workflow run and attempt, its logs, artifacts and caches. [GitHub makes Actions history and logs visible](https://docs.github.com/en/repositories/managing-your-repositorys-settings-and-features/managing-repository-settings/setting-repository-visibility) when the repository opens.
- [ ] Review workflow permissions, external contributors, runners, actions pinned by commit, secret names and deployment triggers. Inspect [dependency advisories](../SECURITY.md#dependency-scope-in-060) and record the disposition. Keep all hosted checks synthetic and independent of private credentials.
- [ ] Verify consent for public author information and the rights to each distributed file. Review the [license and exceptions](../README.md#license), [fonts](../studio/fonts/README.md), [decoder notices](cram-notices.md) and [public data credits](validation.md#public-long-read-atlas). Keep the offline kit and research workspaces private.
- [ ] Run the [release checks](../CONTRIBUTING.md#release-checklist) and Chrome suite. Test an unpacked copy. Reproduce the [first panel](first-figure.md) and [first plate](first-plate.md). Check the English and French entry points, the [hosted app and demo](browser.md#static-hosting) against the reviewed files, and the release source link.
- [ ] For a standalone Web download, build the HTML from the release tag. Match its SHA-256 to the file tested in Chrome, review embedded notices and make the matching source available. Keep the HTML and its checksum separate from the Python kits and from the hosted synthetic demo. Include both Web assets in the approval request.
- [ ] Confirm the reviewed commit is on the private default branch and all CI jobs passed for that exact commit. Recheck the new logs and remote inventory. Confirm that the proposed release uses the intended existing tag. Do not move an earlier tag to pick up documentation changes.
- [ ] Obtain explicit approval for the visibility change and any release publication. Stop if the approved scope, repository identity, commit, refs or inventory have changed.

## At opening

1. Recheck the approved private repository and the head commit. Change visibility on that repository only. Confirm the result before updating the [local destination guard](../CONTRIBUTING.md#optional-private-destination-checks).
2. Confirm protection of the default branch and release tags, read-only Actions permissions and approval settings for external pull requests. Enable [private vulnerability reporting](https://docs.github.com/en/code-security/security-advisories/working-with-repository-security-advisories/configuring-private-vulnerability-reporting-for-a-repository) and check the link in the security policy.
3. If approved, [publish a release from the existing tag](https://docs.github.com/en/repositories/releasing-projects-on-github/managing-releases-in-a-repository). Check the latest release label, source revision, changelog, citation and known limits. Include only reviewed files. The [hosted app](browser.md#static-hosting) and [demo](web-studio.md#hosting-the-synthetic-demo) have their own deployment checks.
4. With no credentials, check the project home, badge, release and source archive, documentation links, issue chooser, hosted app and demo. Test a synthetic file, disconnect to export, and check that **Save offline app** returns the reviewed HTML. Inspect the extracted source tree and compare its files to the approved tag. If the Web download was approved, fetch the HTML and checksum anonymously. Match the reviewed digest and [open the file offline](browser.md#try-it-offline). Check the public Actions view again.

## If a check fails

Before opening, leave the repository private and resolve the discrepancy. After opening, pause distribution. For sensitive material, restrict access immediately, follow the [incident procedure](../SECURITY.md#reporting-a-problem) and rotate any exposed credentials. Returning to private cannot recall clones, downloads or forks. For a wrong release label or broken guide, correct the affected metadata or documentation, keep existing tags intact and repeat the public checks.

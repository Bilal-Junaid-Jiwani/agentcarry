# Security policy

agentcarry carries agent context between tools, so bundle integrity and
secret handling are security-critical. Reports are welcome and taken seriously.

- Never put secrets in a bundle; `agentcarry doctor` scans for common
  credential shapes, but it is a safety net, not a guarantee.
- Import verifies the manifest seal and rejects path-escaping archives.
- To report a vulnerability, open a GitHub issue marked [security] or contact
  the maintainer via the repository. Please do not include real credentials
  in reports — use inert examples.

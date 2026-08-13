# Aurora Theme

`chogng/aurora-theme` demonstrates a permission-free declarative Editor Extension delivered as a
Zeta Plugin. Installing the package only stores immutable bytes; the theme becomes visible after
the exact package is enabled and granted, and disappears again after disable, grant revocation,
package revocation, update, or uninstall.

The nested `extensions/aurora-theme/package.json` uses the static Extension schema. It does not
contain an executable entrypoint and does not receive process, workspace, network, or credential
authority.

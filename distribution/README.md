# Distribution trust anchor

`trusted-root.json` is public TUF root metadata. Marketplace itself publishes it; each consumer independently
chooses whether and how to pin it. No consumer repository is the authority for this file.

Root private material never belongs in this repository or CI. Online targets, snapshot, timestamp and publisher
keys are ephemeral runner inputs. Publisher delegations are generated from `policy/allowed-publishers.txt` and may
sign only `packages/<publisher>/*`.

The source tree has separate roots for Plugin, Skill, MCP, Language, and Theme payloads. Discovery
records use matching roots below `catalog/`. All families keep the same published ZIP target shape,
while `packageType` distinguishes their semantics.

Static hosts receive both TUF's percent-encoded delegated metadata filename and an identical nested path alias.
The alias is transport compatibility only; the signed role remains `publishers/<publisher>`.

The top-level signed target `marketplace/languages/index.json` is the browseable language index. It is generated
from `language` catalog `languages[]` declarations, so it lists only languages actually provided by
published Language packages and cannot drift from the signed package metadata.

The distribution root also contains a generated `index.html` catalog for people. It is rendered directly from
the same validated package manifests and compared byte-for-byte during distribution verification, while package
downloads remain protected by the signed TUF metadata. The page can resolve matching GitHub Release mirrors for
public download counts, but retains each signed Pages target as its network-failure fallback.
Per-card count visibility comes from `site/catalog-display.json`, a presentation-only source that does not alter
package identity or signed target bytes.

# IEEE MAC address registry data

Bundled snapshot: **2026-12-08**.

Source: IEEE Registration Authority public listings, downloaded directly:

- MA-L (24-bit): https://standards-oui.ieee.org/oui/oui.csv
- MA-M (28-bit): https://standards-oui.ieee.org/oui28/mam.csv
- MA-S (36-bit): https://standards-oui.ieee.org/oui36/oui36.csv

The compact TSV keeps only the assignment prefix and organization name; postal addresses are not included. It contains 54,716 unique prefixes:

| Registry | Source rows |
|---|---:|
| MA-L | 40,661 |
| MA-M | 6,727 |
| MA-S | 7,331 |
| Unique prefixes | 54,716 |

The source listing contains three repeated prefixes with different registrant names. For those entries, the last occurrence in the current IEEE listing is retained.

SHA-256 of the downloaded source files:

- MA-L: `857e2b69db6204b730fa350e0d9a34219bf0a3342d3f79acc0f0184bc7d6f183`
- MA-M: `7478cc825f223957e10c34884094e39d6d71dbe4658427f688bf57f1b8099b0e`
- MA-S: `276e215d75b0520ea826c5390b3465b2e549ad21890fd8717622efdf0cd0a64c`

SHA-256 of the bundled `ieee_oui.tsv.gz`:

`0deb5375f106423e7b3124382df81b12af6e70750faa09c934ce1e84265c88f2`

The registry identifies the organization assigned a MAC block; that organization is not necessarily the consumer-facing brand or the manufacturer of the complete device. Locally administered and multicast MAC addresses are not looked up. Matching checks the most specific prefix first (MA-S, MA-M, MA-L).

Refresh this snapshot from the official IEEE listings when updating the bundled data.

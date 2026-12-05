# Labelling rule (written before labelling; applied to the 50 blind test issuers)

Label **what the legal issuer named on the Form D actually is**, not the brand it relates to.
Use the Form D fields first. For ambiguous rows, open the filing and the issuer's EDGAR page, and
search the web for the legal name. Record any URL you relied on in `evidence_url`.

## Categories (exactly one per issuer)
| label | The issuer is… | Typical evidence |
|---|---|---|
| `operating` | a business that itself sells goods or services, or is building them (pre-revenue biotech/tech included), with its own management | operating industry group; product/team site under this legal name; officers with operating titles |
| `fund` | a pooled vehicle investing across **multiple** assets or deals, or the manager/GP/adviser of such vehicles. Feeder, master, parallel, blocker and SMA entities of a fund also count | Pooled Investment Fund + fund type; 3(c)(1)/3(c)(7); "Fund", "Master", "Feeder", "Parallel", "Offshore"; multi-property real-estate funds; EB-5 regional-centre funds |
| `spv` | a vehicle formed for **one** deal or one asset: single-company syndicate SPVs ("X SPV", "a Series of <platform> LLC" named after one deal), co-invest vehicles, single-property real-estate LLCs | the name references one target or project; small investor count; a syndicate-platform master LLC |
| `shell_holding` | an entity that mainly holds other entities or is dormant: holdco/topco, an aggregator holding LP, blank-check/acquisition vehicles, entities with no identifiable activity | "Holdings", "HoldCo", "Acquisition"; an industry of "Other" with no operating evidence |

## Tie-breaks (in order)
1. **Single-deal evidence beats generic fund evidence.** "Pooled Investment Fund" + 3(c)(1) + "a Series of CGF2021 LLC" named after one deal → `spv`.
2. A series named "Fund …" that invests across deals → `fund`, even if it is a series LLC.
3. Real estate:
   - one named property or project → `spv`
   - multiple properties or "Fund" → `fund`
   - a developer or operator that runs projects as a business → `operating`
4. A holding entity that owns one operating subsidiary and does nothing itself → `shell_holding`. Write the operating brand in `label_note`.
5. If after ~2 minutes it is still unclear, pick the most likely class and set `label_confidence = ambiguous`.

## Columns to fill
- `label`: one of operating | fund | spv | shell_holding
- `label_confidence`: clear | ambiguous
- `evidence_url`: URL used beyond the Form D (optional)
- `label_note`: one line on why (required when ambiguous)

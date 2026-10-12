# Persistent game counters (catalogue 1.3.1)

`get_character_mechanics(edition, lang, version="1.3.1")` and
`GET /api/v1/editions/{edition}/character-mechanics?version=1.3.1` expose
`mechanics.rules.game_state`. REST/MCP projection changes labels and page
references only; catalogue hash covers the language-neutral mechanics.

The registry supports standard rest counters, Hit Point Dice, exhaustion and
explicit base-class resources. `complete_resource_coverage=false` is intentional.
Neither resources nor condition references execute combat effects.

SRD 5.2.1 EN sources are pinned by the catalogue's source hashes:

| Domain | Printed pages | Rules |
| --- | --- | --- |
| Temporary HP | 18 | Expire at completion of a Long Rest |
| Short Rest / healing dice | 187 | At least 1 HP initially, one hour light activity, no initiative/noncantrip spell/damage; each die plus Constitution heals at least 1 |
| Long Rest | 185 | Eight hours, six sleeping, at most two light activity; initial HP at least 1; next start at least sixteen hours after previous end; each resumed interruption adds an hour |
| Recovery | 185 | All HP and spent Hit Point Dice; normal maximum HP/abilities; exhaustion decreases by one |
| Exhaustion | 181 | Levels 0–6, death at 6, −2 per level to D20 Tests, −5 feet per level to Speed |
| Exhaustion hazards | 181,185 | Dehydration/malnutrition prevent removal until daily water/food requirements are met |
| Ranger Tireless | 59 | Ranger class level 10 reduces exhaustion by one on a Short Rest |
| Spellcasting / Pact Magic | 26,32,71 | Spellcasting slots recover on Long Rest; Pact slots separately recover on Short or Long Rest |

`resources` uses keys such as `class/fighter/second_wind`. Each declaration
identifies its owner class, minimum class level, source, maximum, unit cost,
preconditions and recharge. Maxima are closed declarative kinds: `constant`,
`table` by class level, `class_level_multiple`, `ability_modifier` with minimum.
Passive progression columns (Bardic Die, Sneak Attack, Weapon Mastery, prepared
spells, etc.) are never promoted to counters. Cleric and Paladin Channel Divinity
remain separate, including in a multiclass character. Mystic Arcanum is a
separate per-spell-level use, never a Pact or Spellcasting slot.

Declared resources: Rage; Bardic Inspiration; Cleric/Paladin Channel Divinity;
Wild Shape; Second Wind; Action Surge; Focus Points; Lay On Hands; Favored Enemy;
Tireless; Nature's Veil; Innate Sorcery; Sorcery Points; Mystic Arcanum 6/7/8/9.
Only basic Short/Long Rest recovery is automated. Short Rest recovers one Rage,
Channel Divinity, Wild Shape or Second Wind, all Focus Points and Action Surge,
and all Bardic Inspiration from Bard level 5. Long Rest recovers all declared
resources. Sorcerous Restoration is a separate once-per-long-rest option and
is not silently applied.

Explicitly refuse undeclared counters and requests for unstructured effects.
Arcane Recovery, Magical Cunning, Sorcerous Restoration, initiative recovery,
resource/slot conversions, created spell slots, subclass/feat/species/invocation
resources and modifications are unsupported. Missing declarations do not imply
that those source features are passive or unlimited. A standard rest may recover
declared baseline counters while leaving these optional features untouched;
a request to apply their special recovery must fail explicitly.

Effects which alter baseline recovery require additional source-aware state:
rest duration overrides (e.g. Elf Trance), reduced maximum HP or ability scores,
and exhaustion caused by dehydration/malnutrition. Refuse automatic recovery
when such an effect applies and cannot be reconciled. The registry declares the
SRD restoration requirements but helpers do not invent omitted state.

Pure helpers live in `rpg_rules.core.game_state`:

- `active_resources(catalog, classes, abilities)` resolves declared maxima.
- `resource_recovery(catalog, resource_id, class_level, rest_kind, current, maximum)`
  computes a default recharge from an already validated rest.
- `validate_rest(catalog, rest_kind, trusted)` validates server-owned evidence.
- `heal_hit_die(catalog, faces, server_roll, constitution, current_hp, maximum_hp)`
  computes capped healing; the consumer owns the pool decrement and randomness.
- `exhaustion_effects(catalog, level)` returns condition/death/penalty information.

Trusted rest evidence has exactly `started_at`, `ended_at` (campaign timestamps),
`initial_hp`, `sleep_seconds`, `light_activity_seconds`, `interruptions`, `resumed`,
`previous_long_rest_end` (timestamp or null), `already_completed` (boolean).
Interruptions are `initiative`, `noncantrip_spell`, `damage`,
`physical_exertion_hour`. Resumption of Long Rest requires added hours.
An interrupted Long Rest's Short Rest benefit requires a distinct completed
Short Rest event; no helper infers it from a missing activity timeline.

These fields must come from server/session evidence, never the player's request.
The consumer persists completion and prevents duplicate recovery, including
retries with different request IDs. It also persists each server die roll,
allows another die choice after each roll, records exhaustion causes, validates
feature preconditions, separates slot pools, and reconciles counters after
progression or rollback. HP at zero does not become conscious from Temporary HP;
healing and condition removal remain distinct operations.

Version 1.3.1 corrects Favored Enemy provenance to printed EN page 58, which
contains its uses, recharge and progression table. Version 1.3.0 cited page 57
(class traits); its published bytes and hash remain unchanged. This patch changes
no counter behavior. All earlier catalogues remain explicitly available.
